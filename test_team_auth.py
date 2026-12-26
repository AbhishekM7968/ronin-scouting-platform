"""OIDC cryptographic and WSGI tests; no real identities or provider requests."""

import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from authlib.integrations.requests_client import OAuth2Session
from joserfc import jwt
from joserfc.jwk import RSAKey
from platform_store import PlatformStore
from team_auth import OIDCConfig, TeamAuth, SignInError, verify_id_token


class TeamAuthTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = RSAKey.generate_key(2048, parameters={"kid": "offline-test-key"})
        cls.jwks = {"keys": [cls.key.as_dict()]}

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 1_800_000_000
        self.store = PlatformStore(
            Path(self.tmp.name) / "platform.sqlite3", clock=lambda: self.now
        )
        self.config = OIDCConfig(
            "https://ronin.example",
            "https://identity.example",
            "offline-client",
            "offline-client-secret",
        )
        self.metadata = {
            "issuer": self.config.issuer,
            "authorization_endpoint": self.config.issuer + "/authorize",
            "token_endpoint": self.config.issuer + "/token",
            "jwks_uri": self.config.issuer + "/keys",
            "code_challenge_methods_supported": ["S256"],
            "id_token_signing_alg_values_supported": ["RS256"],
        }
        self.calls = []
        self.user = None
        self.inner = []
        self.cookie = ""
        self.auth_url = ""

        def inner(env, start):
            self.inner.append(dict(env))
            start("200 OK", [("Content-Type", "text/plain")])
            return [b"Inner router"]

        self.app = TeamAuth(
            inner,
            self.store,
            self.config,
            http_get=self.fetch,
            oauth_factory=self.oauth,
            clock=lambda: self.now,
        )

    def fetch(self, url):
        self.calls.append(url)
        return (
            dict(self.metadata) if url.endswith("openid-configuration") else self.jwks
        )

    def oauth(self, *args, **kwargs):
        outer = self

        class OfflineOAuth(OAuth2Session):
            def create_authorization_url(self, *args, **kwargs):
                value = super().create_authorization_url(*args, **kwargs)
                outer.auth_url = value[0]
                return value

            def fetch_token(self, url, **kwargs):
                outer.token_request = (url, kwargs)
                nonce = parse_qs(urlsplit(outer.auth_url).query)["nonce"][0]
                return {"id_token": outer.encoded(nonce)}

        return OfflineOAuth(*args, **kwargs)

    def encoded(self, nonce, **change):
        claims = {
            "iss": self.config.issuer,
            "sub": "offline-subject",
            "aud": self.config.client_id,
            "iat": self.now - 1,
            "exp": self.now + 300,
            "nonce": nonce,
        }
        claims.update(change)
        return jwt.encode({"alg": "RS256", "kid": "offline-test-key"}, claims, self.key)

    def request(self, path="/", query="", values=None, **overrides):
        captured = []
        body = urlencode(values or {}).encode()
        env = {
            "HTTP_HOST": "ronin.example",
            "wsgi.url_scheme": "https",
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "REQUEST_METHOD": "POST" if values is not None else "GET",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
            "HTTP_COOKIE": self.cookie,
            "HTTP_ORIGIN": self.config.public_origin,
        }
        env.update(overrides)
        with patch(
            "socket.socket.connect",
            side_effect=AssertionError("Provider network forbidden"),
        ):
            data = b"".join(
                self.app(
                    env, lambda status, headers: captured.append((status, headers))
                )
            ).decode()
        return captured[0], data

    def start(self, next="strategy"):
        result, _ = self.request("/auth/login", urlencode({"next": next}))
        self.assertEqual(result[0], "303 See Other")
        self.cookie = next_value(result[1], "Set-Cookie").split(";")[0]
        return parse_qs(urlsplit(next_value(result[1], "Location")).query)["state"][0]

    def authorize(self, role="lead", can_generate=False):
        self.user = self.store.put_user(
            self.config.issuer, "offline-subject", role=role, can_generate=can_generate
        )

    def finish(self, state):
        return self.request(
            "/auth/callback", urlencode({"state": state, "code": "offline-code"})
        )

    def test_unconfigured_login_is_explicit_and_never_calls_provider(self):
        self.app.config = None
        result, page = self.request("/auth/login")
        self.assertEqual(result[0], "503 Service Unavailable")
        self.assertIn("not configured", page)
        self.assertEqual(self.calls, [])

    def test_config_requires_exact_https_origin_and_credentials(self):
        for values in [
            ("http://ronin.example", self.config.issuer, "a", "b"),
            ("https://ronin.example/path", self.config.issuer, "a", "b"),
            ("https://ronin.example", "https://u:p@identity.example", "a", "b"),
            ("https://ronin.example", self.config.issuer, "", "b"),
        ]:
            with self.assertRaises(SignInError):
                OIDCConfig(*values)
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(OIDCConfig.from_env())

    def test_auth_url_has_state_nonce_and_s256_but_no_verifier_or_secret(self):
        self.start()
        query = parse_qs(urlsplit(self.auth_url).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertIn("nonce", query)
        self.assertIn("state", query)
        self.assertNotIn("code_verifier", query)
        self.assertNotIn(self.config.client_secret, self.auth_url)

    def test_unapproved_identity_does_not_create_user_or_session(self):
        result, page = self.finish(self.start())
        self.assertEqual(result[0], "401 Unauthorized")
        self.assertNotIn("offline-code", page)
        self.assertIsNone(self.store.find_user(self.config.issuer, "offline-subject"))

    def test_verified_google_subject_bootstrap_and_full_signin(self):
        self.config = OIDCConfig(
            "https://ronin.example",
            "https://accounts.google.com",
            "offline-client",
            "offline-client-secret",
        )
        self.app.config = self.config
        self.metadata.update(
            issuer=self.config.issuer,
            authorization_endpoint=self.config.issuer + "/authorize",
            token_endpoint=self.config.issuer + "/token",
            jwks_uri=self.config.issuer + "/keys",
        )
        subject = "123456789012345678901"
        token = self.encoded("offline-discovery-nonce", sub=subject)
        identity = verify_id_token(
            token, self.jwks, self.config, "offline-discovery-nonce", now=self.now
        )
        with patch.dict(
            "os.environ",
            {
                "RONIN_DATA_DIR": self.tmp.name,
                "RONIN_BOOTSTRAP_GOOGLE_SUB": identity["subject"],
            },
            clear=True,
        ):
            from bootstrap_google_admin import main

            self.assertEqual(main(), 0)
            self.assertEqual(main(), 1)
        original = self.encoded
        with patch.object(
            self, "encoded", side_effect=lambda nonce: original(nonce, sub=subject)
        ):
            result, _ = self.finish(self.start())
        self.assertEqual(result[0], "303 See Other")
        self.cookie = next_value(result[1], "Set-Cookie").split(";")[0]
        self.request()
        self.assertEqual(self.inner[-1]["ronin.user"]["role"], "admin")
        self.assertTrue(self.inner[-1]["ronin.user"]["can_generate"])
        self.cookie = ""
        with patch.object(
            self,
            "encoded",
            side_effect=lambda nonce: original(nonce, sub="999999999999999999999"),
        ):
            self.assertEqual(self.finish(self.start())[0][0], "401 Unauthorized")

    def test_success_provides_current_server_role_and_private_cookie(self):
        self.authorize()
        result, page = self.finish(self.start())
        self.assertEqual(result[0], "303 See Other")
        self.assertNotIn("offline-code", page)
        cookies = [value for key, value in result[1] if key == "Set-Cookie"]
        self.assertTrue(
            all(
                "Secure" in c and "HttpOnly" in c and "SameSite=Lax" in c
                for c in cookies
            )
        )
        self.cookie = cookies[0].split(";")[0]
        self.request(query="role=admin&can_generate=yes")
        self.assertEqual(self.inner[-1]["ronin.user"]["role"], "lead")
        self.assertFalse(self.inner[-1]["ronin.user"]["can_generate"])
        self.assertIn("csrf", self.inner[-1]["ronin.session"])
        self.assertEqual(self.token_request[1]["allow_redirects"], False)
        self.assertTrue(self.token_request[1]["code_verifier"])

    def test_callback_state_is_bound_to_browser_and_single_use(self):
        self.authorize()
        state = self.start()
        self.cookie = ""
        self.assertEqual(self.finish(state)[0][0], "401 Unauthorized")
        # Correct flow works once; token exchange cannot be retried via callback.
        state = self.start()
        self.assertEqual(self.finish(state)[0][0], "303 See Other")
        self.assertEqual(self.finish(state)[0][0], "401 Unauthorized")

    def test_expired_flow_and_duplicate_callback_parameters_fail(self):
        self.authorize()
        state = self.start()
        self.now += 601
        self.assertEqual(self.finish(state)[0][0], "401 Unauthorized")
        self.assertEqual(
            self.request("/auth/callback", "state=a&state=b&code=c")[0][0],
            "400 Bad Request",
        )

    def test_metadata_endpoint_origin_and_issuer_are_pinned(self):
        for name, value in [
            ("issuer", "https://different.example"),
            ("token_endpoint", "https://untrusted.example/token"),
            ("jwks_uri", "http://identity.example/keys"),
        ]:
            before = dict(self.metadata)
            self.metadata[name] = value
            self.assertEqual(self.request("/auth/login")[0][0], "401 Unauthorized")
            self.metadata = before

    def test_algorithm_issuer_audience_expiry_nonce_and_subject_validate(self):
        for change in (
            {"iss": "https://wrong.example"},
            {"aud": "wrong-client"},
            {"exp": self.now - 60},
            {"nonce": "wrong"},
            {"sub": ""},
            {"iat": self.now + 600},
        ):
            with self.subTest(change=change), self.assertRaises(Exception):
                verify_id_token(
                    self.encoded("expected", **change),
                    self.jwks,
                    self.config,
                    "expected",
                    now=self.now,
                )
        valid = verify_id_token(
            self.encoded("expected"), self.jwks, self.config, "expected", now=self.now
        )
        self.assertEqual(
            valid, {"issuer": self.config.issuer, "subject": "offline-subject"}
        )

    def test_wrong_signature_rejected_before_claim_use(self):
        other = RSAKey.generate_key(2048, parameters={"kid": "offline-test-key"})
        token = jwt.encode(
            {"alg": "RS256", "kid": "offline-test-key"},
            {"iss": self.config.issuer},
            other,
        )
        with self.assertRaises(Exception):
            verify_id_token(token, self.jwks, self.config, "nonce", now=self.now)

    def test_logout_requires_origin_and_session_csrf(self):
        self.authorize()
        result, _ = self.finish(self.start())
        self.cookie = next_value(result[1], "Set-Cookie").split(";")[0]
        self.request()
        csrf = self.inner[-1]["ronin.session"]["csrf"]
        self.assertEqual(
            self.request(
                "/auth/logout",
                values={"csrf": csrf},
                HTTP_ORIGIN="https://wrong.example",
            )[0][0],
            "403 Forbidden",
        )
        self.assertEqual(
            self.request("/auth/logout", values={"csrf": "wrong"})[0][0],
            "403 Forbidden",
        )
        self.assertEqual(
            self.request("/auth/logout", values={"csrf": csrf})[0][0], "303 See Other"
        )
        self.request()
        self.assertNotIn("ronin.user", self.inner[-1])

    def test_disabled_user_or_role_change_invalidates_session(self):
        self.authorize()
        result, _ = self.finish(self.start())
        self.cookie = next_value(result[1], "Set-Cookie").split(";")[0]
        self.store.put_user(
            self.config.issuer,
            "offline-subject",
            role="scout",
            active=False,
            expected_revision=self.user["revision"],
        )
        self.request()
        self.assertNotIn("ronin.user", self.inner[-1])

    def test_host_https_and_method_fail_closed(self):
        self.assertEqual(
            self.request("/auth/login", HTTP_HOST="evil.example")[0][0], "403 Forbidden"
        )
        self.assertEqual(
            self.request("/auth/login", **{"wsgi.url_scheme": "http"})[0][0],
            "403 Forbidden",
        )
        self.assertEqual(self.request("/auth/logout")[0][0], "405 Method Not Allowed")

    def test_external_return_targets_cannot_leave_app(self):
        self.authorize()
        result, _ = self.finish(self.start(next="https://evil.example"))
        self.assertEqual(next_value(result[1], "Location"), "/?view=lead")

    def test_provider_errors_are_generic_and_no_tokens_are_reflected(self):
        self.app.http_get = lambda url: (_ for _ in ()).throw(
            RuntimeError("secret-provider-body")
        )
        result, page = self.request("/auth/login")
        self.assertEqual(result[0], "401 Unauthorized")
        self.assertNotIn("secret-provider-body", page)

    def test_durable_throttle_blocks_repeated_login_attempts(self):
        for _ in range(20):
            self.request("/auth/login")
        result, _ = self.request("/auth/login")
        self.assertEqual(result[0], "429 Too Many Requests")
        self.now += 301
        self.assertEqual(self.request("/auth/login")[0][0], "303 See Other")


def next_value(headers, name):
    return next(value for key, value in headers if key == name)
