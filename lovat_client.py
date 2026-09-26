"""Small client for the confirmed Lovat team-analysis endpoint."""

import os

import requests


BASE_URL = "https://api.lovat.app"


class LovatAPIError(Exception):
    """A safe, readable error that can be displayed without credentials."""


class LovatClient:
    def __init__(self):
        self._token = os.environ.get("LOVAT_TOKEN", "").strip()
        if not self._token or self._token == "your_lovat_token_here":
            raise LovatAPIError(
                "LOVAT_TOKEN is missing. Add your real token to the local .env file."
            )

    def get_team_analysis(self, team_number):
        """Return the complete parsed JSON without assuming any metric exists."""
        if isinstance(team_number, bool) or not isinstance(team_number, int) or team_number <= 0:
            raise ValueError("Team number must be a positive integer.")

        try:
            response = requests.get(
                f"{BASE_URL}/v1/analysis/category/team/{team_number}",
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=(5, 30),  # Connection timeout, then read timeout (seconds).
                allow_redirects=False,
            )
            response.raise_for_status()
        except requests.exceptions.Timeout:
            raise LovatAPIError("Lovat request timed out. Try again later.") from None
        except requests.exceptions.HTTPError as error:
            status = error.response.status_code
            if status in (401, 403):
                message = "Check your local LOVAT_TOKEN and its API permissions."
            elif status == 429:
                message = "Request limit reached. Wait before trying again."
            else:
                message = "The team-analysis request failed. Try again later."
            raise LovatAPIError(f"Lovat HTTP {status}: {message}") from None
        except requests.exceptions.RequestException:
            # Do not expose exception text, headers, or server error bodies.
            raise LovatAPIError(
                "Unable to contact Lovat. Check your network and token formatting."
            ) from None

        if 300 <= response.status_code < 400:
            raise LovatAPIError("Lovat returned an unexpected redirect; request stopped.")

        try:
            return response.json()
        except ValueError:
            raise LovatAPIError("Lovat returned an invalid JSON response.") from None
