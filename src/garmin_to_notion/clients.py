"""Garmin and Notion client initialization."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

from garminconnect import Garmin as GarminClient
from garminconnect import GarminConnectTooManyRequestsError
from notion_client import Client as NotionClient

from garmin_to_notion.config import Settings

logger = logging.getLogger(__name__)

TOKENSTORE_DIR = Path(os.getenv("GARMIN_TOKENSTORE", "~/.garmin_tokens")).expanduser()
TOKEN_FILE_NAME = "garmin_tokens.json"
LOGIN_ATTEMPTS = 4
LOGIN_BACKOFF_SECONDS = (20, 45, 90)


@dataclass
class Clients:
    garmin: GarminClient
    notion: NotionClient


def _decode_token_blob(raw: str) -> dict | None:
    """Decode a GARMIN_TOKENS value as JSON or base64-encoded JSON."""
    raw = (raw or "").strip()
    if not raw:
        return None

    candidates = [raw]
    try:
        candidates.append(base64.b64decode(raw).decode("utf-8"))
    except Exception:
        pass

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except Exception:
            continue
        if isinstance(data, dict):
            return data
    logger.warning("Failed to decode GARMIN_TOKENS")
    return None


def _is_di_tokens(data: dict | None) -> bool:
    """Return True when the payload is a garminconnect 0.3 DI token bundle."""
    return bool(data and data.get("di_token") and data.get("di_refresh_token"))


def _token_file() -> Path:
    return TOKENSTORE_DIR / TOKEN_FILE_NAME


def _cached_di_tokens_exist() -> bool:
    path = _token_file()
    if not path.exists():
        return False
    try:
        return _is_di_tokens(json.loads(path.read_text()))
    except Exception as e:
        logger.warning("Failed to read cached Garmin tokens: %s", e)
        return False


def _write_di_tokens(tokens: dict) -> None:
    TOKENSTORE_DIR.mkdir(parents=True, exist_ok=True)
    path = _token_file()
    payload = {
        "di_token": tokens["di_token"],
        "di_refresh_token": tokens["di_refresh_token"],
        "di_client_id": tokens.get("di_client_id"),
    }
    path.write_text(json.dumps(payload))
    try:
        path.chmod(0o600)
        TOKENSTORE_DIR.chmod(0o700)
    except OSError:
        pass


def _prepare_tokenstore() -> None:
    """Prefer refreshed cache tokens; seed from GARMIN_TOKENS only on a miss.

    Garmin rotates the refresh token on every successful refresh, so a stale
    secret must not overwrite a newer cached session. Legacy garth OAuth
    bundles cannot be converted and are ignored.
    """
    if _cached_di_tokens_exist():
        logger.info("Using cached Garmin DI tokens from %s", TOKENSTORE_DIR)
        return

    data = _decode_token_blob(os.getenv("GARMIN_TOKENS", ""))
    if _is_di_tokens(data):
        _write_di_tokens(data)
        logger.info("Loaded Garmin DI tokens from GARMIN_TOKENS secret")
        return

    if data and ("oauth1" in data or "oauth2" in data):
        logger.warning(
            "GARMIN_TOKENS uses the old garth OAuth format, which is no longer "
            "supported. Falling back to credential login to create DI tokens."
        )


def _login_with_retry(garmin: GarminClient) -> None:
    last_error: Exception | None = None
    tokenstore = str(TOKENSTORE_DIR)

    for attempt in range(1, LOGIN_ATTEMPTS + 1):
        try:
            status, _ = garmin.login(tokenstore)
            if status == "needs_mfa":
                logger.error(
                    "Garmin MFA is required for this account. Generate DI tokens "
                    "locally with scripts/generate_tokens.py and store them in "
                    "the GARMIN_TOKENS secret, or complete MFA before retrying."
                )
                raise SystemExit(1)
            return
        except GarminConnectTooManyRequestsError as e:
            last_error = e
            if attempt >= LOGIN_ATTEMPTS:
                break
            delay = LOGIN_BACKOFF_SECONDS[min(attempt - 1, len(LOGIN_BACKOFF_SECONDS) - 1)]
            logger.warning(
                "Garmin rate-limited login (attempt %d/%d). Retrying in %ds.",
                attempt,
                LOGIN_ATTEMPTS,
                delay,
            )
            time.sleep(delay)
        except SystemExit:
            raise
        except Exception as e:
            logger.error("Failed to authenticate: %s", e)
            raise SystemExit(1) from e

    logger.error(
        "Garmin login still rate-limited after %d attempts: %s",
        LOGIN_ATTEMPTS,
        last_error,
    )
    raise SystemExit(1) from last_error


def init_clients(settings: Settings) -> Clients:
    """Initialize and authenticate both Garmin and Notion clients.

    Auth priority:
    1. Cached DI tokens on disk (refreshed by previous GitHub Actions runs)
    2. GARMIN_TOKENS secret, if it holds a garminconnect 0.3 DI bundle
    3. Credential login, which writes DI tokens for later runs
    """
    logger.info("Authenticating with Garmin Connect...")
    _prepare_tokenstore()

    garmin = GarminClient(settings.garmin_email, settings.garmin_password)
    _login_with_retry(garmin)

    try:
        garmin.client.dump(str(TOKENSTORE_DIR))
        logger.info("Saved Garmin tokens to %s", TOKENSTORE_DIR)
    except Exception as e:
        logger.warning("Could not persist Garmin tokens after login: %s", e)

    logger.info("Garmin auth successful (user: %s)", garmin.display_name)
    return Clients(garmin=garmin, notion=NotionClient(auth=settings.notion_token))


def init_notion_only(settings: Settings) -> NotionClient:
    """Initialize only the Notion client (for tools that don't need Garmin)."""
    return NotionClient(auth=settings.notion_token)
