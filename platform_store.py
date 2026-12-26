"""Private durable identities, owned workspaces and one-shot generation claims.

This store does not provision real provider accounts, perform authentication or
call an API. Authorization consumes server-established user IDs. Every mutation
opens a short SQLite transaction so separate workers share the same decisions.
"""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

from current_event_strategy import canonical_json, source_hash
from data_safety import ensure_no_credentials

SCHEMA_VERSION = 1
ROLES = ("scout", "lead", "admin")
TERMINAL = ("succeeded", "failed", "uncertain")


class AccessDenied(ValueError):
    """Missing, foreign, disabled or insufficiently privileged resource."""


class StateConflict(ValueError):
    """Stale or already consumed state; never a reason to repeat a paid call."""


def user_identity(issuer, subject):
    if (
        not isinstance(issuer, str)
        or not isinstance(subject, str)
        or not issuer
        or not subject
        or len(issuer) > 1000
        or len(subject) > 1000
        or any(ord(c) < 32 for c in issuer + subject)
    ):
        raise ValueError("Invalid identity.")
    return sha256((issuer + "\0" + subject).encode()).hexdigest()


def json_value(value, max_bytes=10_000_000):
    ensure_no_credentials(value)
    text = canonical_json(value)
    if len(text.encode()) > max_bytes:
        raise ValueError("Stored state is too large.")
    return text


