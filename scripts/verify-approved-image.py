#!/usr/bin/env python3
"""Verify the archive received by the downstream CI runner."""
import hashlib
import json
from pathlib import Path
import re
import sys


def verify(directory, revision):
    summary = json.loads((directory / "summary.json").read_text())
    if not re.fullmatch(r"[0-9a-f]{40,64}", revision) or summary["git_revision"] != revision:
        raise ValueError("Archive is from a different Git revision")
    image_id = summary["image_id"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise ValueError("Invalid expected image ID")
    with (directory / "image.tar").open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != summary["archive_sha256"]:
        raise ValueError("Archive checksum does not match scanned archive")
    print(image_id)


if __name__ == "__main__":
    try:
        directory, revision = sys.argv[1:]
        verify(Path(directory), revision)
    except (ValueError, KeyError, TypeError, OSError) as error:
        sys.exit(f"Promotion input error: {error}")
