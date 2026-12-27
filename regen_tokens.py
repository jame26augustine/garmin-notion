"""Regenerate Garmin DI tokens and emit the GARMIN_TOKENS secret value.

Run interactively. If the account uses MFA, Garmin will prompt for a code.
Output: a base64 blob you paste into the GARMIN_TOKENS repo secret.
"""
from __future__ import annotations

import base64
import sys
from getpass import getpass
from pathlib import Path

from garminconnect import Garmin

email = input("Garmin email: ").strip()
password = getpass("Garmin password: ")


def mfa_prompt() -> str:
    return input("MFA code from Garmin: ").strip()


token_dir = Path.home() / ".garmin_tokens"
garmin = Garmin(email, password, prompt_mfa=mfa_prompt)
try:
    garmin.login(str(token_dir))
except Exception as e:
    print(f"Login failed: {e}", file=sys.stderr)
    sys.exit(1)

token_file = token_dir / "garmin_tokens.json"
print(f"\nLocal tokens written to: {token_file}")

blob = base64.b64encode(token_file.read_bytes()).decode("ascii")
print("\n=== GARMIN_TOKENS secret value (copy everything between the lines) ===")
print(blob)
print("=== end ===")
print(f"\nLength: {len(blob)} chars")
