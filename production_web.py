"""Production composition with a fixed-origin Render mode.

No deployment, provider request, scouting refresh or Sheet polling happens here.
Render mode requires Render's HTTPS edge and a controlled private network.
"""

import argparse
import ipaddress
import json
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import time
from urllib.parse import urlsplit

from team_auth import OIDCConfig, SignInError, TeamAuth


class StartupError(ValueError):
    """Generic local startup failure; never embeds a secret/configuration value."""


def proxy_addresses(value):
    if not isinstance(value, str):
        raise StartupError("Configure trusted proxy IP addresses explicitly.")
    values = tuple(part.strip() for part in value.split(",") if part.strip())
    if not values:
        raise StartupError("Configure trusted proxy IP addresses explicitly.")
    try:
        return tuple(str(ipaddress.ip_address(part)) for part in values)
    except ValueError:
        raise StartupError(
            "Trusted proxies must be exact IP addresses, never wildcards or networks."
        ) from None


def configured_secret(name):
    value = os.getenv(name, "").strip()
    return bool(
        value
        and not value.lower().startswith(
            ("your_", "replace_", "example", "placeholder")
        )
    )


def storage_ready(store, hardware_path=None):
    """Local metadata/integrity probe only; never checks external account access."""
    try:
        paths = [store.path] + (
            [Path(hardware_path)]
            if hardware_path and Path(hardware_path).exists()
            else []
        )
        for path in paths:
            if path.is_symlink() or not path.is_file():
                return False
            with sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1
            ) as db:
                if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    return False
        return os.access(store.path.parent, os.W_OK)
    except (ValueError, OSError, sqlite3.Error):
        return False


class OperationalBoundary:
    """Exact origin/proxy trust, non-sensitive health and redacted request records."""

    def __init__(
        self, app, origin, trusted_proxies, ready, logger=None, render_mode=False
    ):
        self.app, self.origin, self.ready = app, origin, ready
        self.render_mode = render_mode
        self.host = urlsplit(origin).netloc
        self.proxies = frozenset(trusted_proxies)
        self.logger = logger or logging.getLogger("ronin.requests")

    def __call__(self, env, start):
        request_id = secrets.token_hex(12)
        began = time.monotonic()
        path = env.get("PATH_INFO", "/")
        method = env.get("REQUEST_METHOD", "GET")
        route = (
            "auth"
            if path.startswith("/auth/")
            else "health"
            if path in ("/healthz", "/readyz")
            else "asset"
            if path.startswith("/pwa/")
            or path in ("/manifest.webmanifest", "/service-worker.js")
            else "application"
        )
        captured = []
        body = []
        try:
            if env.get("HTTP_HOST") != self.host:
                status = "403 Forbidden"
                headers = []
                body = [b"Use the configured website."]
            elif path in ("/healthz", "/readyz"):
                # Render can probe over HTTP. These exact paths disclose only a
                # generic status and never enter the authentication or app router.
                if method not in ("GET", "HEAD"):
                    status = "405 Method Not Allowed"
                    headers = [("Allow", "GET, HEAD")]
                    body = [b"Method not allowed."]
                else:
                    ready = path == "/healthz" or self.ready()
                    status = "200 OK" if ready else "503 Service Unavailable"
                    headers = [("Content-Type", "application/json")]
                    body = [
                        json.dumps(
                            {
                                "status": "ok"
                                if path == "/healthz"
                                else "ready"
                                if ready
                                else "not_ready"
                            }
                        ).encode()
                    ]
            else:
                local = dict(env)
                if self.render_mode:
                    # Render terminates public TLS. This controls URL generation,
                    # not identity: private-network callers remain unauthenticated.
                    local["wsgi.url_scheme"] = "https"
                elif local.get("wsgi.url_scheme") != "https":
                    if (
                        local.get("REMOTE_ADDR") in self.proxies
                        and local.get("HTTP_X_FORWARDED_PROTO") == "https"
                    ):
                        local["wsgi.url_scheme"] = "https"
                    else:
                        raise SignInError("HTTPS is required.")
                # No other forwarded header can assert identity, origin or role.
                for key in tuple(local):
                    if key.startswith("HTTP_X_FORWARDED_") or key == "HTTP_FORWARDED":
                        local.pop(key, None)
                iterable = self.app(
                    local,
                    lambda status, headers, exc_info=None: captured.append(
                        (status, list(headers))
                    ),
                )
                try:
                    body = list(iterable)
                finally:
                    if hasattr(iterable, "close"):
                        iterable.close()
                status, headers = captured[0]
        except SignInError:
            status = "403 Forbidden"
            headers = []
            body = [b"Use the configured HTTPS website."]
        except Exception:
            # Provider/app/SQLite exception bodies can contain private records.
            # Do not print exception text, traceback, query strings or form data.
            status = "500 Internal Server Error"
            headers = []
            body = [b"The request could not be completed. No automatic retry."]
        headers = [
            (k, v)
            for k, v in headers
            if k.lower() not in ("x-request-id", "content-length")
        ]
        if not any(k.lower() == "content-type" for k, v in headers):
            headers.append(("Content-Type", "text/plain; charset=utf-8"))
        if not any(k.lower() == "cache-control" for k, v in headers):
            headers.append(("Cache-Control", "no-store"))
        headers.extend(
            [("X-Request-ID", request_id), ("X-Content-Type-Options", "nosniff")]
        )
        self.logger.info(
            json.dumps(
                {
                    "event": "http.request",
                    "request_id": request_id,
                    "route": route,
                    "method": method
                    if method
                    in ("GET", "POST", "HEAD", "PUT", "DELETE", "PATCH", "OPTIONS")
                    else "OTHER",
                    "status": int(status[:3]),
                    "duration_ms": round((time.monotonic() - began) * 1000),
                },
                separators=(",", ":"),
            )
        )
        start(status, headers)
        return [] if method == "HEAD" else body


