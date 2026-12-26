"""Existing strategy engine with durable owner-bound request claiming."""

import json
from pathlib import Path
from competition_web_backend import CompetitionBackend, CompetitionError
from platform_store import StateConflict

STATE_FIELDS = ("event", "matches", "selected", "result", "details", "schedule_state")


class DurableBackend(CompetitionBackend):
    def __init__(self, output, store, workspace, owner, hardware, **kwargs):
        super().__init__(output, **kwargs)
        self.store, self.workspace, self.owner, self.hardware_store = (
            store,
            workspace,
            owner,
            hardware,
        )
        self.workspace_id = workspace["id"]
        state = workspace["state"]
        for key in STATE_FIELDS:
            if key in state:
                setattr(self, key, state[key])
        run = state.get("run")
        if run:
            import re

            if not re.fullmatch("[a-f0-9]{24}", run):
                raise ValueError("Invalid saved run.")
            self.folder = Path(output) / run
        if workspace["status"] in ("prepared", "approved"):
            self.prepared = workspace["prepared"]
        if (
            workspace["status"] == "succeeded"
            and self.folder
            and (self.folder / "combined_strategy.json").exists()
        ):
            from competition_run_history import load_run

            saved = load_run(output, self.folder.name)
            self.result = saved.result
            self.details = saved.details

    def state(self):
        out = {key: getattr(self, key) for key in STATE_FIELDS}
        out["run"] = self.folder.name if self.folder else None
        return out

    def generate(self):
        if self.prepared is None:
            raise CompetitionError("Prepare and review a new request first.")
        from match_readiness import assess_readiness

        if assess_readiness(self.prepared)["blockPaid"]:
            raise CompetitionError(
                "Insufficient usable scouting evidence. Inspect sources and prepare again before payment."
            )
        snapshot = self.prepared["package"]["payload"].get("hardwareSnapshot")
        hardware_hash = snapshot["snapshotSha256"] if snapshot else ""
        try:
            if snapshot:
                # Serialize all SQLite hardware writers across processes until the
                # durable paid claim has committed. A crash releases the lock; an
                # already committed claim remains consumed and cannot be retried.
                from hardware_strategy import snapshot_current

                self.hardware_store._initialize()
                with self.hardware_store._connect() as hardware_db:
                    hardware_db.execute("BEGIN IMMEDIATE")
                    if not snapshot_current(self.hardware_store, snapshot):
                        self.prepared = None
                        raise CompetitionError(
                            "Hardware observations changed. Prepare and review a new request before payment."
                        )
                    claim = self.store.claim_generation(
                        self.workspace_id,
                        self.owner,
                        self.prepared["requestSha256"],
                        hardware_hash,
                        consent=True,
                    )
            else:
                claim = self.store.claim_generation(
                    self.workspace_id,
                    self.owner,
                    self.prepared["requestSha256"],
                    hardware_hash,
                    consent=True,
                )
        except (ValueError, StateConflict):
            self.prepared = None
            raise CompetitionError(
                "This request is no longer eligible or has already been attempted. No repeat call was made."
            ) from None
        self.prepared = claim[
            "prepared"
        ]  # Immutable stored request, never browser-provided data.
        try:
            super().generate()
            usage = (
                json.loads((self.folder / "combined_usage.json").read_text())
                if self.folder and (self.folder / "combined_usage.json").exists()
                else None
            )
            self.store.finish_generation(
                claim["id"],
                self.owner,
                "succeeded",
                result={"run": self.folder.name},
                usage=usage,
            )
        except Exception:
            # We cannot safely infer whether the provider received a failed call.
            # Preserve a durable uncertain outcome, never automatically repeat it.
            self.prepared = None
            try:
                self.store.finish_generation(claim["id"], self.owner, "uncertain")
            except (ValueError, OSError):
                pass
            raise
