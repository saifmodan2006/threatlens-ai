"""Create a local environment file on any platform with Python 3.10+."""

import argparse
import secrets
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=root / ".env")
    destination = parser.parse_args().env_file
    settings = (root / ".env.example").read_text(encoding="utf-8")
    settings = settings.replace("POSTGRES_PASSWORD=\n", f"POSTGRES_PASSWORD={secrets.token_hex(28)}\n")
    settings = settings.replace("SESSION_SECRET=\n", f"SESSION_SECRET={secrets.token_hex(32)}\n")
    try:
        with destination.open("x", encoding="utf-8") as file:
            file.write(settings)
    except FileExistsError:
        print("Using existing .env.")
    else:
        print("Created .env with generated local credentials.")


if __name__ == "__main__":
    main()
