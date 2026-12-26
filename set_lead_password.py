"""Choose/reset the local lead password without exposing it to browser or logs."""

from getpass import getpass
from pathlib import Path
from lead_auth import set_password
import argparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--role",
        choices=("lead", "admin"),
        default="lead",
        help="Set the local lead or administrator passphrase",
    )
    args = parser.parse_args()
    try:
        password = getpass("New lead passphrase (at least 10 characters): ")
        if password != getpass("Repeat lead passphrase: "):
            print("Passphrases did not match. Nothing changed.")
            return 1
        filename = "admin_auth.json" if args.role == "admin" else "lead_auth.json"
        set_password(
            Path(__file__).resolve().parent / "local_data" / filename, password
        )
        print("Local access password saved. Open the matching sign-in page in the app.")
        return 0
    except (ValueError, OSError, EOFError, KeyboardInterrupt):
        print("Password was not saved. Use a passphrase of 10–200 characters.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
