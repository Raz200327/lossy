"""Create private Compose settings or switch an existing install between local and tunnel modes."""

import argparse
import getpass
import os
import re
import secrets
import tempfile
from pathlib import Path
from urllib.parse import urlsplit


def generate():
    return secrets.token_hex(32)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tunnel", metavar="HTTPS_ORIGIN", help="e.g. https://runs.example.com")
    parser.add_argument(
        "--rotate-token", action="store_true", help="prompt for a fresh tunnel token"
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    target = root / ".env"
    mode = "tunnel" if args.tunnel else "local"
    origin = "http://localhost:8000"
    if args.tunnel:
        u = urlsplit(args.tunnel)
        if not (
            u.scheme == "https"
            and u.hostname
            and u.path in ("", "/")
            and not u.query
            and not u.fragment
            and re.fullmatch(r"[A-Za-z0-9.-]+", u.netloc)
            and "." in u.hostname
        ):
            parser.error("Provide an HTTPS hostname with no path, e.g. https://runs.example.com")
        origin = "https://" + u.hostname
    fields = {}
    if target.exists():
        for line in target.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                key, sep, value = line.partition("=")
                if not sep or key.strip() != key:
                    parser.error("Invalid .env line. Expected NAME=value.")
                fields[key] = value
        for key in ("POSTGRES_PASSWORD", "APP_DB_PASSWORD", "SIGNUP_CODE"):
            if not re.fullmatch(r"[-_A-Za-z0-9]{16,}", fields.get(key, "")):
                parser.error(
                    f"Existing {key} is empty or invalid. Restore its value before proceeding."
                )
    else:
        fields.update(
            POSTGRES_PASSWORD=generate(),
            APP_DB_PASSWORD=generate(),
            SIGNUP_CODE=secrets.token_urlsafe(18),
        )
    token = fields.get("TUNNEL_TOKEN", "")
    if args.tunnel and (not token or args.rotate_token):
        token = (
            os.environ.get("TUNNEL_TOKEN")
            or getpass.getpass("Paste only the Cloudflare tunnel token (hidden): ").strip()
        )
        if not re.fullmatch("[A-Za-z0-9_+/=-]{24,}", token):
            parser.error("Invalid tunnel token. Copy the token alone, without the Docker command.")
    fields.update(
        COMPOSE_FILE="compose.yaml" + os.pathsep + "compose." + mode + ".yaml",
        PUBLIC_URL=origin,
        TUNNEL_TOKEN=token,
    )
    fields.setdefault("WEIGHT_QUOTA_GIB", "50")
    fields.setdefault("NTFY_URL", "")
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as f:
        for key, value in fields.items():
            f.write(f"{key}={value}\n")
    os.replace(f.name, target)
    print(f"Configured {origin}. Registration requires SIGNUP_CODE from the private .env file.")
    if args.tunnel:
        print("Set the published application service in Cloudflare to http://app:8000")
    print("Start with: docker compose up -d --build --wait --remove-orphans")


if __name__ == "__main__":
    main()
