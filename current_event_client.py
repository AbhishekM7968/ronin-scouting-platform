"""Read-only Phase 6B endpoints, isolated from the historical strategy client."""

import re
from lovat_client import LovatClient


def path_identifier(value):
    """Allow a single identifier, never a URL, query, or extra path segment."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError(
            "Expected a nonempty Lovat identifier using letters, digits, underscores or hyphens."
        )
    return value


class CurrentEventClient(LovatClient):
    # Inherit the existing token loading, GET-only transport, timeout and safe errors.
    def get_event_catalog(self):
        """Exact GET/query verified in the deployed Lovat dashboard frontend."""
        return self._get_json("/v1/manager/tournaments?filter=")

    def get_event_schedule(self, tournament_key):
        return self._get_json(f"/v1/manager/matches/{path_identifier(tournament_key)}")

    def get_tournament_sources(self):
        """Read the verified source-selection endpoint; no settings writes."""
        return self._get_json("/v1/manager/settings/tournamentsource")

    def get_team_notes(self, team_number):
        if type(team_number) is not int or team_number <= 0:
            raise ValueError("Team number must be a positive integer.")
        return self._get_json(f"/v1/analysis/notes/team/{team_number}")

    def get_scout_reports(self, match_identity):
        return self._get_json(
            f"/v1/analysis/scoutreports/match/{path_identifier(match_identity)}"
        )

    def get_report_metrics(self, report_uuid):
        return self._get_json(
            f"/v1/analysis/metrics/scoutreport/{path_identifier(report_uuid)}"
        )

    def get_report_timeline(self, report_uuid):
        return self._get_json(
            f"/v1/analysis/timeline/scoutreport/{path_identifier(report_uuid)}"
        )
