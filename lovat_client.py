"""Small client for the confirmed Lovat team-analysis endpoints."""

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
        """Return the raw numerical category response (the original method)."""
        return self._get_team_data(team_number, "category")

    def get_team_breakdown(self, team_number):
        """Return the raw behavioral breakdown response."""
        return self._get_team_data(team_number, "breakdown")

    def get_complete_team_analysis(self, team_number):
        """Combine both raw responses; fail clearly if either request fails."""
        return {
            "teamNumber": team_number,
            "category": self.get_team_analysis(team_number),
            "breakdown": self.get_team_breakdown(team_number),
        }

    def _get_team_data(self, team_number, analysis_type):
        if (
            isinstance(team_number, bool)
            or not isinstance(team_number, int)
            or team_number <= 0
        ):
            raise ValueError("Team number must be a positive integer.")

        try:
            return self._get_json(f"/v1/analysis/{analysis_type}/team/{team_number}")
        except LovatAPIError as error:
            raise LovatAPIError(
                f"Team {team_number} {analysis_type} request failed: {error}"
            ) from None

    def _get_json(self, path):
        """Share authentication, timeouts, and safe errors across both endpoints."""
        try:
            response = requests.get(
                f"{BASE_URL}{path}",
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
            raise LovatAPIError(
                "Lovat returned an unexpected redirect; request stopped."
            )

        try:
            return response.json()
        except ValueError:
            raise LovatAPIError("Lovat returned an invalid JSON response.") from None
