"""Owner commands understood without the language model (instant and reliable, Hinglish too)."""
from __future__ import annotations

import re

PATTERNS = [
    ("start", r"(month[\s-]*end|month[\s-]*end sales|close (the )?(books|month|accounts)|mahine ka (hisaab|close|closing)|month close|closing (shuru|start)|start (the )?close)"),
    ("next", r"(fast[\s-]*forward|next (business )?day|agle din|skip (ahead|to (tomorrow|next))|aage badho|time skip)"),
    ("console", r"(owner console|console|dashboard|action log|audit log|log dikhao|show (me )?(the )?log)"),
    ("reset", r"reset (the )?demo"),
    ("status", r"(\bstatus\b|progress|kya (chal raha|hua|scene)|kahan tak|close kahan|where are we)"),
]


def match(text: str) -> str | None:
    t = re.sub(r"^(?:(?:hey|hi) )?sunday[, :]*", "", text.strip().lower())
    # Status questions and negations MUST NOT accidentally start a workflow.
    if re.search(r"\b(status|progress)\b|kya (chal raha|hua|scene)|kahan tak|close kahan|where are we", t):
        return "status"
    if re.search(r"^(?:don't|do not|never|stop|cancel|not)\b", t):
        return None
    if re.search(r"^(?:start|run|begin|execute|perform|do)(?: the)? (?:month[ -]*end(?: sales| close)?|close(?: the)?(?: books| month| accounts)?|month close)|^mahine ka (?:hisaab|close|closing)|^closing (?:shuru|start)", t):
        return "start"
    for name, pat in PATTERNS[1:]:
        if re.search(pat, t):
            return name
    return None
