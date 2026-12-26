"""Frozen, source-backed hardware context; never a performance or capability score.

Only confirmed, active, undisputed observations can enter a strategy snapshot.
Public research suggestions and pit reports remain audit/profile material until a
lead confirms them. Historical configuration is not proof of current performance.
"""

from copy import deepcopy
from hashlib import sha256
import json

from hardware_store import FIELDS, identity, validate_value

SNAPSHOT_VERSION = "10.hardware.1"


def _json(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _hash(value):
    return sha256(_json(value).encode("utf-8")).hexdigest()


def _known(value):
    # Do not use truthiness: a recorded zero is a real value.
    return value is not None and value != "unknown" and value != ""


def _active_claims(store, teams, season, event_key):
    """One read transaction freezes all six teams consistently without DB writes."""
    histories = {team: [] for team in teams}
    if not store.path.exists():
        return histories
    with store._connect(read_only=True) as database:
        database.execute("BEGIN")
        marks = ",".join("?" for _ in teams)
        rows = database.execute(
            "SELECT * FROM claims WHERE season=? AND team IN ("
            + marks
            + ") ORDER BY claim_id",
            [season, *teams],
        )
        for row in rows:
            claim = store._claim(row)
            histories[claim["teamNumber"]].append(claim)
    for team, history in histories.items():
        retired = {claim["supersedes"] for claim in history if claim.get("supersedes")}
        histories[team] = [
            claim
            for claim in history
            if claim["claimId"] not in retired
            and claim["eventKey"] in (None, event_key)
        ]
    return histories


def build_hardware_snapshot(store, teams, season, event_key=None):
    """Freeze all applicable source revisions and only eligible hardware values.

    An event-specific observation prevents silent season fallback for that field.
    If its status/value is not confirmed and undisputed, omit the field. Conflicting
    known observations (including unverified suggestions) require manual review;
    no latest-report selection or averaging is performed.
    """
    teams = list(teams)
    if len(teams) != 6 or len(set(teams)) != 6:
        raise ValueError(
            "A hardware snapshot requires six unique positive team numbers."
        )
    for team in teams:
        identity(team, season, event_key)
    _, season, event_key = identity(teams[0], season, event_key)
    teams.sort()
    histories = _active_claims(store, teams, season, event_key)
    snapshot = {
        "schemaVersion": SNAPSHOT_VERSION,
        "season": season,
        "tournamentKey": event_key,
        "sourceRevisionSha256": _hash(histories),
        "teams": {},
    }
    for team in teams:
        claims, omissions = [], []
        active = histories[team]
        for field in FIELDS:
            event_claims = [
                claim
                for claim in active
                if claim["field"] == field and claim["eventKey"] == event_key
            ]
            scoped = event_claims or [
                claim
                for claim in active
                if claim["field"] == field and claim["eventKey"] is None
            ]
            if not scoped:
                omissions.append({"field": field, "reason": "missing"})
                continue
            if any(claim["status"] == "disputed" for claim in scoped):
                omissions.append({"field": field, "reason": "disputed"})
                continue
            known = [claim for claim in scoped if _known(claim["value"])]
            if len({_json(claim["value"]) for claim in known}) > 1:
                omissions.append({"field": field, "reason": "conflicting observations"})
                continue
            confirmed = [claim for claim in known if claim["status"] == "confirmed"]
            if not confirmed:
                omissions.append(
                    {
                        "field": field,
                        "reason": "unknown" if not known else "not confirmed",
                    }
                )
                continue
            for claim in sorted(confirmed, key=lambda item: item["claimId"]):
                try:
                    validate_value(field, claim["value"])
                except ValueError:
                    omissions.append({"field": field, "reason": "invalid stored value"})
                    continue
                # Keep each source/revision separate, even when several scouts agree.
                claims.append(
                    {
                        key: deepcopy(claim.get(key))
                        for key in (
                            "claimId",
                            "teamNumber",
                            "season",
                            "eventKey",
                            "field",
                            "value",
                            "status",
                            "source",
                            "observedAt",
                            "recordedAt",
                            "supersedes",
                        )
                    }
                )
        snapshot["teams"][str(team)] = {
            "teamNumber": team,
            "claims": claims,
            "omissions": omissions,
        }
    snapshot["snapshotSha256"] = _hash(snapshot)
    return snapshot


def validate_snapshot(snapshot):
    """Check snapshot integrity and applicability before resolving citations."""
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("schemaVersion") != SNAPSHOT_VERSION
    ):
        raise ValueError("Unsupported hardware snapshot version.")
    core = {key: value for key, value in snapshot.items() if key != "snapshotSha256"}
    if _hash(core) != snapshot.get("snapshotSha256"):
        raise ValueError("Hardware snapshot integrity check failed.")
    teams = snapshot.get("teams")
    if not isinstance(teams, dict) or len(teams) != 6:
        raise ValueError("Hardware snapshot must contain six teams.")
    identifiers = set()
    for key, team in teams.items():
        identity(team["teamNumber"], snapshot["season"], snapshot["tournamentKey"])
        if key != str(team["teamNumber"]):
            raise ValueError("Hardware team identity mismatch.")
        values_by_field = {}
        for claim in team["claims"]:
            if (
                claim["claimId"] in identifiers
                or claim["teamNumber"] != team["teamNumber"]
                or claim["season"] != snapshot["season"]
                or claim["eventKey"] not in (None, snapshot["tournamentKey"])
                or claim["status"] != "confirmed"
                or not _known(claim["value"])
            ):
                raise ValueError("Hardware claim identity/status mismatch.")
            validate_value(claim["field"], claim["value"])
            previous = values_by_field.setdefault(claim["field"], _json(claim["value"]))
            if previous != _json(claim["value"]):
                raise ValueError(
                    "Conflicting hardware values cannot be cited as verified."
                )
            identifiers.add(claim["claimId"])
    return snapshot


