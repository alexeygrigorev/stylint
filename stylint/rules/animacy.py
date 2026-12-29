"""Animacy rule: animate-only verbs with inanimate subjects.

Mechanical form of standing correction t3060u ("People act, things
do not") for the decidable verb class; see stylint/animacy.py for
the detector, its lexicons and its documented limits. Default-on:
every stylint run emits these findings, including the deslop
pipeline's zero-findings gate (preserve_gate.py shells out to the
CLI with an ignore set that does not include this tag).
"""

from ..animacy import find_animacy
from ..models import Finding
from ..tags import Tag


def check_animacy_line(plain: str, line_no: int, rel) -> list[Finding]:
    return [
        Finding(
            rel,
            line_no,
            Tag.ANIMACY,
            f"'{hit.phrase}' - animate action attributed to an "
            f"inanimate subject: '{hit.subject}' cannot "
            f"'{hit.verb_base}'; people act, things do not (t3060u) - "
            "make a person or 'we' the subject",
        )
        for hit in find_animacy(plain)
    ]
