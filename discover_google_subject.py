"""Find the operator's Google subject locally using a verified Google ID token."""

import logging
import sys

from google.auth.transport.requests import Request
from google.oauth2.id_token import verify_oauth2_token
from google_auth_oauthlib.flow import InstalledAppFlow


def discover(client_file):
    flow = InstalledAppFlow.from_client_secrets_file(
        client_file,
        scopes=["openid", "https://www.googleapis.com/auth/userinfo.email"],
        autogenerate_code_verifier=True,
    )
    if flow.client_type != "installed":
        raise ValueError("A Desktop OAuth client is required.")
    logger = logging.getLogger("google_auth_oauthlib.flow")
    was_disabled = logger.disabled
    try:
        # The library's HTTP access log can contain the OAuth callback code.
        logger.disabled = True
        credentials = flow.run_local_server(
            host="localhost",
            bind_addr="127.0.0.1",
            port=0,
            authorization_prompt_message=None,
            timeout_seconds=180,
        )
    finally:
        logger.disabled = was_disabled
    claims = verify_oauth2_token(
        credentials.id_token, Request(), audience=flow.client_config["client_id"]
    )
    subject = claims.get("sub")
    email = claims.get("email")
    if (
        claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com")
        or claims.get("email_verified") is not True
    ):
        raise ValueError("Google account could not be verified.")
    if (
        not isinstance(subject, str)
        or not subject.isascii()
        or not subject.isdigit()
        or len(subject) > 255
        or not isinstance(email, str)
        or not email
    ):
        raise ValueError("Google identity was incomplete.")
    return email, subject


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: python discover_google_subject.py PATH_TO_DESKTOP_OAUTH_JSON")
        return 1
    try:
        email, subject = discover(args[0])
    except Exception:
        print(
            "Google identity verification did not complete. Check the Desktop OAuth client and try again."
        )
        return 1
    print("Verified Google account:", email)
    print("Google subject:", subject)
    print(
        "Check that this is your account. Keep these details private; do not share OAuth tokens."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