def validate_hardware_for_payload(snapshot, payload):
    """Bind the frozen hardware source to exactly this event, season and six robots."""
    validate_snapshot(snapshot)
    teams = {
        str(team["teamNumber"])
        for alliance in ("red", "blue")
        for team in payload[alliance].values()
    }
    context = payload["matchContext"]
    event = context["tournamentKey"]
    year = context.get("season")
    if (
        year is None
        and isinstance(event, str)
        and len(event) >= 4
        and event[:4].isdigit()
    ):
        year = int(event[:4])
    if (
        set(snapshot["teams"]) != teams
        or snapshot["tournamentKey"] != event
        or type(year) is not int
        or snapshot["season"] != year
    ):
        raise ValueError(
            "Hardware snapshot does not match the event, season and six-team lineup."
        )
    return snapshot


def snapshot_current(store, snapshot):
    """Any applicable source revision invalidates a previously prepared request."""
    validate_snapshot(snapshot)
    current = build_hardware_snapshot(
        store,
        [int(team) for team in snapshot["teams"]],
        snapshot["season"],
        snapshot["tournamentKey"],
    )
    return current["snapshotSha256"] == snapshot["snapshotSha256"]


def resolve_hardware_evidence(reference, snapshot):
    """Resolve an exact typed scalar leaf from the submitted frozen snapshot only.

    This verifies source copying/applicability, not the tactical inference. A turret
    does not imply accuracy, and a dumper does not imply weak scoring.
    """
    result = {"status": "invalid", "value": None, "evidenceVersion": SNAPSHOT_VERSION}
    try:
        validate_snapshot(snapshot)
        if (
            reference.get("source") != "hardware"
            or type(reference.get("teamNumber")) is not int
            or reference.get("snapshotVersion") != SNAPSHOT_VERSION
            or reference.get("snapshotSha256") != snapshot["snapshotSha256"]
            or reference.get("fieldPath") != "/value"
        ):
            raise ValueError("Hardware citation identity or scalar leaf is invalid.")
        team = snapshot["teams"].get(str(reference["teamNumber"]))
        if not team:
            raise ValueError("Hardware citation team is outside this match.")
        matches = [
            claim
            for claim in team["claims"]
            if claim["claimId"] == reference.get("claimId")
        ]
        if len(matches) != 1:
            raise ValueError("Hardware claim is missing or ambiguous.")
        claim = matches[0]
        value = claim["value"]
        if isinstance(value, (dict, list)) or value is None:
            raise ValueError("Hardware evidence must cite a known scalar value.")
        supplied = reference.get("value")
        # bool and int compare equal in Python; citations must retain exact JSON type.
        if type(supplied) is not type(value) or supplied != value:
            raise ValueError("Hardware evidence value differs from its source.")
        result.update(
            {
                "status": "verified",
                "value": deepcopy(value),
                "teamNumber": claim["teamNumber"],
                "claimId": claim["claimId"],
                "field": claim["field"],
            }
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        result["issue"] = (
            "Hardware citation could not be verified against the frozen snapshot."
        )
    return result
