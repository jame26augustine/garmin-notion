"""Tests for Garmin authentication used by GitHub Actions syncs."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from garmin_to_notion.config import Settings
from zoneinfo import ZoneInfo


DI_TOKENS = {
    "di_token": "access-token",
    "di_refresh_token": "refresh-token",
    "di_client_id": "client-id",
}

LEGACY_TOKENS = {
    "oauth1": {"oauth_token": "legacy", "oauth_token_secret": "legacy"},
    "oauth2": {"access_token": "legacy"},
}


def _settings() -> Settings:
    return Settings(
        garmin_email="james@example.com",
        garmin_password="secret",
        notion_token="ntn_test",
        activities_db_id=None,
        pr_db_id=None,
        steps_db_id=None,
        sleep_db_id=None,
        workouts_db_id=None,
        summary_db_id=None,
        fitness_summary_db_id=None,
        timezone=ZoneInfo("UTC"),
        fetch_limit=10,
        days_back=7,
        summary_window_months=2,
    )


class InitClientsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.token_dir = Path(self._tmpdir.name) / "garmin_tokens"
        self.env = {
            "GARMIN_TOKENSTORE": str(self.token_dir),
            "GARMIN_TOKENS": "",
        }

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _garmin(self) -> MagicMock:
        garmin = MagicMock()
        garmin.display_name = "james"
        garmin.login.return_value = (None, None)
        garmin.client = MagicMock()
        return garmin

    def test_prefers_cached_di_tokens_over_secret(self) -> None:
        self.token_dir.mkdir()
        cached = {
            "di_token": "cached-access",
            "di_refresh_token": "cached-refresh",
            "di_client_id": "cached-client",
        }
        (self.token_dir / "garmin_tokens.json").write_text(json.dumps(cached))
        secret = base64.b64encode(json.dumps(DI_TOKENS).encode()).decode()

        garmin = self._garmin()
        with (
            patch.dict(os.environ, {**self.env, "GARMIN_TOKENS": secret}, clear=False),
            patch("garmin_to_notion.clients.TOKENSTORE_DIR", self.token_dir),
            patch("garmin_to_notion.clients.GarminClient", return_value=garmin) as garmin_cls,
            patch("garmin_to_notion.clients.NotionClient"),
        ):
            from garmin_to_notion.clients import init_clients

            init_clients(_settings())

        written = json.loads((self.token_dir / "garmin_tokens.json").read_text())
        self.assertEqual(written["di_refresh_token"], "cached-refresh")
        garmin.login.assert_called_once_with(str(self.token_dir))
        garmin_cls.assert_called()

    def test_materializes_new_format_secret_when_cache_empty(self) -> None:
        secret = base64.b64encode(json.dumps(DI_TOKENS).encode()).decode()
        garmin = self._garmin()

        with (
            patch.dict(os.environ, {**self.env, "GARMIN_TOKENS": secret}, clear=False),
            patch("garmin_to_notion.clients.TOKENSTORE_DIR", self.token_dir),
            patch("garmin_to_notion.clients.GarminClient", return_value=garmin),
            patch("garmin_to_notion.clients.NotionClient"),
        ):
            from garmin_to_notion.clients import init_clients

            init_clients(_settings())

        written = json.loads((self.token_dir / "garmin_tokens.json").read_text())
        self.assertEqual(written["di_refresh_token"], "refresh-token")
        garmin.login.assert_called_once_with(str(self.token_dir))

    def test_ignores_legacy_garth_secret_and_logs_in_with_tokenstore(self) -> None:
        secret = base64.b64encode(json.dumps(LEGACY_TOKENS).encode()).decode()
        garmin = self._garmin()

        with (
            patch.dict(os.environ, {**self.env, "GARMIN_TOKENS": secret}, clear=False),
            patch("garmin_to_notion.clients.TOKENSTORE_DIR", self.token_dir),
            patch("garmin_to_notion.clients.GarminClient", return_value=garmin),
            patch("garmin_to_notion.clients.NotionClient"),
        ):
            from garmin_to_notion.clients import init_clients

            init_clients(_settings())

        self.assertFalse((self.token_dir / "oauth1_token.json").exists())
        garmin.login.assert_called_once_with(str(self.token_dir))

    def test_rate_limit_fails_the_run_instead_of_skipping(self) -> None:
        from garminconnect import GarminConnectTooManyRequestsError

        garmin = self._garmin()
        garmin.login.side_effect = GarminConnectTooManyRequestsError("429")

        with (
            patch.dict(os.environ, self.env, clear=False),
            patch("garmin_to_notion.clients.TOKENSTORE_DIR", self.token_dir),
            patch("garmin_to_notion.clients.GarminClient", return_value=garmin),
            patch("garmin_to_notion.clients.NotionClient"),
            patch("garmin_to_notion.clients.time.sleep"),
        ):
            from garmin_to_notion.clients import init_clients

            with self.assertRaises(SystemExit) as raised:
                init_clients(_settings())

        self.assertEqual(raised.exception.code, 1)
        self.assertGreaterEqual(garmin.login.call_count, 2)

    def test_retries_rate_limit_then_succeeds(self) -> None:
        from garminconnect import GarminConnectTooManyRequestsError

        garmin = self._garmin()
        garmin.login.side_effect = [
            GarminConnectTooManyRequestsError("429"),
            (None, None),
        ]

        with (
            patch.dict(os.environ, self.env, clear=False),
            patch("garmin_to_notion.clients.TOKENSTORE_DIR", self.token_dir),
            patch("garmin_to_notion.clients.GarminClient", return_value=garmin),
            patch("garmin_to_notion.clients.NotionClient"),
            patch("garmin_to_notion.clients.time.sleep") as sleeper,
        ):
            from garmin_to_notion.clients import init_clients

            clients = init_clients(_settings())

        self.assertIs(clients.garmin, garmin)
        self.assertEqual(garmin.login.call_count, 2)
        sleeper.assert_called()


if __name__ == "__main__":
    unittest.main()
