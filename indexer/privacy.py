"""Content privacy rules. Separate from session privacy (local_only / cloud_ok).

Never in a video, caption, title or pitch: addresses / street names, phone numbers, family.
Client homes: fine, but only under the project names said on camera;
otherwise "a client home". Phone calls: usable only when the conversation itself is good content,
and always flagged for the creative director's OK.

Moments get flags from the describe step (moments.sensitive). Every AI step that picks or writes
content uses `RULE` in its prompt and `blocked()` / `flagged()` to filter what it is shown.
"""
from __future__ import annotations

import json
import re

BLOCK = {"address", "phone_number", "family", "other_private"}  # never used
REVIEW = {"phone_call"}  # usable only with the creative director's OK

RULE = """Privacy (hard rule): never put an address, street name, house number, phone number, or anything
about the creator's family into titles, captions, graphics, end cards or pitches. Refer to a client home
only by a project name the creator says on camera; otherwise say "a client home".
Material marked [PHONE CALL] may be used only if the conversation itself is the content and is not personal;
say so in notes so the creative director can approve it."""

PHONE = re.compile(r"\b(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")
STREET = re.compile(r"\b\d{2,6}\s+(?:[A-Z][a-z]+\s){1,3}(?:street|st|drive|dr|lane|ln|road|rd|avenue|ave|"
                    r"boulevard|blvd|court|ct|circle|cir|way|parkway|pkwy|trail|trl|place|pl)\b", re.I)


def flags(con, filename: str, a: float, b: float) -> set[str]:
    """All sensitive flags of moments overlapping [a, b) of a clip."""
    out: set[str] = set()
    for (s,) in con.execute("SELECT m.sensitive FROM moments m JOIN files f ON f.id=m.file_id "
                            "WHERE f.filename=? AND m.end>? AND m.start<? AND m.sensitive IS NOT NULL",
                            (filename, a, b)):
        out |= set(json.loads(s or "[]"))
    return out


def blocked(con, filename: str, a: float, b: float) -> set[str]:
    return flags(con, filename, a, b) & BLOCK


def text_hits(text: str) -> list[str]:
    """Phone numbers / street addresses written or spoken as text (second line of defence)."""
    return [m.group(0) for m in PHONE.finditer(text)] + [m.group(0) for m in STREET.finditer(text)]