class PlatformStore:
    def __init__(self, path, clock=None):
        self.path = Path(path)
        self.clock = clock or time.time
        self._initialize()

    def _initialize(self):
        if self.path.is_symlink():
            raise ValueError("Invalid platform storage path.")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            new = True
        except FileExistsError:
            new = False
        os.chmod(self.path, 0o600)
        with self._db() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION and not new:
                raise ValueError(
                    "Unsupported platform schema; use a tested explicit migration."
                )
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS users(
                id TEXT PRIMARY KEY, issuer TEXT NOT NULL, subject TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('scout','lead','admin')),
                can_generate INTEGER NOT NULL CHECK(can_generate IN (0,1)),
                active INTEGER NOT NULL CHECK(active IN (0,1)), revision INTEGER NOT NULL,
                UNIQUE(issuer,subject));
            CREATE TABLE IF NOT EXISTS sessions(
                token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),
                user_revision INTEGER NOT NULL,csrf TEXT NOT NULL,expires_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS workspaces(
                id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES users(id),revision INTEGER NOT NULL,
                state_json TEXT NOT NULL,status TEXT NOT NULL,request_hash TEXT,prepared_json TEXT,
                hardware_hash TEXT NOT NULL DEFAULT '',approved_hash TEXT,approved_at REAL,
                created_at REAL NOT NULL,updated_at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS workspace_owner ON workspaces(owner,updated_at);
            CREATE TABLE IF NOT EXISTS generation_attempts(
                id TEXT PRIMARY KEY,workspace_id TEXT NOT NULL REFERENCES workspaces(id),
                owner TEXT NOT NULL REFERENCES users(id),request_hash TEXT NOT NULL UNIQUE,
                hardware_hash TEXT NOT NULL,status TEXT NOT NULL,claimed_at REAL NOT NULL,
                finished_at REAL,result_json TEXT,usage_json TEXT);
            CREATE TABLE IF NOT EXISTS audit_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT,event TEXT NOT NULL,user_id TEXT,
                workspace_id TEXT,recorded_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS auth_flows(
                state TEXT PRIMARY KEY,browser_hash TEXT NOT NULL,nonce TEXT NOT NULL,
                verifier TEXT NOT NULL,expires_at REAL NOT NULL,return_view TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS login_attempts(key_hash TEXT NOT NULL,created_at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS login_attempt_key ON login_attempts(key_hash,created_at);
            """)
            if new:
                db.execute("PRAGMA user_version=1")

    @contextmanager
    def _db(self, write=False):
        if self.path.is_symlink():
            raise ValueError("Invalid platform storage path.")
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _event(self, db, event, user_id=None, workspace_id=None):
        # Fixed event names and opaque identifiers only. Never body/claims/tokens.
        if event not in (
            "user.changed",
            "session.created",
            "session.revoked",
            "workspace.created",
            "workspace.saved",
            "request.prepared",
            "request.approved",
            "generation.claimed",
            "generation.succeeded",
            "generation.failed",
            "generation.uncertain",
            "recovery.restored",
        ):
            raise ValueError("Invalid audit event.")
        db.execute(
            "INSERT INTO audit_events(event,user_id,workspace_id,recorded_at) VALUES(?,?,?,?)",
            (event, user_id, workspace_id, self.clock()),
        )

    @staticmethod
    def _user(row):
        if row is None:
            return None
        data = dict(row)
        data["can_generate"] = bool(data["can_generate"])
        data["active"] = bool(data["active"])
        return data

    def _authorized(self, db, user_id, generate=False):
        user = self._user(
            db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        )
        if (
            not user
            or not user["active"]
            or user["role"] not in ("lead", "admin")
            or (generate and (user["role"] != "admin" or not user["can_generate"]))
        ):
            raise AccessDenied("This operation is not permitted.")
        return user

    def put_user(
        self,
        issuer,
        subject,
        role="scout",
        can_generate=False,
        active=True,
        expected_revision=None,
    ):
        uid = user_identity(issuer, subject)
        if (
            role not in ROLES
            or type(can_generate) is not bool
            or type(active) is not bool
        ):
            raise ValueError("Invalid member role.")
        if role == "scout" and can_generate:
            raise ValueError("Scouts cannot generate strategies.")
        with self._db(write=True) as db:
            old = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if expected_revision is not None and (
                old is None or old["revision"] != expected_revision
            ):
                raise StateConflict("Member changed. Reload first.")
            revision = old["revision"] + 1 if old else 1
            db.execute(
                "INSERT INTO users VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET role=excluded.role,can_generate=excluded.can_generate,active=excluded.active,revision=excluded.revision",
                (uid, issuer, subject, role, int(can_generate), int(active), revision),
            )
            db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            self._event(db, "user.changed", uid)
        return self.get_user(uid)

    def bootstrap_google_admin(self, subject):
        """One-time operator provisioning for a previously verified Google subject."""
        issuer = "https://accounts.google.com"
        uid = user_identity(issuer, subject)
        with self._db(write=True) as db:
            if (
                db.execute("SELECT 1 FROM users LIMIT 1").fetchone()
                or db.execute(
                    "SELECT 1 FROM audit_events WHERE event='user.changed' LIMIT 1"
                ).fetchone()
            ):
                raise StateConflict(
                    "Initial administrator setup is already completed or membership exists."
                )
            db.execute(
                "INSERT INTO users VALUES(?,?,?,?,?,?,?)",
                (uid, issuer, subject, "admin", 1, 1, 1),
            )
            self._event(db, "user.changed", uid)
        return self.get_user(uid)

    def update_member(
        self, actor_id, target_id, role, can_generate, active, expected_revision
    ):
        """Admin-only changes to an already allowlisted member; never creates one."""
        if (
            role not in ROLES
            or type(can_generate) is not bool
            or type(active) is not bool
        ):
            raise ValueError("Invalid member role.")
        if role == "scout" and can_generate:
            raise ValueError("Scouts cannot generate strategies.")
        with self._db(write=True) as db:
            actor = self._authorized(db, actor_id)
            if actor["role"] != "admin":
                raise AccessDenied("Administrator access is required.")
            target = db.execute(
                "SELECT * FROM users WHERE id=?", (target_id,)
            ).fetchone()
            if target is None:
                raise AccessDenied("Member is not available.")
            if (
                type(expected_revision) is not int
                or target["revision"] != expected_revision
            ):
                raise StateConflict("Member changed. Reload first.")
            if (
                target["role"] == "admin"
                and target["active"]
                and (role != "admin" or not active)
            ):
                administrators = db.execute(
                    "SELECT COUNT(*) FROM users WHERE role='admin' AND active=1"
                ).fetchone()[0]
                if administrators <= 1:
                    raise StateConflict("Keep at least one active administrator.")
            db.execute(
                "UPDATE users SET role=?,can_generate=?,active=?,revision=revision+1 WHERE id=?",
                (role, int(can_generate), int(active), target_id),
            )
            db.execute("DELETE FROM sessions WHERE user_id=?", (target_id,))
            self._event(db, "user.changed", target_id)
        return self.get_user(target_id)

    def get_user(self, user_id):
        with self._db() as db:
            return self._user(
                db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            )

    def find_user(self, issuer, subject):
        return self.get_user(user_identity(issuer, subject))

    def list_users(self):
        with self._db() as db:
            return [
                self._user(row)
                for row in db.execute("SELECT * FROM users ORDER BY issuer,subject")
            ]

    def create_session(self, user_id, ttl=14400):
        if type(ttl) is not int or not 0 < ttl <= 14400:
            raise ValueError("Invalid session duration.")
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        expiry = self.clock() + ttl
        with self._db(write=True) as db:
            user = self._user(
                db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            )
            if not user or not user["active"]:
                raise AccessDenied("Member is not authorized.")
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (self.clock(),))
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?,?,?)",
                (
                    sha256(token.encode()).hexdigest(),
                    user_id,
                    user["revision"],
                    csrf,
                    expiry,
                ),
            )
            self._event(db, "session.created", user_id)
        return {"token": token, "csrf": csrf, "expiresAt": expiry, "user": user}

    def resolve_session(self, token):
        if not isinstance(token, str) or not 1 <= len(token) <= 200:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM sessions WHERE token_hash=?",
                (sha256(token.encode()).hexdigest(),),
            ).fetchone()
            if not row or row["expires_at"] <= self.clock():
                return None
            user = self._user(
                db.execute(
                    "SELECT * FROM users WHERE id=?", (row["user_id"],)
                ).fetchone()
            )
            if (
                not user
                or not user["active"]
                or user["revision"] != row["user_revision"]
            ):
                return None
            return {"csrf": row["csrf"], "expiresAt": row["expires_at"], "user": user}

    def revoke_session(self, token):
        if not isinstance(token, str):
            return
        with self._db(write=True) as db:
            row = db.execute(
                "SELECT user_id FROM sessions WHERE token_hash=?",
                (sha256(token.encode()).hexdigest(),),
            ).fetchone()
            db.execute(
                "DELETE FROM sessions WHERE token_hash=?",
                (sha256(token.encode()).hexdigest(),),
            )
            if row:
                self._event(db, "session.revoked", row["user_id"])

    def create_auth_flow(
        self, state, browser_hash, nonce, verifier, expires_at, return_view="lead"
    ):
        if (
            any(
                not isinstance(v, str) or not 1 <= len(v) <= 512
                for v in (state, browser_hash, nonce, verifier)
            )
            or not self.clock() < expires_at <= self.clock() + 900
        ):
            raise ValueError("Invalid authentication flow.")
        if return_view not in ("lead", "hub", "strategy", "admin"):
            return_view = "lead"
        with self._db(write=True) as db:
            db.execute("DELETE FROM auth_flows WHERE expires_at<=?", (self.clock(),))
            db.execute(
                "INSERT INTO auth_flows VALUES(?,?,?,?,?,?)",
                (state, browser_hash, nonce, verifier, expires_at, return_view),
            )

    def consume_auth_flow(self, state, browser_hash, now=None):
        now = self.clock() if now is None else now
        with self._db(write=True) as db:
            row = db.execute(
                "SELECT * FROM auth_flows WHERE state=?", (state,)
            ).fetchone()
            db.execute("DELETE FROM auth_flows WHERE state=?", (state,))
            if (
                row is None
                or row["expires_at"] <= now
                or row["browser_hash"] != browser_hash
            ):
                return None
            return dict(row)

    def allow_login(self, key, limit=5, window=300):
        if not isinstance(key, str) or not 0 < limit <= 100 or not 0 < window <= 3600:
            raise ValueError("Invalid login limit.")
        hashed = sha256(key.encode()).hexdigest()
        now = self.clock()
        with self._db(write=True) as db:
            db.execute(
                "DELETE FROM login_attempts WHERE created_at<=?", (now - window,)
            )
            count = db.execute(
                "SELECT COUNT(*) FROM login_attempts WHERE key_hash=?", (hashed,)
            ).fetchone()[0]
            if count >= limit:
                return False
            db.execute("INSERT INTO login_attempts VALUES(?,?)", (hashed, now))
            return True

    @staticmethod
    def _workspace(row):
        if row is None:
            return None
        out = dict(row)
        out["state"] = json.loads(out.pop("state_json"))
        prepared = out.pop("prepared_json")
        out["prepared"] = json.loads(prepared) if prepared is not None else None
        return out

    def _owned(self, db, workspace_id, owner):
        self._authorized(db, owner)
        row = db.execute(
            "SELECT * FROM workspaces WHERE id=? AND owner=?", (workspace_id, owner)
        ).fetchone()
        if row is None:
            raise AccessDenied("Workspace is not available.")
        return row

    def create_workspace(self, owner, state=None):
        value = json_value(state or {})
        workspace = secrets.token_hex(16)
        now = self.clock()
        with self._db(write=True) as db:
            self._authorized(db, owner)
            db.execute(
                "INSERT INTO workspaces(id,owner,revision,state_json,status,created_at,updated_at) VALUES(?,?,1,?,?,?,?)",
                (workspace, owner, value, "idle", now, now),
            )
            self._event(db, "workspace.created", owner, workspace)
        return self.get_workspace(workspace, owner)

    def get_workspace(self, workspace_id, owner):
        with self._db() as db:
            return self._workspace(self._owned(db, workspace_id, owner))

    def list_workspaces(self, owner):
        with self._db() as db:
            self._authorized(db, owner)
            return [
                self._workspace(row)
                for row in db.execute(
                    "SELECT * FROM workspaces WHERE owner=? ORDER BY updated_at DESC,id",
                    (owner,),
                )
            ]

    def save_workspace(self, workspace_id, owner, state, expected_revision):
        value = json_value(state)
        with self._db(write=True) as db:
            row = self._owned(db, workspace_id, owner)
            if row["revision"] != expected_revision:
                raise StateConflict("Workspace changed. Reload before editing.")
            if row["status"] == "claimed":
                raise StateConflict(
                    "Generation is in progress or outcome unknown. Do not retry."
                )
            # Every input edit invalidates the prior preparation and approval.
            db.execute(
                "UPDATE workspaces SET revision=revision+1,state_json=?,status='idle',request_hash=NULL,prepared_json=NULL,hardware_hash='',approved_hash=NULL,approved_at=NULL,updated_at=? WHERE id=?",
                (value, self.clock(), workspace_id),
            )
            self._event(db, "workspace.saved", owner, workspace_id)
        return self.get_workspace(workspace_id, owner)

    def update_workspace_state(self, workspace_id, owner, state, expected_revision):
        """Persist UI drafts without changing the frozen request or paid state."""
        value = json_value(state)
        with self._db(write=True) as db:
            row = self._owned(db, workspace_id, owner)
            if row["revision"] != expected_revision:
                raise StateConflict("Workspace changed. Reload first.")
            if row["status"] == "claimed":
                raise StateConflict(
                    "Generation is in progress or its outcome is unknown."
                )
            db.execute(
                "UPDATE workspaces SET revision=revision+1,state_json=?,updated_at=? WHERE id=?",
                (value, self.clock(), workspace_id),
            )
            self._event(db, "workspace.saved", owner, workspace_id)
        return self.get_workspace(workspace_id, owner)

    def prepare_request(
        self,
        workspace_id,
        owner,
        prepared,
        hardware_hash="",
        state=None,
        expected_revision=None,
    ):
        request = prepared.get("request")
        fingerprint = prepared.get("requestSha256")
        if not isinstance(request, dict) or fingerprint != source_hash(request):
            raise ValueError("Prepared request fingerprint does not match.")
        if (
            prepared.get("blockers")
            or prepared.get("measurements", {}).get("estimatedInput", {}).get("tokens")
            is None
        ):
            raise ValueError("Prepared request has blockers or unmeasured input.")
        if not isinstance(hardware_hash, str) or len(hardware_hash) > 128:
            raise ValueError("Invalid hardware snapshot fingerprint.")
        encoded = json_value(prepared)
        state_json = json_value(state) if state is not None else None
        with self._db(write=True) as db:
            row = self._owned(db, workspace_id, owner)
            if expected_revision is not None and row["revision"] != expected_revision:
                raise StateConflict("Workspace changed. Prepare again.")
            if row["status"] == "claimed":
                raise StateConflict(
                    "Generation is in progress or outcome unknown. Do not retry."
                )
            db.execute(
                "UPDATE workspaces SET revision=revision+1,state_json=?,status='prepared',request_hash=?,prepared_json=?,hardware_hash=?,approved_hash=NULL,approved_at=NULL,updated_at=? WHERE id=?",
                (
                    state_json if state_json is not None else row["state_json"],
                    fingerprint,
                    encoded,
                    hardware_hash,
                    self.clock(),
                    workspace_id,
                ),
            )
            self._event(db, "request.prepared", owner, workspace_id)
        return self.get_workspace(workspace_id, owner)

    def approve_request(self, workspace_id, owner, request_hash):
        with self._db(write=True) as db:
            self._authorized(db, owner, generate=True)
            row = self._owned(db, workspace_id, owner)
            if row["status"] != "prepared" or row["request_hash"] != request_hash:
                raise StateConflict("Approval does not match the prepared request.")
            db.execute(
                "UPDATE workspaces SET status='approved',approved_hash=?,approved_at=?,revision=revision+1,updated_at=? WHERE id=?",
                (request_hash, self.clock(), self.clock(), workspace_id),
            )
            self._event(db, "request.approved", owner, workspace_id)
        return self.get_workspace(workspace_id, owner)

    def claim_generation(
        self, workspace_id, owner, request_hash, hardware_hash="", consent=False
    ):
        with self._db(write=True) as db:
            self._authorized(db, owner, generate=True)
            row = self._owned(db, workspace_id, owner)
            allowed = (
                row["status"] == "approved" and row["approved_hash"] == request_hash
            )
            if consent is True and row["status"] == "prepared":
                allowed = True
            if not allowed or row["request_hash"] != request_hash:
                raise StateConflict("A matching explicit approval is required.")
            if row["hardware_hash"] != hardware_hash:
                raise StateConflict("Hardware changed. Prepare and review again.")
            prepared = json.loads(row["prepared_json"])
            if source_hash(prepared["request"]) != request_hash:
                raise StateConflict("Frozen request integrity failed.")
            attempt = secrets.token_hex(16)
            now = self.clock()
            try:
                db.execute(
                    "INSERT INTO generation_attempts(id,workspace_id,owner,request_hash,hardware_hash,status,claimed_at) VALUES(?,?,?,?,?,'claimed',?)",
                    (attempt, workspace_id, owner, request_hash, hardware_hash, now),
                )
            except sqlite3.IntegrityError:
                raise StateConflict(
                    "This exact request has already been attempted. No retry is allowed."
                ) from None
            db.execute(
                "UPDATE workspaces SET status='claimed',approved_hash=?,approved_at=?,revision=revision+1,updated_at=? WHERE id=?",
                (request_hash, row["approved_at"] or now, now, workspace_id),
            )
            if consent is True:
                self._event(db, "request.approved", owner, workspace_id)
            self._event(db, "generation.claimed", owner, workspace_id)
            return {
                "id": attempt,
                "workspace_id": workspace_id,
                "owner": owner,
                "request_hash": request_hash,
                "prepared": prepared,
                "status": "claimed",
            }

    def finish_generation(self, attempt_id, owner, status, result=None, usage=None):
        if status not in TERMINAL:
            raise ValueError("Invalid generation outcome.")
        result_json = json_value(result) if result is not None else None
        usage_json = json_value(usage, 100_000) if usage is not None else None
        with self._db(write=True) as db:
            # Bookkeeping for a previously authorized provider call must still
            # complete if a member is disabled while that call is in flight.
            row = db.execute(
                "SELECT * FROM generation_attempts WHERE id=? AND owner=?",
                (attempt_id, owner),
            ).fetchone()
            if row is None:
                raise AccessDenied("Generation attempt is not available.")
            if row["status"] != "claimed":
                raise StateConflict("Generation outcome was already recorded.")
            if status == "succeeded" and result is None:
                raise ValueError("A successful generation needs a result reference.")
            db.execute(
                "UPDATE generation_attempts SET status=?,finished_at=?,result_json=?,usage_json=? WHERE id=?",
                (status, self.clock(), result_json, usage_json, attempt_id),
            )
            db.execute(
                "UPDATE workspaces SET status=?,revision=revision+1,updated_at=? WHERE id=?",
                (status, self.clock(), row["workspace_id"]),
            )
            self._event(db, "generation." + status, owner, row["workspace_id"])
        return {
            "id": attempt_id,
            "owner": owner,
            "status": status,
            "result": result,
            "usage": usage,
            "outcomeUncertain": status == "uncertain",
        }

    def record_generation_result(
        self, workspace_id, owner, status, result=None, usage=None
    ):
        """Convenience for the currently claimed attempt, still owner checked."""
        with self._db() as db:
            self._owned(db, workspace_id, owner)
            row = db.execute(
                "SELECT id FROM generation_attempts WHERE workspace_id=? AND owner=? AND status='claimed'",
                (workspace_id, owner),
            ).fetchone()
            if row is None:
                raise StateConflict("There is no active generation claim.")
            attempt_id = row["id"]
        return self.finish_generation(attempt_id, owner, status, result, usage)

    def get_attempt(self, attempt_id, owner):
        with self._db() as db:
            self._authorized(db, owner)
            row = db.execute(
                "SELECT * FROM generation_attempts WHERE id=? AND owner=?",
                (attempt_id, owner),
            ).fetchone()
            if row is None:
                raise AccessDenied("Generation attempt is not available.")
            out = dict(row)
            for key in ("result", "usage"):
                raw = out.pop(key + "_json")
                out[key] = json.loads(raw) if raw is not None else None
            # A persisted claimed attempt after restart stays blocked/uncertain. The
            # app must never infer that an absent result means no provider charge.
            out["outcomeUncertain"] = out["status"] in ("claimed", "uncertain")
            return out

    def diagnostics(self, actor_id):
        """Admin-only health counts; no request contents, tokens or user names."""
        with self._db() as db:
            actor = self._authorized(db, actor_id)
            if actor["role"] != "admin":
                raise AccessDenied("Administrator access is required.")
            users = db.execute(
                "SELECT COUNT(*),COALESCE(SUM(active),0) FROM users"
            ).fetchone()
            statuses = {
                status: 0 for status in ("claimed", "succeeded", "failed", "uncertain")
            }
            for row in db.execute(
                "SELECT status,COUNT(*) AS n FROM generation_attempts GROUP BY status"
            ):
                if row["status"] in statuses:
                    statuses[row["status"]] = row["n"]
            return {
                "schemaVersion": SCHEMA_VERSION,
                "users": {"total": users[0], "active": users[1]},
                "workspaces": db.execute("SELECT COUNT(*) FROM workspaces").fetchone()[
                    0
                ],
                "generations": statuses,
                "pendingAttempts": statuses["claimed"] + statuses["uncertain"],
                "databaseBytes": self.path.stat().st_size,
            }

    def audit_events(self, limit=100):
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid event limit.")
        with self._db() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)
                )
            ]

    def backup(self, destination):
        destination = Path(destination)
        if destination.is_symlink() or destination.resolve() == self.path.resolve():
            raise ValueError("Use a new separate backup path.")
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            with self._db() as source:
                target = sqlite3.connect(destination)
                try:
                    source.backup(target)
                    if (
                        target.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                        or target.execute("PRAGMA foreign_key_check").fetchone()
                    ):
                        raise ValueError("Backup integrity failed.")
                finally:
                    target.close()
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return destination


def restore_platform_backup(snapshot, destination):
    """Restore into a NEW file only and revoke all restored authentication state.

    The operator must stop the application and explicitly select this new path.
    Never rewrites the running store or infers that a claimed call is safe to retry.
    """
    snapshot = Path(snapshot)
    destination = Path(destination)
    if (
        snapshot.is_symlink()
        or not snapshot.is_file()
        or destination.is_symlink()
        or destination.resolve() == snapshot.resolve()
    ):
        raise ValueError("Use a separate existing snapshot and new restore path.")
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        source = sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True)
        target = sqlite3.connect(destination)
        try:
            if (
                source.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
                or source.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            ):
                raise ValueError("Unsupported or invalid snapshot.")
            source.backup(target)
            if target.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Snapshot has broken references.")
            target.execute("DELETE FROM sessions")
            target.execute("DELETE FROM auth_flows")
            target.commit()
        finally:
            source.close()
            target.close()
        restored = PlatformStore(destination)
        with restored._db(write=True) as db:
            restored._event(db, "recovery.restored")
        return restored
    except Exception:
        destination.unlink(missing_ok=True)
        raise
