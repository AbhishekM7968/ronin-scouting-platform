"""Offline identity-discovery tests; provider and browser are mocked."""

from unittest import TestCase
from unittest.mock import Mock, patch

from discover_google_subject import discover


class DiscoverGoogleSubjectTests(TestCase):
    def test_verified_identity_uses_desktop_pkce_and_expected_audience(self):
        flow = Mock(
            client_type="installed", client_config={"client_id": "offline-client"}
        )
        flow.run_local_server.return_value = Mock(id_token="synthetic-token")
        claims = {
            "iss": "https://accounts.google.com",
            "email_verified": True,
            "email": "test@example.invalid",
            "sub": "123456789",
        }
        with (
            patch(
                "discover_google_subject.InstalledAppFlow.from_client_secrets_file",
                return_value=flow,
            ) as factory,
            patch(
                "discover_google_subject.verify_oauth2_token", return_value=claims
            ) as verify,
        ):
            self.assertEqual(
                discover("synthetic.json"), ("test@example.invalid", "123456789")
            )
        self.assertTrue(factory.call_args.kwargs["autogenerate_code_verifier"])
        self.assertEqual(verify.call_args.kwargs["audience"], "offline-client")
        self.assertEqual(
            flow.run_local_server.call_args.kwargs["bind_addr"], "127.0.0.1"
        )

    def test_unverified_or_malformed_account_is_rejected(self):
        flow = Mock(
            client_type="installed", client_config={"client_id": "offline-client"}
        )
        flow.run_local_server.return_value = Mock(id_token="synthetic-token")
        valid = {
            "iss": "https://accounts.google.com",
            "email_verified": True,
            "email": "test@example.invalid",
            "sub": "123456789",
        }
        with patch(
            "discover_google_subject.InstalledAppFlow.from_client_secrets_file",
            return_value=flow,
        ):
            for changes in (
                {"email_verified": False},
                {"iss": "https://evil.invalid"},
                {"sub": "not-numeric"},
            ):
                with (
                    patch(
                        "discover_google_subject.verify_oauth2_token",
                        return_value={**valid, **changes},
                    ),
                    self.assertRaises(ValueError),
                ):
                    discover("synthetic.json")
            flow.client_type = "web"
            with self.assertRaises(ValueError):
                discover("synthetic.json")
