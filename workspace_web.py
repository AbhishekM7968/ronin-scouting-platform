"""Small owner-isolated WSGI dispatcher around the existing competition app."""

from hashlib import sha256
from hmac import compare_digest
from http.cookies import SimpleCookie
from html import escape
import io
import os
from pathlib import Path
import secrets
from threading import RLock
from urllib.parse import parse_qs

from durable_strategy import DurableBackend
from platform_store import AccessDenied, StateConflict

ADMIN_VIEWS = {"admin", "connections", "scout-settings"}
ADMIN_ACTIONS = {
    "scout-links-save",
    "sheet-preview",
    "sheet-save",
    "sheet-sync-now",
    "sheet-sync-responses",
    "member-update",
}
PUBLIC_VIEWS = {"", "hub", "hardware"}


class WorkspaceRouter:
    def __init__(self, public_app, store, mode="local", origin=None):
        self.public_app, self.store, self.mode = public_app, store, mode
        self.host = public_app.host
        self.origin = origin or "http://" + self.host
        self.csrf = public_app.csrf
        self.lead_access = False
        self.access_role = "scout"
        self.locks = {}
        self.map_lock = RLock()
        self.paid_disabled = False
        self.paid_google_subject = (
            os.getenv("RONIN_PAID_GOOGLE_SUBJECT", "").strip()
            if mode == "production"
            else None
        )

    def may_generate(self, user):
        if (
            not user
            or user["role"] != "admin"
            or not user["can_generate"]
            or self.paid_disabled
        ):
            return False
        if self.mode != "production":
            return True
        return (
            bool(self.paid_google_subject)
            and self.paid_google_subject.isascii()
            and self.paid_google_subject.isdigit()
            and user["issuer"] == "https://accounts.google.com"
            and compare_digest(user["subject"], self.paid_google_subject)
        )

    def error(self, start, status, message):
        start(
            status,
            [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
            ],
        )
        return [
            (
                "<main><h1>"
                + escape(message)
                + '</h1><a href="/?view=hub">Back to Scout Hub</a></main>'
            ).encode()
        ]

    def local_user(self):
        if self.mode != "local" or not self.lead_access:
            return None
        role = self.access_role
        if role not in ("lead", "admin"):
            return None
        user = self.store.find_user("local-development", role)
        if not user:
            user = self.store.put_user(
                "local-development", role, role, can_generate=True
            )
        return user

    def __call__(self, env, start):
        if env.get("HTTP_HOST") != self.host or env.get("PATH_INFO") != "/":
            return self.error(
                start, "403 Forbidden", "Use the configured Ronin website."
            )
        method = env.get("REQUEST_METHOD")
        if method not in ("GET", "POST"):
            return self.error(start, "405 Method Not Allowed", "Use the page controls.")
        query = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True)
        if any(len(v) != 1 for v in query.values()):
            return self.error(start, "400 Bad Request", "Choose one page.")
        view = query.get("view", [""])[0]
        user = env.get("ronin.user") if self.mode == "production" else self.local_user()
        if user:
            user = self.store.get_user(
                user["id"]
            )  # Recheck revocation/role on every request.
            if not user or not user["active"]:
                return self.error(
                    start, "403 Forbidden", "Access is no longer authorized."
                )
        role = user["role"] if user else "scout"
        values = {}
        body = b""
        csrf = (
            (env.get("ronin.session") or {}).get("csrf")
            if self.mode == "production" and user
            else self.csrf
        )
        if method == "POST":
            if env.get("HTTP_ORIGIN") not in (None, self.origin):
                return self.error(start, "403 Forbidden", "Invalid origin.")
            try:
                length = int(env.get("CONTENT_LENGTH") or 0)
                if not 0 < length < (800_000 if view == "review" else 8192):
                    raise ValueError()
                body = env["wsgi.input"].read(length)
                values = parse_qs(body.decode())
                if any(len(v) != 1 for v in values.values()):
                    raise ValueError()
            except (ValueError, UnicodeError):
                return self.error(start, "400 Bad Request", "Invalid form.")
            if not compare_digest(values.get("csrf", [""])[0], csrf or ""):
                return self.error(start, "403 Forbidden", "Invalid form.")
            action = values.get("action", [""])[0]
            if role not in ("lead", "admin") and action != "hardware-media-load":
                return self.error(start, "403 Forbidden", "Lead access required.")
            if action in ADMIN_ACTIONS and role != "admin":
                return self.error(
                    start, "403 Forbidden", "Administrator access required."
                )
            if action == "generate" and self.paid_disabled:
                return self.error(
                    start, "403 Forbidden", "Paid generation is disabled for staging."
                )
            if action == "generate" and not self.may_generate(user):
                return self.error(
                    start,
                    "403 Forbidden",
                    "Paid generation requires an authorized administrator.",
                )
        else:
            action = ""
        if view in ADMIN_VIEWS and role != "admin":
            return self.error(start, "403 Forbidden", "Administrator access required.")
        if (
            view not in PUBLIC_VIEWS or "run" in query or "workspace" in query
        ) and role not in ("lead", "admin"):
            start(
                "303 See Other",
                [
                    (
                        "Location",
                        "/auth/login"
                        if self.mode == "production"
                        else "/?view=lead-login",
                    ),
                    ("Cache-Control", "no-store"),
                ],
            )
            return [b""]
        if role not in ("lead", "admin"):
            with self.map_lock:
                self.public_app.lead_access = False
                self.public_app.access_role = "scout-member" if user else "scout"
                self.public_app.csrf = csrf or self.csrf
                self.public_app.can_view_pit = bool(user)
                env["wsgi.input"] = io.BytesIO(body)
                captured = []
                out = b"".join(
                    self.public_app(env, lambda s, h: captured.append((s, h)))
                )
                if self.mode == "production":
                    out = out.replace(b"/?view=lead", b"/auth/login")
                    if user:
                        logout = (
                            '<form class="session-signout" method="post" action="/auth/logout"><input type="hidden" name="csrf" value="'
                            + escape(csrf, quote=True)
                            + '"><button type="submit" class="secondary">Sign out</button></form>'
                        ).encode()
                        out = out.replace(b"</nav>", logout + b"</nav>", 1)
                start(*captured[0])
                return [out]
        cookie_name = "ronin_work_" + user["id"][:12]
        try:
            cookies = SimpleCookie()
            cookies.load(env.get("HTTP_COOKIE", ""))
            workspace_id = query.get(
                "workspace",
                [cookies[cookie_name].value if cookie_name in cookies else ""],
            )[0]
            row = (
                self.store.get_workspace(workspace_id, user["id"])
                if workspace_id
                else self.store.create_workspace(user["id"])
            )
        except (ValueError, AccessDenied):
            return self.error(
                start,
                "403 Forbidden",
                "That strategy session is not available to this member.",
            )
        with self.map_lock:
            lock = self.locks.setdefault(row["id"], RLock())
        with lock:
            try:
                return self.dispatch(
                    env, start, user, row, cookie_name, csrf, values, body, action, view
                )
            except (AccessDenied, StateConflict):
                return self.error(
                    start,
                    "409 Conflict",
                    "This session changed or is already in progress. Reload; do not repeat a paid request.",
                )
            except (ValueError, OSError):
                return self.error(
                    start,
                    "503 Service Unavailable",
                    "The session could not be loaded safely. No automatic retry.",
                )

    def dispatch(
        self, env, start, user, row, cookie_name, csrf, values, body, action, view
    ):
        from competition_web import CompetitionApp

        row = self.store.get_workspace(row["id"], user["id"])
        if row["status"] == "claimed" and action:
            return self.error(
                start,
                "409 Conflict",
                "Generation is in progress or its outcome is unknown. Do not retry.",
            )
        owner_output = Path(self.public_app.backend.output) / "users" / user["id"]
        backend = DurableBackend(
            owner_output,
            self.store,
            row,
            user["id"],
            self.public_app.hardware,
            encoding=self.public_app.backend.encoding,
            client_factory=self.public_app.backend.client_factory,
        )
        app = CompetitionApp(
            backend,
            recent_path=owner_output / "recent.json",
            catalog=self.public_app.catalog,
            hardware_path=self.public_app.hardware.path,
            scout_links_path=self.public_app.scout_links.path,
        )
        app.host = self.host
        app.origin = self.origin
        app.csrf = csrf
        app.lead_access = True
        app.access_role = user["role"]
        app.can_generate = self.may_generate(user)
        app.paid_disabled = self.paid_disabled
        app.can_view_pit = True
        app.platform_store = self.store
        app.current_user = user
        app.auth_mode = self.mode
        ui = row["state"].get("ui", {})
        for key in (
            "import_draft",
            "sheet_draft",
            "scout_message",
            "hardware_message",
            "message",
        ):
            if key in ui:
                setattr(app, key, ui[key])
        app.message = ui.get("message", row["state"].get("message", ""))
        if row["status"] in ("claimed", "uncertain"):
            app.message = "Generation outcome is uncertain or still in progress. This request cannot be repeated automatically."
        snapshot = (
            backend.prepared["package"]["payload"].get("hardwareSnapshot")
            if backend.prepared
            else None
        )
        if snapshot:
            from hardware_strategy import snapshot_current

            if not snapshot_current(app.hardware, snapshot):
                backend.prepared = None
                app.message = (
                    "Hardware changed. Prepare and review a new strategy request."
                )
                row = self.store.save_workspace(
                    row["id"], user["id"], backend.state(), row["revision"]
                )
        if action == "member-update":
            get = lambda key: values.get(key, [""])[0]
            self.store.update_member(
                user["id"],
                get("member"),
                get("role"),
                get("can_generate") == "yes",
                get("active") == "yes",
                int(get("revision")),
            )
            start(
                "303 See Other",
                [("Location", "/?view=admin"), ("Cache-Control", "no-store")],
            )
            return [b""]
        editing = action in ("load", "select", "new", "prepare")
        if editing:
            row = self.store.save_workspace(
                row["id"], user["id"], backend.state(), row["revision"]
            )
        env["wsgi.input"] = io.BytesIO(body)
        captured = []
        out = b"".join(app(env, lambda s, h: captured.append((s, h))))
        if editing:
            state = backend.state()
            state["ui"] = {
                key: getattr(app, key)
                for key in (
                    "import_draft",
                    "sheet_draft",
                    "scout_message",
                    "hardware_message",
                    "message",
                )
            }
            if backend.prepared:
                hw = backend.prepared["package"]["payload"].get("hardwareSnapshot", {})
                self.store.prepare_request(
                    row["id"],
                    user["id"],
                    backend.prepared,
                    hw.get("snapshotSha256", ""),
                    state,
                    row["revision"],
                )
            else:
                self.store.save_workspace(row["id"], user["id"], state, row["revision"])
        elif env["REQUEST_METHOD"] == "POST" and action != "generate":
            state = backend.state()
            state["ui"] = {
                key: getattr(app, key)
                for key in (
                    "import_draft",
                    "sheet_draft",
                    "scout_message",
                    "hardware_message",
                    "message",
                )
            }
            self.store.update_workspace_state(
                row["id"], user["id"], state, row["revision"]
            )
        status, headers = captured[0]
        if self.mode == "production" and status.startswith("200"):
            logout = (
                '<form class="session-signout" method="post" action="/auth/logout"><input type="hidden" name="csrf" value="'
                + escape(csrf, quote=True)
                + '"><button type="submit" class="secondary">Sign out</button></form>'
            ).encode()
            out = out.replace(b"</nav>", logout + b"</nav>", 1)
        headers = [(k, v) for k, v in headers if k.lower() != "content-length"]
        cookie = f"{cookie_name}={row['id']}; HttpOnly; SameSite=Strict; Path=/; Max-Age=14400"
        if self.origin.startswith("https:"):
            cookie += "; Secure"
        start(status, headers + [("Set-Cookie", cookie)])
        return [out]
