"""Official MCP low-level SDK, one stateless transport per authenticated request."""

from contextvars import ContextVar

from fastapi import HTTPException
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.types import CallToolResult, TextContent, Tool
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from app.api.commerce import authenticate
from app.schemas.commerce import TOOLS, Result
from app.services.commerce import invoke


class Endpoint:
    def __init__(self, state):
        self.state = state
        self.principal = ContextVar("principal")
        server = Server("Twiggy Genie")

        @server.list_tools()
        async def tools():
            return [
                Tool(
                    name=name,
                    description=description,
                    inputSchema=model.model_json_schema(),
                    outputSchema=Result.model_json_schema(),
                )
                for name, (model, description) in TOOLS.items()
            ]

        @server.call_tool(validate_input=False)
        async def execute(name, arguments):
            if name not in TOOLS:
                raise ValueError("Unknown operation")
            result = await run_in_threadpool(
                invoke, state.engine, self.principal.get(), name, arguments
            )
            return CallToolResult(
                isError=not result.ok,
                structuredContent=result.model_dump(mode="json", exclude_none=True),
                content=[TextContent(type="text", text=result.model_dump_json(exclude_none=True))],
            )

        self.server = server

    def manager(self):
        self.transport = StreamableHTTPSessionManager(
            self.server, stateless=True, json_response=True
        )
        return self.transport.run()

    async def __call__(self, scope, receive, send):
        headers = Headers(scope=scope)
        try:
            uid = authenticate(headers, self.state)
        except HTTPException as e:
            return await JSONResponse(
                {"detail": e.detail}, status_code=e.status_code, headers=e.headers
            )(scope, receive, send)
        if headers.get("origin") and headers["origin"] not in self.state.origins:
            return await JSONResponse({"detail": "Origin denied"}, status_code=403)(
                scope, receive, send
            )
        if self.state.engine is None:
            return await JSONResponse({"detail": "Database unavailable"}, status_code=503)(
                scope, receive, send
            )
        token = self.principal.set(uid)
        try:
            await self.transport.handle_request(scope, receive, send)
        finally:
            self.principal.reset(token)
