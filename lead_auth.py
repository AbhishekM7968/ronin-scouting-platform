"""Local browser lead gate: hashed password, expiring server sessions, no paid bypass.

Protects browser routes on the loopback app. It is not multi-user/cloud deployment
identity and cannot protect SQLite/files from someone controlling this computer.
"""

from collections import deque
from hashlib import scrypt, sha256
from hmac import compare_digest
from http.cookies import SimpleCookie
import io
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import time
from threading import RLock
from urllib.parse import parse_qs, urlencode

PUBLIC_VIEWS = {"", "hub", "hardware"}
LEAD_VIEWS = {
    "lead",
    "strategy",
    "runs",
    "review",
    "coverage",
    "connections",
    "scout-settings",
    "admin",
}
ADMIN_VIEWS = {"admin", "connections", "scout-settings"}
ADMIN_ACTIONS = {"scout-links-save", "sheet-preview", "sheet-save"}
TTL = 4 * 60 * 60


def set_password(path, password):
    if not isinstance(password, str) or not 10 <= len(password) <= 200:
        raise ValueError("Use a lead passphrase of 10–200 characters.")
    salt = secrets.token_hex(16)
    value = scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    data = {"version": 1, "salt": salt, "hash": value}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise ValueError("Invalid password storage path.")
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".lead-auth-")
    try:
        with os.fdopen(fd, "w") as output:
            json.dump(data, output)
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class LeadGate:
    """Fail-closed local role gate; shared passphrases are not hosted user identities.

    Serialize access to the existing single-operator backend. A production provider
    must supply named identities AND isolate prepared workflows before deployment.
    """

    def __init__(self, app, path, clock=None, admin_path=None):
        self.app = app
        self.path = Path(path)
        self.admin_path = (
            Path(admin_path) if admin_path else self.path.with_name("admin_auth.json")
        )
        self.clock = clock or time.monotonic
        self.sessions = {}
        self.failures = deque()
        self.lock = RLock()
        self.cookie = "ronin_lead_" + app.host.split(":")[-1]
        self.login_csrf = app.csrf

    def config(self, role="lead"):
        path = self.admin_path if role == "admin" else self.path
        try:
            if path.is_symlink() or path.stat().st_size > 2000:
                return None
            data = json.loads(path.read_text())
            if (
                data.get("version") != 1
                or not re.fullmatch("[a-f0-9]{32}", data.get("salt", ""))
                or not re.fullmatch("[a-f0-9]{128}", data.get("hash", ""))
            ):
                return None
            return data
        except (OSError, ValueError, TypeError):
            return None

    def fingerprint(self, role="lead"):
        data = self.config(role)
        return (
            sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            if data
            else None
        )

    def token(self, env):
        try:
            cookie = SimpleCookie()
            cookie.load(env.get("HTTP_COOKIE", ""))
            return cookie[self.cookie].value if self.cookie in cookie else ""
        except Exception:
            return ""

    def session(self, env):
        now = self.clock()
        self.sessions = {
            key: row for key, row in self.sessions.items() if row["expires"] > now
        }
        row = self.sessions.get(sha256(self.token(env).encode()).hexdigest())
        return (
            row if row and row["fingerprint"] == self.fingerprint(row["role"]) else None
        )

    def authenticated(self, env):
        return self.session(env) is not None

    def next_url(self, query):
        view = query.get("next", [query.get("view", ["lead"])[0]])[0]
        return "/?" + urlencode({"view": view if view in LEAD_VIEWS else "lead"})

    def login_page(self, query, message=""):
        from html import escape
        from competition_web_view import STYLE

        role = "admin" if query.get("role", ["lead"])[0] == "admin" else "lead"
        configured = self.config(role) is not None
        name = "Administrator" if role == "admin" else "Lead"
        body = (
            '<header class="brand"><a href="/?view=hub">RONIN <span>7447</span></a></header><main class="lead-login"><h1>'
            + name
            + " access</h1>"
        )
        if message:
            body += '<p role="alert">' + escape(message) + "</p>"
        if configured:
            body += (
                "<p>"
                + (
                    "Manage scouting links and connections."
                    if role == "admin"
                    else "Unlock strategy and hardware review."
                )
                + '</p><form method="post" action="/?view=lead-login"><input type="hidden" name="action" value="lead-login"><input type="hidden" name="role" value="'
                + role
                + '"><input type="hidden" name="csrf" value="'
                + self.login_csrf
                + '"><input type="hidden" name="next" value="'
                + escape(query.get("next", ["lead"])[0], quote=True)
                + '"><label>'
                + name
                + ' password<input type="password" name="password" autocomplete="current-password" required maxlength="200"></label><button type="submit">Unlock '
                + ("administration" if role == "admin" else "lead tools")
                + "</button></form>"
            )
        else:
            body += (
                "<p>Choose a "
                + name.lower()
                + " password on this computer before using these tools.</p><pre>.venv/bin/python set_lead_password.py"
                + (" --role admin" if role == "admin" else "")
                + "</pre>"
            )
        other = "lead" if role == "admin" else "admin"
        body += (
            '<div class="login-links"><a class="history-button" href="/?view=hub">Back to Scout Hub</a><a class="history-button" href="/?view=lead-login&amp;role='
            + other
            + '">'
            + ("Lead sign-in" if role == "admin" else "Administrator sign-in")
            + "</a></div><details><summary>Local access</summary><p>Shared passwords are for this computer only. Individual team accounts and hosted access are not configured.</p></details></main>"
        )
        css = ".lead-login{max-width:680px;padding-top:36px}.lead-login form{margin:28px 0}.lead-login label{display:block;font-size:18px}.lead-login input{display:block;margin:12px 0 24px;max-width:100%;box-sizing:border-box}.lead-login pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:16px}.login-links{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px}.lead-login summary{cursor:pointer;min-height:44px}"
        return (
            '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'
            + name
            + " access · Ronin</title><style>"
            + STYLE
            + css
            + "</style></head><body>"
            + body
            + "</body></html>"
        ).encode()

    def __call__(self, env, start):
        with self.lock:
            return self.dispatch(env, start)

    def dispatch(self, env, start):
        headers = [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "strict-origin-when-cross-origin"),
            (
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; font-src data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
            ),
        ]
        if env.get("HTTP_HOST") != self.app.host or env.get("PATH_INFO") != "/":
            start("403 Forbidden", headers)
            return [b"Local access only."]
        method = env.get("REQUEST_METHOD")
        if method not in ("GET", "POST"):
            start("405 Method Not Allowed", headers + [("Allow", "GET, POST")])
            return [b"Method not allowed."]
        query = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True)
        # Routing and authorization must interpret the same single value. Duplicate
        # public/private view arguments must never fall through to private Results.
        if any(len(values) != 1 for values in query.values()):
            start("400 Bad Request", headers)
            return [b"Ambiguous request. Choose one page."]
        view = query.get("view", [""])[0]
        row = self.session(env)
        role = row["role"] if row else "scout"
        request_csrf = row["csrf"] if row else self.login_csrf
        if method == "POST":
            if env.get("HTTP_ORIGIN") not in (None, "http://" + self.app.host):
                start("403 Forbidden", headers)
                return [b"Invalid origin."]
            try:
                length = int(env.get("CONTENT_LENGTH") or 0)
                limit = 800_000 if view == "review" else 8192
                if not 0 < length < limit:
                    raise ValueError()
                body = env["wsgi.input"].read(length)
                values = parse_qs(body.decode())
                env["wsgi.input"] = io.BytesIO(body)
                if any(len(items) != 1 for items in values.values()):
                    raise ValueError()
                get = lambda key: values.get(key, [""])[0]
            except (ValueError, UnicodeError):
                start("403 Forbidden", headers)
                return [b"Invalid form."]
            is_login = get("action") == "lead-login" and view == "lead-login"
            if not compare_digest(
                get("csrf"), self.login_csrf if is_login else request_csrf
            ):
                start("403 Forbidden", headers)
                return [b"Invalid form."]
            if is_login:
                now = self.clock()
                while self.failures and self.failures[0] < now - 300:
                    self.failures.popleft()
                if len(self.failures) >= 5:
                    start("429 Too Many Requests", headers + [("Retry-After", "300")])
                    return [
                        self.login_page(
                            query,
                            "Too many attempts. Wait five minutes before trying again.",
                        )
                    ]
                requested = get("role") or "lead"
                config = (
                    self.config(requested) if requested in ("lead", "admin") else None
                )
                password = get("password")
                valid = False
                if config and 0 < len(password) <= 200:
                    hashed = scrypt(
                        password.encode(),
                        salt=bytes.fromhex(config["salt"]),
                        n=16384,
                        r=8,
                        p=1,
                    ).hex()
                    valid = compare_digest(hashed, config["hash"])
                login_query = {**query, "role": [requested], "next": [get("next")]}
                if not valid:
                    self.failures.append(now)
                    start("401 Unauthorized", headers)
                    return [self.login_page(login_query, "Password not accepted.")]
                self.sessions.pop(sha256(self.token(env).encode()).hexdigest(), None)
                token = secrets.token_urlsafe(32)
                self.sessions[sha256(token.encode()).hexdigest()] = {
                    "expires": now + TTL,
                    "fingerprint": self.fingerprint(requested),
                    "role": requested,
                    "csrf": secrets.token_urlsafe(32),
                }
                cookie = f"{self.cookie}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={TTL}"
                if env.get("wsgi.url_scheme") == "https":
                    cookie += "; Secure"
                start(
                    "303 See Other",
                    headers
                    + [
                        ("Set-Cookie", cookie),
                        ("Location", self.next_url({"next": [get("next")]})),
                    ],
                )
                return [b""]
            if get("action") == "lead-logout":
                self.sessions.pop(sha256(self.token(env).encode()).hexdigest(), None)
                start(
                    "303 See Other",
                    headers
                    + [
                        ("Location", "/?view=hub"),
                        (
                            "Set-Cookie",
                            self.cookie
                            + "=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0",
                        ),
                    ],
                )
                return [b""]
            if (
                view in ADMIN_VIEWS or get("action") in ADMIN_ACTIONS
            ) and role != "admin":
                start("403 Forbidden", headers)
                return [b"Administrator access required."]
            if role == "scout" and get("action") != "hardware-media-load":
                start("403 Forbidden", headers)
                return [b"Lead sign-in required."]
        elif view == "lead-login":
            start("200 OK", headers)
            return [self.login_page(query)]
        elif view in ADMIN_VIEWS and role != "admin":
            if row:
                start("403 Forbidden", headers)
                return [
                    self.login_page(
                        {"role": ["admin"], "next": [view]},
                        "Administrator access is required for this page.",
                    )
                ]
            start(
                "303 See Other",
                headers
                + [
                    (
                        "Location",
                        "/?"
                        + urlencode(
                            {"view": "lead-login", "role": "admin", "next": view}
                        ),
                    )
                ],
            )
            return [b""]
        elif (
            view not in PUBLIC_VIEWS
            or "run" in query
            or getattr(self.app, "preview_only", False)
        ) and role == "scout":
            start(
                "303 See Other",
                headers
                + [
                    (
                        "Location",
                        "/?"
                        + urlencode(
                            {
                                "view": "lead-login",
                                "next": view if view in LEAD_VIEWS else "lead",
                            }
                        ),
                    )
                ],
            )
            return [b""]
        self.app.lead_access = role in ("lead", "admin")
        self.app.access_role = role
        old_csrf = self.app.csrf
        self.app.csrf = request_csrf
        try:
            captured = []
            body = b"".join(
                self.app(
                    env,
                    lambda status, response_headers: captured.append(
                        (status, response_headers)
                    ),
                )
            )
            status, response_headers = captured[0]
            if row and status.startswith("200"):
                lock = (
                    '<form class="lead-session-lock" method="post" action="/?view=lead-login"><input type="hidden" name="action" value="lead-logout"><input type="hidden" name="csrf" value="'
                    + request_csrf
                    + '"><button type="submit" class="secondary">Lock lead tools</button></form>'
                ).encode()
                body = re.sub(
                    rb"(<main[^>]*>)", lambda match: match[1] + lock, body, count=1
                )
            response_headers += [
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "strict-origin-when-cross-origin"),
            ]
            start(status, response_headers)
            return [body]
        finally:
            self.app.lead_access = False
            self.app.access_role = "scout"
            self.app.csrf = old_csrf
