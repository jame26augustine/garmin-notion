# encode_existing_tokens.py
import base64
import pathlib

token_file = pathlib.Path("~/.garmin_tokens/garmin_tokens.json").expanduser()
blob = base64.b64encode(token_file.read_bytes()).decode("ascii")
print(blob)
print(f"\nlen={len(blob)}  endswith '='={blob.endswith('=')}")
