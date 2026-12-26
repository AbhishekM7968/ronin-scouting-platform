"""Small installable shell; private pages and responses are always network-only.

Wrap outside the access gate: ``PWA(LeadGate(app, path), host=app.host)``.
Only the explicit public assets below bypass authorization. This does not turn
loopback development into a multi-user deployment or enable offline submissions.
"""

import json
from pathlib import Path

ASSET_DIR = Path(__file__).resolve().parent / "web_assets" / "pwa"
ASSETS = {
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/service-worker.js": ("service-worker.js", "text/javascript; charset=utf-8"),
    "/pwa/client.js": ("client.js", "text/javascript; charset=utf-8"),
    "/pwa/shell.css": ("shell.css", "text/css; charset=utf-8"),
    "/pwa/offline.html": ("offline.html", "text/html; charset=utf-8"),
    "/pwa/icon-192.png": ("icon-192.png", "image/png"),
    "/pwa/icon-512.png": ("icon-512.png", "image/png"),
    "/pwa/icon-maskable-512.png": ("icon-maskable-512.png", "image/png"),
    "/pwa/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
}
HEAD = (
    b'<link rel="manifest" href="/manifest.webmanifest">'
    b'<meta name="theme-color" content="#10161e">'
    b'<meta name="apple-mobile-web-app-capable" content="yes">'
    b'<meta name="apple-mobile-web-app-title" content="Ronin Scout">'
    b'<link rel="apple-touch-icon" href="/pwa/apple-touch-icon.png">'
    b'<link rel="stylesheet" href="/pwa/shell.css">'
    b'<script src="/pwa/client.js" defer></script>'
)


def pwa_csp(policy):
    """Extend only the directives required by our known same-origin shell."""
    directives = {}
    for part in policy.split(";"):
        words = part.strip().split()
        if words:
            directives[words[0]] = words[1:]
    for name in (
        "script-src",
        "style-src",
        "manifest-src",
        "worker-src",
        "connect-src",
        "img-src",
    ):
        values = directives.get(name, directives.get("default-src", ["'none'"])).copy()
        values = [value for value in values if value != "'none'"]
        if "'self'" not in values:
            values.append("'self'")
        directives[name] = values
    return "; ".join(" ".join([name] + values) for name, values in directives.items())


class PWA:
    def __init__(self, app, *, host):
        self.app, self.host = app, host

    def __call__(self, environ, start_response):
        if environ.get("HTTP_HOST") != self.host:
            start_response(
                "403 Forbidden",
                [("Content-Type", "text/plain"), ("Cache-Control", "no-store")],
            )
            return [b"Local access only."]
        path = environ.get("PATH_INFO", "/")
        if path in ASSETS:
            if environ.get("REQUEST_METHOD") not in ("GET", "HEAD"):
                start_response(
                    "405 Method Not Allowed",
                    [("Allow", "GET, HEAD"), ("Cache-Control", "no-store")],
                )
                return [b""]
            filename, content_type = ASSETS[path]
            body = (ASSET_DIR / filename).read_bytes()
            headers = [
                ("Content-Type", content_type),
                ("Content-Length", str(len(body))),
                ("X-Content-Type-Options", "nosniff"),
                (
                    "Cache-Control",
                    "no-cache"
                    if path == "/service-worker.js"
                    else "public, max-age=3600",
                ),
            ]
            if path == "/service-worker.js":
                headers.append(("Service-Worker-Allowed", "/"))
            if path == "/pwa/offline.html":
                headers.append(
                    (
                        "Content-Security-Policy",
                        "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'",
                    )
                )
            start_response("200 OK", headers)
            return [b"" if environ.get("REQUEST_METHOD") == "HEAD" else body]
        captured = []
        iterable = self.app(
            environ,
            lambda status, headers, exc_info=None: captured.append((status, headers)),
        )
        try:
            body = b"".join(iterable)
        finally:
            if hasattr(iterable, "close"):
                iterable.close()
        status, headers = captured[0]
        is_html = any(
            k.lower() == "content-type" and "text/html" in v for k, v in headers
        )
        if is_html and b"</head>" in body:
            body = body.replace(b"</head>", HEAD + b"</head>", 1)
            headers = [
                (
                    key,
                    pwa_csp(value)
                    if key.lower() == "content-security-policy"
                    else value,
                )
                for key, value in headers
                if key.lower() not in ("content-length", "cache-control")
            ]
            headers += [
                ("Cache-Control", "no-store"),
                ("Content-Length", str(len(body))),
            ]
        start_response(status, headers)
        return [b"" if environ.get("REQUEST_METHOD") == "HEAD" else body]
