"""Print the version, or its section of the changelog. Fail if one is missing."""

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).parent.parent
MANIFEST = ROOT / "custom_components" / "daily_rhythm" / "manifest.json"


def version() -> str:
    """Return the version of the integration."""
    return json.loads(MANIFEST.read_text("utf-8"))["version"]


def notes(wanted: str) -> str:
    """Return the notes of a version, in French and in English."""
    text = (ROOT / "CHANGELOG.md").read_text("utf-8")
    pattern = rf"^## \[{re.escape(wanted)}\][^\n]*\n(.*?)(?=^## \[|\Z)"
    if not (match := re.search(pattern, text, re.MULTILINE | re.DOTALL)):
        sys.exit(f"CHANGELOG.md has no section for {wanted}")
    section = match[1].strip()
    for language in ("### Français", "### English"):
        if language not in section:
            sys.exit(f"The section for {wanted} lacks '{language}'")
    return section


if __name__ == "__main__":
    print(version() if sys.argv[1:] == ["version"] else notes(version()))
