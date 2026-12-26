"""User-run Google sign-in for the local app. No sheet reads or writes here."""

import json
import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from pit_sheet_sync import SCOPE


def validated_client(path):
    data = json.loads(Path(path).read_text())
    client = data.get("installed", {})
    if (
        client.get("auth_uri") != "https://accounts.google.com/o/oauth2/auth"
        or client.get("token_uri") != "https://oauth2.googleapis.com/token"
        or not client.get("client_id")
    ):
        raise ValueError("Use a Google Desktop OAuth client JSON file.")
    return data


def save_token(path, credentials):
    path = Path(path)
    # Credentials are confined to ignored local_data, never arbitrary/browser paths.
    local = (Path(__file__).resolve().parent / "local_data").resolve()
    if not path.resolve().is_relative_to(local):
        raise ValueError("Save the Google token under local_data only.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise ValueError("Invalid Google token location.")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as output:
        output.write(credentials.to_json())
    path.chmod(0o600)


def main():
    root = Path(__file__).resolve().parent
    load_dotenv(root / ".env")
    client = os.environ.get("GOOGLE_OAUTH_CLIENT_FILE", "")
    if not client:
        print(
            "Set GOOGLE_OAUTH_CLIENT_FILE in .env to your Google Desktop OAuth client file under local_data. IUSD may require administrator approval."
        )
        return 1
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow

        # The loopback callback contains an authorization code; never log its URL.
        for name in (
            "google_auth_oauthlib.flow",
            "requests_oauthlib.oauth2_session",
            "oauthlib",
        ):
            logging.getLogger(name).disabled = True
        flow = InstalledAppFlow.from_client_config(
            validated_client(client), scopes=[SCOPE], autogenerate_code_verifier=True
        )
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            timeout_seconds=180,
            authorization_prompt_message="Sign in with the account that can read the response Sheet. Approve read-only Sheets access; school accounts may require administrator approval.",
            success_message="Google sign-in received. Return to the terminal to check completion.",
            prompt="select_account",
            access_type="offline",
        )
        if not credentials or not credentials.has_scopes([SCOPE]):
            raise ValueError("Read-only Sheets access was not granted.")
        token = root / "local_data/hardware/google_sheets_token.json"
        save_token(token, credentials)
        print(
            "Google Sheets read-only sign-in saved locally. Return to Lead Tools → Pit data connection to read columns and enable checks."
        )
        return 0
    except Exception:
        print(
            "Google sign-in was not completed. Check the Desktop OAuth client and IUSD app restrictions. No sheet data was changed."
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
