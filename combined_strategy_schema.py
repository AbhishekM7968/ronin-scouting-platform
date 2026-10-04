"""Phase 6E output shape: Phase 5 sections with the strict Phase 6D evidence union."""

from copy import deepcopy
from pydantic import Field
from openai.lib._parsing._responses import type_to_text_format_param

from combined_evidence_schema import Evidence
from strategy_schema import (StrictModel, MatchSummary, RobotAssignment, Plan,
                             AutonomousPlan, EndgamePlan, OpponentThreat,
                             DefenseAssignment, DefensivePlan, QuickPlan)


class CombinedMatchSummary(MatchSummary):
    evidence: list[Evidence]


class CombinedRobotAssignment(RobotAssignment):
    evidence: list[Evidence]


class CombinedPlan(Plan):
    evidence: list[Evidence]


class CombinedAutonomousPlan(AutonomousPlan):
    evidence: list[Evidence]


class CombinedEndgamePlan(EndgamePlan):
    evidence: list[Evidence]


class CombinedOpponentThreat(OpponentThreat):
    evidence: list[Evidence]


class CombinedDefenseAssignment(DefenseAssignment):
    evidence: list[Evidence]


class CombinedDefensivePlan(DefensivePlan):
    evidence: list[Evidence]
    assignments: list[CombinedDefenseAssignment]


class CombinedMatchStrategy(StrictModel):
    matchSummary: CombinedMatchSummary
    robotAssignments: list[CombinedRobotAssignment] = Field(min_length=3, max_length=3)
    autonomousPlan: CombinedAutonomousPlan
    teleopPlan: CombinedPlan
    opponentThreats: list[CombinedOpponentThreat]
    defensivePlan: CombinedDefensivePlan
    endgamePlan: CombinedEndgamePlan
    risksAndUncertainty: list[str]
    driveTeamQuickPlan: QuickPlan


def structured_format():
    """Export strict variants as anyOf; source literals make branches disjoint.

    Pydantic's discriminator is retained for local validation. The wire format
    uses anyOf without discriminator metadata, with identical required fields,
    source literals and extra-field restrictions in each branch.
    """
    result = deepcopy(type_to_text_format_param(CombinedMatchStrategy))

    def visit(value):
        if isinstance(value, dict):
            value.pop("discriminator", None)
            if "oneOf" in value:
                value["anyOf"] = value.pop("oneOf")
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(result)
    return result
