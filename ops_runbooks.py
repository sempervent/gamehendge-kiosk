"""Load and render read-only runbooks. Untrusted labels are never interpolated raw."""

import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
SAFE = re.compile(r"^[A-Za-z0-9._:-]+$")
REQUIRED = (
    "id",
    "title",
    "resourceTypes",
    "rules",
    "description",
    "privileges",
    "risk",
    "diagnostics",
    "remediation",
    "verification",
    "preconditions",
    "sideEffects",
    "rollback",
    "escalation",
    "interpretation",
    "backups",
    "maintenance",
)


def load_library(path=None):
    file = Path(path or BASE / "runbooks" / "library.json")
    data = json.loads(file.read_text())
    books = data["runbooks"] if isinstance(data, dict) else data
    seen = set()
    for book in books:
        missing = [key for key in REQUIRED if key not in book]
        if missing:
            raise ValueError(f"Runbook {book.get('id')} missing {missing}")
        if book["id"] in seen:
            raise ValueError(f"Duplicate runbook {book['id']}")
        seen.add(book["id"])
        if book["risk"] not in (
            "read-only",
            "low-risk",
            "service-interruption",
            "data-risk",
            "destructive",
        ):
            raise ValueError(f"Invalid risk class for {book['id']}")
    return books


def by_id(runbook_id, books=None):
    for book in books or load_library():
        if book["id"] == runbook_id:
            return book
    return None


def safe_value(value):
    text = str(value or "")
    if not SAFE.match(text):
        raise ValueError("Refusing to interpolate an unsafe identifier")
    return text


def render_commands(commands, identities):
    rendered = []
    checked = {key: safe_value(value) for key, value in identities.items() if value}
    for command in commands:
        text = command
        for key, value in checked.items():
            text = text.replace("{" + key + "}", value)
        if "{" in text and "}" in text:
            rendered.append(
                {
                    "command": command,
                    "rendered": None,
                    "note": "A required resource identifier is missing or unsafe.",
                }
            )
        else:
            rendered.append({"command": command, "rendered": text, "note": ""})
    return rendered
