from pathlib import Path
from secrets import token_urlsafe


def main():
    local = Path(__file__).resolve().parents[1] / ".local"
    local.mkdir(mode=0o700, exist_ok=True)
    key = local / "secret.key"
    try:
        with key.open("x", encoding="ascii") as stream:
            stream.write(token_urlsafe(64) + "\n")
    except FileExistsError:
        print("Existing COSTRA secret preserved.")
    else:
        print("COSTRA local secret initialized.")


if __name__ == "__main__":
    main()
