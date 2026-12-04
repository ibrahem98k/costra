import os
from pathlib import Path
from secrets import token_urlsafe


def initialize_secret(local):
    local.mkdir(mode=0o700, exist_ok=True)
    key = local / "secret.key"
    try:
        descriptor = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as stream:
            stream.write(token_urlsafe(64) + "\n")
    except FileExistsError:
        print("Existing COSTRA secret preserved.")
    else:
        print("COSTRA local secret initialized.")


def main():
    initialize_secret(Path(__file__).resolve().parents[1] / ".local")


if __name__ == "__main__":
    main()
