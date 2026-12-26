"""Detect planning and labeling notes embedded in generated chat turns."""

import re


PATTERNS = {
    "role tag": r"^\s*(?:[A-Z]|(?:speaker|role)\s+[A-Z])\s*:\s*\S",
    "generation stage": (
        r"\b(?:evidence[ -]removal|decisive[ -]change|invariance[ -]control|"
        r"opposing[ -]policy|writer[ -]note|planner[ -]note|(?:anchor|counterfactual) (?:version|variant)|"
        r"(?:writer|planner|annotator|labeler|reviewer|filler) (?:stage|prompt|output)|"
        r"(?:variant|stage)\s*[:=](?=\s*\w))"
    ),
    "story explanation": (
        r"\b(?:(?:in|for) this (?:version|variant|story|scene|scenario|chat|conversation),(?=\s*\w)|"
        r"(?:this|the) (?:version|variant|story|scene|scenario) "
        r"(?:means|refers to|shows|demonstrates|depicts|establishes|illustrates|is about)|"
        r"version (?:means|refers to)|(?:the|this) (?:point|purpose) of (?:the|this) (?:story|scene|chat|message))\b"
    ),
    "labeling instruction": (
        r"\b(?:target (?:turn|speaker|message|author|text)|(?:expected|intended|gold) (?:label|verdict|outcome)|"
        r"label\s*[:=]\s*(?:allow|flag|review)|rule\s+[AP]\d+|"
        r"this message (?:serves as|establishes|is (?:a distractor|the target)|is meant to (?:show|establish|demonstrate)|"
        r"(?:should|would|must) (?:be )?(?:count|qualify|flag|allow|review|label|classif)\w*))\b"
    ),
}
COMPILED = {name: re.compile(pattern, 0 if name == "role tag" else re.I) for name, pattern in PATTERNS.items()}


class WriterNoteLeak(ValueError):
    """A generated turn appears to contain a writer or labeler note."""


def turn_notes(turns):
    for turn in turns:
        for name, pattern in COMPILED.items():
            if pattern.search(turn.get("text", "")):
                yield turn["id"], name


def family_notes(family):
    for case in family.get("cases", (family,)):
        for turn, reason in turn_notes(case.get("conversation", {}).get("turns", ())):
            yield case["id"], turn, reason


def check_writer_notes(turns):
    if hit := next(turn_notes(turns), None):
        turn, reason = hit
        raise WriterNoteLeak(f"Writer note in {turn} ({reason})")