def create_app(
    *,
    root=None,
    data_root=None,
    config=None,
    trusted_proxies=None,
    logger=None,
    render_mode=False,
):
    """Construct the app without remote I/O or automatically provisioning members."""
    # The build step caches the tokenizer; request handling never downloads it.
    os.environ.setdefault(
        "TIKTOKEN_CACHE_DIR",
        str(Path(__file__).resolve().parent / ".venv/tokenizer-cache"),
    )
    try:
        config = config or OIDCConfig.from_env()
    except (ValueError, TypeError):
        raise StartupError("Production identity configuration is invalid.") from None
    if config is None:
        raise StartupError("Production identity is not configured.")
    paid_disabled = os.getenv("RONIN_DISABLE_PAID_AI", "").strip().lower() == "true"
    if not configured_secret("LOVAT_TOKEN") or (
        not paid_disabled and not configured_secret("OPENAI_API_KEY")
    ):
        raise StartupError("Required server API credentials are not configured.")
    data_root = Path(data_root or os.getenv("RONIN_DATA_DIR", ""))
    if not data_root.is_absolute() or data_root.is_symlink():
        raise StartupError("Use a dedicated absolute persistent data directory.")
    if render_mode:
        proxies = ()
    else:
        proxies = (
            tuple(trusted_proxies)
            if trusted_proxies is not None
            else proxy_addresses(os.getenv("RONIN_TRUSTED_PROXY_IPS", ""))
        )
        proxies = proxy_addresses(",".join(proxies))
    data_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    from competition_web import CompetitionApp
    from competition_web_backend import CompetitionBackend
    from platform_store import PlatformStore
    from workspace_web import WorkspaceRouter
    from pwa import PWA

    store = PlatformStore(data_root / "platform.sqlite3")
    app = CompetitionApp(
        CompetitionBackend(
            data_root / "output", os.getenv("RONIN_ENCODING", "o200k_base")
        ),
        recent_path=data_root / "recent_events.json",
        hardware_path=data_root / "hardware/profiles.sqlite3",
        scout_links_path=data_root / "scout_links.json",
    )
    app.host = config.host
    app.origin = config.public_origin
    router = WorkspaceRouter(app, store, mode="production", origin=config.public_origin)
    router.paid_disabled = paid_disabled
    authenticated = TeamAuth(router, store, config)
    web = PWA(authenticated, host=config.host)
    boundary = OperationalBoundary(
        web,
        config.public_origin,
        proxies,
        lambda: storage_ready(store, app.hardware.path),
        logger=logger,
        render_mode=render_mode,
    )
    boundary.store = store
    boundary.router = router
    boundary.public_app = app
    return boundary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument(
        "--render",
        action="store_true",
        help="Use Render TLS termination and bind its assigned port",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate local configuration/storage without starting a server or calling providers",
    )
    args = parser.parse_args(argv)
    try:
        port = (
            args.port
            if args.port is not None
            else int(os.getenv("PORT", "10000") if args.render else "8080")
        )
        if not 1024 <= port <= 65535:
            raise StartupError("Choose a valid unprivileged local port.")
        app = create_app(render_mode=True) if args.render else create_app()
        if not app.ready():
            raise StartupError("Persistent storage is not ready.")
    except (ValueError, OSError, sqlite3.Error):
        print(
            "Production startup blocked. Check identity settings, server API credentials, trusted proxy IPs and persistent storage. No external request or server start was made."
        )
        return 1
    if args.check:
        print(
            "Local configuration/storage checks passed. Provider and API account access remain untested. No server started."
        )
        return 0
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    from waitress import serve

    print("Starting the configured application.")
    app.public_app.pit_sync.start()
    # Waitress must not rewrite identity, host or IP from forwarding headers.
    try:
        serve(
            app,
            host="0.0.0.0" if args.render else "127.0.0.1",
            port=port,
            threads=4,
            clear_untrusted_proxy_headers=False,
            expose_tracebacks=False,
            log_socket_errors=False,
        )
    finally:
        app.public_app.pit_sync.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
