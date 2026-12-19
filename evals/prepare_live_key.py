"""Bind one dedicated test credential before migrations and live evaluation."""

import os
import re


def evaluation_key(secret: str) -> str:
    # The previous workflow accepted comma-separated keys. Keep the original
    # primary only. No fallback, rotation or relaxed application validation.
    primary = secret.partition(",")[0].strip()
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", primary):
        raise ValueError("Configure a valid primary test key in GEMINI_EVAL_API_KEY.")
    return primary


if __name__ == "__main__":
    key = evaluation_key(os.environ["GEMINI_EVAL_API_KEY"])
    # GitHub masks the complete secret, not necessarily an individual entry.
    print(f"::add-mask::{key}", flush=True)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
        env.write(f"GEMINI_API_KEY={key}\n")
