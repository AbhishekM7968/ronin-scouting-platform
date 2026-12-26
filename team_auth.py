"""Configured OpenID Connect sign-in; no account creation or role claims from tokens.

Authlib handles the authorization-code/PKCE exchange and OIDC claim validation;
joserfc verifies a narrowly allowed RS256 signature. Hosting/provider configuration
is deliberately required. This middleware only authenticates: the inner router
must still enforce every route/action permission and user-owned workspace.
"""

from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from http.cookies import SimpleCookie
import json
import os
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import requests


class SignInError(ValueError):
    """Intentional generic sign-in error; never contains provider bodies/tokens."""


class LoginLimited(SignInError):
    """Durable sign-in initiation rate limit reached."""


def origin_of(url):
    parsed = urlsplit(url)
    if parsed.username or parsed.password or parsed.fragment or not parsed.hostname:
        raise SignInError("Invalid authentication URL.")
    if parsed.scheme != "https":
        raise SignInError("Authentication requires HTTPS.")
    return parsed.scheme + "://" + parsed.netloc


@dataclass(frozen=True)
class OIDCConfig:
    public_origin: str
    issuer: str
    client_id: str
    client_secret: str
    trusted_origins: tuple = ()

    def __post_init__(self):
        origin = origin_of(self.public_origin)
        if self.public_origin != origin:
            raise SignInError("Use the exact public HTTPS origin.")
        origin_of(self.issuer)
        parts = urlsplit(self.issuer)
        if parts.query:
            raise SignInError("Invalid issuer URL.")
        if not self.client_id or not self.client_secret:
            raise SignInError("Sign-in is not configured.")
        for url in self.trusted_origins:
            if origin_of(url) != url:
                raise SignInError("Trusted origins must be exact HTTPS origins.")

    @property
    def callback(self):
        return self.public_origin + "/auth/callback"

    @property
    def host(self):
        return urlsplit(self.public_origin).netloc

    @property
    def allowed_origins(self):
        return {origin_of(self.issuer), *self.trusted_origins}

    @classmethod
    def from_env(cls):
        names = (
            "RONIN_PUBLIC_ORIGIN",
            "RONIN_OIDC_ISSUER",
            "RONIN_OIDC_CLIENT_ID",
            "RONIN_OIDC_CLIENT_SECRET",
        )
        values = [os.getenv(name, "").strip() for name in names]
        if not all(values):
            return None
        extra = tuple(
            v.strip()
            for v in os.getenv("RONIN_OIDC_TRUSTED_ORIGINS", "").split(",")
            if v.strip()
        )
        return cls(*values, trusted_origins=extra)


def public_json(url):
    """Bounded metadata/JWKS GET; redirects cannot move trust to another server."""
    with requests.get(
        url, timeout=(5, 10), allow_redirects=False, stream=True
    ) as response:
        if response.status_code != 200:
            raise SignInError("Identity provider unavailable.")
        content = bytearray()
        for chunk in response.iter_content(8192):
            content.extend(chunk)
            if len(content) > 256_000:
                raise SignInError("Identity provider response is too large.")
        value = json.loads(content)
        if not isinstance(value, dict):
            raise SignInError("Identity provider response is invalid.")
        return value


def verify_id_token(encoded, keys, config, nonce, access_token=None, now=None):
    """Verify the signature before essential OIDC issuer/audience/time/nonce checks."""
    from authlib.oidc.core import CodeIDToken
    from joserfc import jwt
    from joserfc.jwk import KeySet

    if not isinstance(encoded, str) or not encoded or len(encoded) > 32_000:
        raise SignInError("Identity token is missing or invalid.")
    token = jwt.decode(encoded, KeySet.import_key_set(keys), algorithms=["RS256"])
    options = {
        "iss": {"essential": True, "value": config.issuer},
        "aud": {"essential": True, "value": config.client_id},
        "sub": {"essential": True},
        "exp": {"essential": True},
        "iat": {"essential": True},
    }
    claims = CodeIDToken(
        token.claims,
        token.header,
        options=options,
        params={
            "nonce": nonce,
            "client_id": config.client_id,
            "access_token": access_token,
        },
    )
    claims.validate(now=now, leeway=30)
    if (
        not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or len(claims["sub"]) > 1000
    ):
        raise SignInError("Identity subject is invalid.")
    return {"issuer": claims["iss"], "subject": claims["sub"]}


