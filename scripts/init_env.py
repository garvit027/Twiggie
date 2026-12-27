"""Create a private development .env once without printing the password."""

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    content = template.replace(
        "POSTGRES_PASSWORD=\n", f"POSTGRES_PASSWORD={secrets.token_hex(32)}\n"
    )
    try:
        fd = os.open(ROOT / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("Existing .env left unchanged.")
        return
    with os.fdopen(fd, "w", encoding="utf-8") as env:
        env.write(content)
    print("Created .env with a random local PostgreSQL password.")


if __name__ == "__main__":
    main()
