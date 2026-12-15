"""Adapter around the `entire` CLI for fetching checkpoint intent."""
import re
import subprocess

CHECKPOINT_ID_RE = re.compile(r"[0-9A-Z]{26}")


def get_intent(checkpoint_id: str) -> str:
    """Return the text of `entire checkpoint explain <id>`, or "" on any failure."""
    if not isinstance(checkpoint_id, str) or not CHECKPOINT_ID_RE.fullmatch(checkpoint_id):
        print("Warning: invalid checkpoint ID (expected 26 chars of 0-9A-Z); skipping intent.")
        return ""
    try:
        result = subprocess.run(
            ["entire", "checkpoint", "explain", checkpoint_id],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Warning: could not fetch intent for checkpoint {checkpoint_id}: {exc}")
        return ""
    return result.stdout.strip()