class TeamAuth:
    """Auth-only WSGI wrapper. Exact callback paths never reach strategy routing.

    Inner app receives ``ronin.user`` and ``ronin.session`` from the current server
    membership record. It must fail closed for absent/insufficient permissions.
    No unconfigured provider is represented as a successful production login.
    """

    cookie = "__Host-ronin_team"
    flow_cookie = "__Host-ronin_flow"

    def __init__(
        self, app, store, config=None, *, http_get=None, oauth_factory=None, clock=None
    ):
        self.app = app
        self.store = store
        self.config = config
        self.http_get = http_get or public_json
        self.oauth_factory = oauth_factory
        self.clock = clock or time.time

    def cookie_value(self, env, name):
        try:
            parsed = SimpleCookie()
            parsed.load(env.get("HTTP_COOKIE", ""))
            return parsed[name].value if name in parsed else ""
        except Exception:
            return ""

    def endpoint(self, url):
        if origin_of(url) not in self.config.allowed_origins:
            raise SignInError("Identity provider endpoint is not trusted.")
        return url

    def metadata(self):
        value = self.http_get(
            self.config.issuer.rstrip("/") + "/.well-known/openid-configuration"
        )
        if value.get("issuer") != self.config.issuer:
            raise SignInError("Identity provider issuer mismatch.")
        for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            self.endpoint(value.get(name, ""))
        if "S256" not in value.get("code_challenge_methods_supported", []):
            raise SignInError("Identity provider must support S256 PKCE.")
        if "RS256" not in value.get("id_token_signing_alg_values_supported", []):
            raise SignInError("Identity provider must support RS256 ID tokens.")
        return value

    def oauth(self):
        factory = self.oauth_factory
        if factory is None:
            from authlib.integrations.requests_client import OAuth2Session

            factory = OAuth2Session
        return factory(
            self.config.client_id,
            self.config.client_secret,
            scope="openid",
            redirect_uri=self.config.callback,
            code_challenge_method="S256",
        )

    def begin(self, env, query):
        # State/nonce/verifier stay in the private durable store; browser gets only
        # an opaque HttpOnly correlation cookie. No provider credential is logged.
        if not self.store.allow_login("oidc-global", limit=20, window=300):
            raise LoginLimited("Too many sign-in attempts. Wait five minutes.")
        metadata = self.metadata()
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        browser = secrets.token_urlsafe(32)
        next_view = query.get("next", ["lead"])[0]
        if next_view not in (
            "hub",
            "hardware",
            "lead",
            "strategy",
            "runs",
            "review",
            "coverage",
            "admin",
            "connections",
            "scout-settings",
        ):
            next_view = "lead"
        self.store.create_auth_flow(
            state,
            sha256(browser.encode()).hexdigest(),
            nonce,
            verifier,
            self.clock() + 600,
            next_view,
        )
        with self.oauth() as client:
            url, _ = client.create_authorization_url(
                metadata["authorization_endpoint"],
                state=state,
                nonce=nonce,
                code_verifier=verifier,
            )
        return url, browser

    def finish(self, env, query):
        state = query.get("state", [""])[0]
        code = query.get("code", [""])[0]
        browser = self.cookie_value(env, self.flow_cookie)
        if not state or not browser or len(state) > 200 or len(code) > 4000:
            raise SignInError("Sign-in expired or was not accepted.")
        flow = self.store.consume_auth_flow(
            state, sha256(browser.encode()).hexdigest(), now=self.clock()
        )
        if not flow or not code or "error" in query:
            raise SignInError("Sign-in expired or was not accepted.")
        metadata = self.metadata()
        with self.oauth() as client:
            token = client.fetch_token(
                metadata["token_endpoint"],
                code=code,
                code_verifier=flow["verifier"],
                redirect_uri=self.config.callback,
                timeout=(5, 10),
                allow_redirects=False,
            )
        identity = verify_id_token(
            token.get("id_token"),
            self.http_get(metadata["jwks_uri"]),
            self.config,
            flow["nonce"],
            token.get("access_token"),
            now=self.clock(),
        )
        user = self.store.find_user(identity["issuer"], identity["subject"])
        if (
            not user
            or not user.get("active")
            or user.get("role") not in ("scout", "lead", "admin")
        ):
            raise SignInError(
                "This identity has not been authorized by the team administrator."
            )
        # No provider claim/email/group can assign a local role or paid permission.
        old = self.cookie_value(env, self.cookie)
        if old:
            self.store.revoke_session(old)
        session = self.store.create_session(user["id"], ttl=14400)
        return session, "/?" + urlencode({"view": flow.get("return_view", "lead")})

    def response(self, start, status, text, extra=()):
        headers = [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            (
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
            ),
        ]
        start(status, headers + list(extra))
        from html import escape

        return [
            (
                '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Ronin sign-in</title></head><body><main><h1>Ronin sign-in</h1><p>'
                + escape(text)
                + '</p><a href="/?view=hub">Back to Scout Hub</a></main></body></html>'
            ).encode()
        ]

    def __call__(self, env, start):
        # Never accept identity/roles asserted by query strings or proxy headers.
        for key in ("ronin.user", "ronin.session", "ronin.identity", "ronin.csrf"):
            env.pop(key, None)
        path = env.get("PATH_INFO", "/")
        method = env.get("REQUEST_METHOD", "GET")
        auth_route = path in ("/auth/login", "/auth/callback", "/auth/logout")
        if self.config and (
            env.get("HTTP_HOST") != self.config.host
            or env.get("wsgi.url_scheme") != "https"
        ):
            return self.response(
                start, "403 Forbidden", "Use the configured HTTPS website."
            )
        if auth_route and not self.config:
            return self.response(
                start,
                "503 Service Unavailable",
                "Team sign-in is not configured. Ask the administrator; no account was created.",
            )
        if auth_route:
            query = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True)
            if any(len(values) != 1 for values in query.values()):
                return self.response(
                    start, "400 Bad Request", "Ambiguous sign-in request."
                )
            try:
                if path == "/auth/login" and method == "GET":
                    url, browser = self.begin(env, query)
                    cookie = f"{self.flow_cookie}={browser}; Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=600"
                    return self.response(
                        start,
                        "303 See Other",
                        "Continue with the configured identity provider.",
                        [("Location", url), ("Set-Cookie", cookie)],
                    )
                if path == "/auth/callback" and method == "GET":
                    session, target = self.finish(env, query)
                    cookie = f"{self.cookie}={session['token']}; Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=14400"
                    expired = f"{self.flow_cookie}=; Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                    return self.response(
                        start,
                        "303 See Other",
                        "Signed in.",
                        [
                            ("Location", target),
                            ("Set-Cookie", cookie),
                            ("Set-Cookie", expired),
                        ],
                    )
                if path == "/auth/logout" and method == "POST":
                    token = self.cookie_value(env, self.cookie)
                    session = self.store.resolve_session(token)
                    length = int(env.get("CONTENT_LENGTH") or 0)
                    if (
                        not session
                        or env.get("HTTP_ORIGIN") != self.config.public_origin
                        or not 0 < length <= 4096
                    ):
                        return self.response(
                            start,
                            "403 Forbidden",
                            "Sign in again before changing this session.",
                        )
                    values = parse_qs(env["wsgi.input"].read(length).decode())
                    csrf = values.get("csrf", [])
                    if len(csrf) != 1 or not compare_digest(csrf[0], session["csrf"]):
                        return self.response(start, "403 Forbidden", "Invalid form.")
                    self.store.revoke_session(token)
                    return self.response(
                        start,
                        "303 See Other",
                        "Signed out.",
                        [
                            ("Location", "/?view=hub"),
                            (
                                "Set-Cookie",
                                f"{self.cookie}=; Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
                            ),
                        ],
                    )
                return self.response(
                    start,
                    "405 Method Not Allowed",
                    "Use the sign-in controls.",
                    [("Allow", "POST" if path == "/auth/logout" else "GET")],
                )
            except LoginLimited:
                return self.response(
                    start,
                    "429 Too Many Requests",
                    "Too many sign-in attempts. Wait five minutes.",
                    [("Retry-After", "300")],
                )
            except Exception:
                # OAuth/JWT/transport/SQLite errors may contain tokens or provider
                # response bodies. Never interpolate their text into output/logs.
                return self.response(
                    start,
                    "401 Unauthorized",
                    "Sign-in was not completed. Check access with the administrator and try again.",
                )
        token = self.cookie_value(env, self.cookie)
        session = self.store.resolve_session(token) if token else None
        if session:
            env["ronin.user"] = session["user"]
            env["ronin.session"] = session
            # Compatibility aliases for a dispatcher using the earlier contract.
            env["ronin.identity"] = {
                "user_id": session["user"]["id"],
                "role": session["user"]["role"],
                "can_generate": session["user"]["can_generate"],
            }
            env["ronin.csrf"] = session["csrf"]
        return self.app(env, start)
