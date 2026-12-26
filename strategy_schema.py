"""Strict response models: evidence names a source path, never a copied value."""

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Evidence(StrictModel):
    teamNumber: int
    metricPath: str
    whyRelevant: str


class MatchSummary(StrictModel):
    ourAllianceSummary: str
    opponentAllianceSummary: str
    keyStrategicDynamic: str
    evidence: list[Evidence]


class RobotAssignment(StrictModel):
    teamNumber: int
    role: str
    reason: str
    evidence: list[Evidence]


class Plan(StrictModel):
    plan: str
    evidence: list[Evidence]


class AutonomousPlan(Plan):
    manualChecksRequired: list[str]


class EndgamePlan(Plan):
    limitations: list[str]


class OpponentThreat(StrictModel):
    teamNumber: int
    threat: str
    whyItMatters: str
    evidence: list[Evidence]


class DefenseAssignment(StrictModel):
    defenderTeamNumber: int
    targetTeamNumber: int
    reason: str
    evidence: list[Evidence]


class DefensivePlan(Plan):
    recommendDefense: bool
    assignments: list[DefenseAssignment]


class QuickPlan(StrictModel):
    auto: str
    earlyTeleop: str
    midMatch: str
    finalPhase: str


class MatchStrategy(StrictModel):
    matchSummary: MatchSummary
    robotAssignments: list[RobotAssignment] = Field(min_length=3, max_length=3)
    autonomousPlan: AutonomousPlan
    teleopPlan: Plan
    opponentThreats: list[OpponentThreat]
    defensivePlan: DefensivePlan
    endgamePlan: EndgamePlan
    risksAndUncertainty: list[str]
    driveTeamQuickPlan: QuickPlan


def validate_team_assignments(strategy, payload):
    """Schema validation alone cannot enforce membership in the current match."""
    friendly = payload["matchContext"]["ourAlliance"]
    opponent = "blue" if friendly == "red" else "red"
    our_teams = {entry["teamNumber"] for entry in payload[friendly].values()}
    their_teams = {entry["teamNumber"] for entry in payload[opponent].values()}
    assigned = [item.teamNumber for item in strategy.robotAssignments]
    if len(assigned) != 3 or set(assigned) != our_teams:
        raise ValueError(
            "Robot assignments must include exactly the three friendly teams, once each."
        )
    if any(item.teamNumber not in their_teams for item in strategy.opponentThreats):
        raise ValueError("Opponent threats must reference opponent teams only.")
    defense = strategy.defensivePlan
    if defense.recommendDefense != bool(defense.assignments):
        raise ValueError("Defense recommendation and assignments are inconsistent.")
    for assignment in defense.assignments:
        if (
            assignment.defenderTeamNumber not in our_teams
            or assignment.targetTeamNumber not in their_teams
        ):
            raise ValueError(
                "Defense assignments must pair a friendly defender with an opponent."
            )
