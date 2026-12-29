"""Create a new systemd environment file without shell history or overwrites."""

import getpass
import hashlib
import os
import secrets
import sys
from pathlib import Path


def main():
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/etc/fishone.env")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Use an interactive terminal")
    api = getpass.getpass("DeepSeek API key: ").strip()
    if not api or not all(c.isascii() and (c.isalnum() or c in "-_.") for c in api):
        raise SystemExit("Invalid API key")
    code = secrets.token_hex(16).upper()
    digest = hashlib.sha256(code.encode()).hexdigest()
    template = Path(__file__).with_name("fishone.env.example").read_text("utf8")
    env = template.replace("DEEPSEEK_API_KEY=", "DEEPSEEK_API_KEY=" + api).replace(
        "FISH_OWNER_HASH=", "FISH_OWNER_HASH=" + digest
    )
    os.umask(0o077)
    with dest.open("x", encoding="utf8") as file:
        file.write(env)
    print("Save your personal access code now. It will not be shown again.")
    print("-".join(code[i : i + 8] for i in range(0, len(code), 8)))


if __name__ == "__main__":
    main()
