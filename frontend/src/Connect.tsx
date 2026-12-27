import { Copy, Globe } from "lucide-react";
import { notify } from "./api";
function Snippet({ code, label }: { code: string; label: string }) {
  return (
    <div className="snippet">
      <code>{code}</code>
      <button
        aria-label={"Copy " + label}
        className="icon-btn"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(code);
            notify("Copied " + label);
          } catch {
            notify("Copy unavailable. Select the text to copy it.", true);
          }
        }}
      >
        <Copy size={17} />
      </button>
    </div>
  );
}
export function Connect() {
  const origin = location.origin;
  const endpoint = import.meta.env.VITE_PUBLIC_MCP_URL || origin + "/mcp";
  const tools = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "recommend_dishes",
    "prepare_usual",
    "update_cart_item",
    "remove_cart_item",
  ];
  return (
    <section className="page connect">
      <h1>Connect to Twiggy</h1>
      <p>
        Use a compatible assistant with Twiggy Genie’s Streamable HTTP server.
        Every order is simulated.
      </p>
      <h2>Server endpoint</h2>
      <Snippet label="endpoint" code={endpoint} />
      <p className="row">
        <Globe size={17} />
        {import.meta.env.VITE_PUBLIC_MCP_URL
          ? "Configured public endpoint"
          : "Current origin · no separate deployment configured"}
      </p>
      <h2>1. Get a test token</h2>
      <p>
        Run this example in a private terminal. Each request creates a new
        evaluation user, separate from this account. Keep the one-hour token
        private.
      </p>
      <Snippet
        label="token command"
        code={`curl --fail '${origin}/api/eval/token' \\\n  -H 'Content-Type: application/json' \\\n  -d '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}'`}
      />
      <h2>2. Configure your client</h2>
      <p>
        Example JSON for clients supporting HTTP servers. Supply the token
        through your client’s secret manager. Syntax varies by client.
      </p>
      <Snippet
        label="client example"
        code={JSON.stringify(
          {
            mcpServers: {
              twiggy: {
                type: "http",
                url: endpoint,
                headers: { Authorization: "Bearer <YOUR_TEST_TOKEN>" },
              },
            },
          },
          null,
          2,
        )}
      />
      <p>
        The official Python MCP client has been tested locally. The example
        configuration is illustrative. External clients must ask for explicit
        approval after preview and again for orders over ₹2,000.
      </p>
      <h2>Available tools</h2>
      <div className="tools">
        {tools.map((t, i) => (
          <div className="spread" key={t}>
            <code>{t}</code>
            <small>{i < 8 ? "Required" : "Additional"}</small>
          </div>
        ))}
      </div>
    </section>
  );
}
export { Evaluation } from "./Evaluation";
