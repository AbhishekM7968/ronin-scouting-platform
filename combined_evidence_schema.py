"""Phase 6D evidence only. The frozen Phase 5 response schema is unchanged."""

from typing import Annotated, Literal, Union
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

EVIDENCE_VERSION = "6D.evidence.1"
Nonempty = Annotated[str, Field(min_length=1)]


class EvidenceBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    teamNumber: Annotated[int, Field(gt=0)]
    whyRelevant: Nonempty


class HistoricalEvidence(EvidenceBase):
    source: Literal["historical"]
    metricPath: Nonempty


class CurrentEventReportEvidence(EvidenceBase):
    source: Literal["currentEventReport"]
    tournamentKey: Nonempty
    matchIdentity: Nonempty
    reportUuid: Nonempty
    fieldPath: Nonempty


class CurrentEventMatchDerivedEvidence(EvidenceBase):
    source: Literal["currentEventMatchDerived"]
    tournamentKey: Nonempty
    matchIdentity: Nonempty
    fieldPath: Nonempty


Evidence = Annotated[Union[HistoricalEvidence, CurrentEventReportEvidence,
                          CurrentEventMatchDerivedEvidence], Field(discriminator="source")]
EVIDENCE_ADAPTER = TypeAdapter(Evidence)
