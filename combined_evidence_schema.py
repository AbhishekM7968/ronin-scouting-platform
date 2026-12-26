"""Combined performance and versioned hardware evidence; Phase 5 stays unchanged."""

from typing import Annotated, Literal, Union
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from hardware_strategy import SNAPSHOT_VERSION

# Retain the version on existing performance annotations for saved-result compatibility.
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


class HardwareEvidence(EvidenceBase):
    source: Literal["hardware"]
    snapshotVersion: Literal[SNAPSHOT_VERSION]
    snapshotSha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    claimId: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    fieldPath: Literal["/value"]
    value: Union[str, int, float, bool]


Evidence = Annotated[
    Union[
        HistoricalEvidence,
        CurrentEventReportEvidence,
        CurrentEventMatchDerivedEvidence,
        HardwareEvidence,
    ],
    Field(discriminator="source"),
]
EVIDENCE_ADAPTER = TypeAdapter(Evidence)
