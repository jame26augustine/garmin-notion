"""Generate Garmin DI tokens locally and output a base64 string for GitHub.

Usage:
    python scripts/generate_tokens.py

Reads GARMIN_EMAIL and GARMIN_PASSWORD from .env file.
Outputs a base64 token string to set as the GARMIN_TOKENS GitHub secret.
"""

import base64
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

email = os.getenv("GARMIN_EMAIL")
password = os.getenv("GARMIN_PASSWORD")

if not email or not password:
    print("Error: Set GARMIN_EMAIL and GARMIN_PASSWORD in .env")
    sys.exit(1)

from garminconnect import Garmin

print(f"Logging in as {email}...")
token_dir = Path.home() / ".garmin_tokens"
garmin = Garmin(email, password)
status, _ = garmin.login(str(token_dir))
if status == "needs_mfa":
    print("Error: Garmin MFA is required. Re-run interactively after enabling a prompt,")
    print("or complete MFA in the Garmin app and try again.")
    sys.exit(1)
print("Login successful!")

token_file = token_dir / "garmin_tokens.json"
token_str = base64.b64encode(token_file.read_bytes()).decode("ascii")
print(f"\nToken length: {len(token_str)} chars")
print("\nSet this as your GARMIN_TOKENS GitHub secret:")
print("=" * 60)
print(token_str)
print("=" * 60)
print("\nRun: gh secret set GARMIN_TOKENS")
print("Then paste the token string above when prompted.")
