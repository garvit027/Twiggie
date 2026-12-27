"""The optional planner accepts only a dedicated alias on a loopback service."""

import re

LOCAL_ALIAS = "meal-planner:local"


def validate_model(value: str) -> str:
    if value != LOCAL_ALIAS:
        raise ValueError("Use the dedicated local planning alias.")
    return value


def validate_base_url(value: str) -> str:
    match = re.fullmatch(
        r"http://(127\.0\.0\.1|localhost|\[::1\])(?::([1-9][0-9]{0,4}))?/?", value.strip()
    )
    if not match or (match[2] and int(match[2]) > 65535):
        raise ValueError("Use an HTTP loopback origin for the planner.")
    # Avoid relying on DNS or differences between URL parsers.
    host = "127.0.0.1" if match[1] == "localhost" else match[1]
    return f"http://{host}" + (f":{match[2]}" if match[2] else "")
