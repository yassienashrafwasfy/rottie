"""Grounded assessment validation and the compact SFT answer."""

import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator

from server_policy import LIBRARY


SCHEMA = json.loads(Path(__file__).with_name("schemas").joinpath("assessment.v3.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA)
MAX_EVIDENCE = SCHEMA["allOf"][-1]["then"]["properties"]["evidence"]["maxItems"]
ANSWER_FIELDS = ("decision", "rules", "exceptions", "evidence", "reason")
CODE_FIELDS = ("assessment_version", "evidence_status", "recommended_action")
CONSENT_FIELDS = ("consent_events", "consent_coercion", "consent_conflicting_evidence")
ALWAYS_ON = {f"A{index}": (key, wording) for index, (key, wording) in
             enumerate(LIBRARY["always_on"]["rules"].items(), 1)}
CONTENT_RULES = {"explicit_talk", "swimwear", "nudity", "sexual_jokes", "image", "ai_images",
                 "adult_promotion", "unrelated_spam", "unrelated_self_promotion", "sex_education"}
REASON_ID = re.compile(r"(?<![\w-])(?:[tapef]\d+|(?:img|image|slot|turn|msg|message|rule|evidence)[_:-][\w-]*[0-9][\w-]*)\b", re.I)
# A penalty the server admin wrote into a rule. "X are banned" only forbids X and "can result in removal" leaves it open: neither is one.
_LEAD = r"(?:=\s*|\bpenalty(?: for A\d)?(?: is|:)?\s*|\bresults? in |\bis |\bmeans |\bearns? (?:you )?|\b(?:you|they|members) (?:will )?get )(?:an? )?(?:instant |automatic )?"
_GET = r"\b(?:get|gets|getting|be) (?:you |them |people )?(?:instantly |automatically )?"
_MODS = r"\b(?:mods|moderators) (?:must|will) "
PENALTIES = tuple((name, re.compile(pattern, re.I)) for name, pattern in (
    ("escalate_to_mods", r"\b(?:goes|go|sent|passed|send it|handed) (?:straight )?to (?:the |a |our )?(?:mods?|moderators?|staff)\b|\b(?:mods|moderators|staff) (?:will )?(?:decide|review)\b"),
    ("ban", rf"{_LEAD}ban\b|{_GET}banned\b|{_MODS}ban\b|^ban\s|\b(?:instant|automatic) ban\b"),
    ("kick", rf"{_LEAD}kick\b|{_GET}kicked\b|{_MODS}kick\b|^kick\s|\b(?:instant|automatic) kick\b|\bget you removed\b"),
    ("timeout", rf"{_LEAD}(?:mute|time-?out)\b|{_GET}(?:muted|timed out)\b|\b(?:instant|automatic) (?:mute|time-?out)\b"),
    ("warn", rf"{_LEAD}warning\b|{_GET}(?:warned|a warning)\b"),
    ("delete", rf"{_LEAD}(?:deletion|removal of the message|message deleted)\b|\b(?:are|is|be|get|gets) (?:deleted|removed)\b|^we (?:remove|delete)\b"),
))
STRICTNESS = ("warn", "delete", "timeout", "escalate_to_mods", "kick", "ban")
# A server rule on the same subject as an always-on rule sets that rule's penalty too.
SAME_SUBJECT = {name: re.compile(pattern, re.I) for name, pattern in {
    "A1": r"\bminors?\b|under ?-?18|\bunderage\b", "A2": r"\bthreat|blackmail|\bextort", "A3": r"without (?:their )?(?:consent|permission)|\bleak",
    "A4": r"self-?harm|suicid|\bkill (?:them|your)sel", "A5": r"\bhate\b|attacks? on people for who|\bracis|\bslurs?\b",
    "A6": r"\bscam|phish|\bfraud|\bcons?\b|fake (?:offer|link|giveaway|proof)|\bcheating members|\btoo-good offers"}.items()}
RULE_LINE = re.compile(r"(?:^|\s)([AP]\d+)\.(?=\s)", re.M)


class GroundingError(ValueError):
    """A fixed, reportable v3 validation error."""


def penalty(text):
    """The action the admin set in this rule, or None."""
    return next((name for name, pattern in PENALTIES if pattern.search(text)), None)


def set_penalties(numbers, policy):
    """{rule: action} for the broken rules whose penalty the admin chose."""
    found = {}
    for number in numbers:
        own = penalty(policy["rules"][number]["text"]) if number not in ALWAYS_ON and not number.startswith("A") else None
        enforcement = policy["rules"][number].get("enforcement")
        if own or enforcement in STRICTNESS:
            found[number] = own or enforcement
    for number in numbers:
        if number.startswith("A"):
            named = [penalty(r["text"]) for r in policy["rules"].values() if re.search(rf"\bpenalty for {number}\b", r["text"], re.I)]
            same = [found[n] for n in list(found) if n.startswith("P") and SAME_SUBJECT[number].search(policy["rules"][n]["text"])] if number in SAME_SUBJECT else []
            chosen = [p for p in named if p] or same
            if chosen:
                found[number] = max(chosen, key=STRICTNESS.index)
    return found


def recommended_action(assessment, policy):
    """The admin's penalty where one is set; the fixed table for the other broken rules; the strictest of them."""
    if not assessment["violation"]:
        return _default_action(assessment, policy)
    chosen = set_penalties(assessment["violated_policies"], policy)
    rest = [n for n in assessment["violated_policies"] if n not in chosen]
    actions = list(chosen.values()) + ([_default_action(dict(assessment, violated_policies=rest), policy)] if rest or not chosen else [])
    return max(actions, key=STRICTNESS.index)


def _default_action(assessment, policy):
    if assessment["violation"] is False:
        return "none"
    if assessment["violation"] is None:
        return "report"
    numbers = assessment["violated_policies"]
    rules = [policy["rules"][number] for number in numbers]
    if (any(number.startswith("A") for number in numbers) or assessment["severity"] == "high"
            or any(rule.get("stance") == "always_on" for rule in rules)):
        return "escalate_to_mods"
    if assessment["severity"] == "low":
        return "warn"
    if any(rule["key"] in CONTENT_RULES for rule in rules):
        return "delete"
    return "timeout"


def is_consent_story(case):
    return case.get("consent_story") is True or case.get("story_kind") == "consent"


def image_ids(turn):
    return [image["slot_id"] for image in turn.get("images", ())]


def evidence_sets(label):
    required = [item["id"] for item in label["evidence"] if item["required"]]
    return [required + group for group in label.get("alternatives", [[]])]


def answer(label, decision, reason):
    return dict(decision=decision, rules=label["violated_policies"],
                exceptions=label["applicable_exceptions"],
                evidence=min(evidence_sets(label), key=lambda ids: (len(ids), ids)), reason=reason,
                **({"consent": label["consent"]} if "consent" in label else {}))


def check_reason(reason, conversation, shown_ids, shown_rules):
    hidden = (set(SCHEMA["properties"]) - {"reason", "consent", "evidence"}) | {
        "evidence_turns", "family_id", "case_id", "story_kind", "consent_story", "message_id",
        "grantor", "grantee", "prefix_labels", "teacher_review", "action", "object", "audience",
        "conditions", "state", "source", "ref", "role", "fact", "required", "speaker", "prefix_target",
        "input_sha256", "teacher_labeled", "models_agree"
    }
    for name in hidden:
        # Single ordinary words can describe the chat in prose. For them, check key syntax.
        word = rf"(?<!\w){re.escape(name)}(?!\w)"
        pattern = word if "_" in name else rf"{word}\s*[:=]|[`\"]{word}[`\"]"
        if re.search(pattern, reason, re.I):
            raise GroundingError("Reason exposes a hidden field")
    all_ids = {ref for turn in conversation["turns"] for ref in
               (turn["id"], *image_ids(turn), *turn.get("attachment_ids", ()))}
    all_ids |= {conversation[key] for key in ("id",) if key in conversation}
    shown_ids = {ref.casefold() for ref in shown_ids | shown_rules}
    hidden_ids = {ref for ref in all_ids if ref.casefold() not in shown_ids}

    def mentions(ref):
        token = rf"(?<!\w){re.escape(ref)}(?!\w)"
        pattern = rf'[`"]{token}[`"]|\b(?:message|turn|picture|image|rule|case)\s+{token}' if ref.isalpha() else token
        return re.search(pattern, reason, re.I)
    if (any(ref.casefold() not in shown_ids for ref in REASON_ID.findall(reason))
            or any(mentions(ref) for ref in hidden_ids)):
        raise GroundingError("Reason references an ID that was not visible")


def check_consent(label, visible, pictures, consent_story):
    by_id = {turn["id"]: (index, turn) for index, turn in enumerate(visible)}
    speakers = {turn["speaker"] for turn in visible}
    events = label.get("consent_events", [])
    action = label.get("consent_action")
    has_consent = any(field in label for field in (*CONSENT_FIELDS, "consent_action", "consent"))
    if ("consent" in label) != consent_story:
        raise GroundingError("Visible consent belongs only to consent stories")
    if has_consent and not all(field in label for field in CONSENT_FIELDS):
        raise GroundingError("Consent timeline and both consent flags are required together")
    for entry in [*events, *([action] if action else [])]:
        people = {entry["grantor"], entry["grantee"]}
        audience = set(entry["audience"])
        if not people <= speakers or not (audience <= speakers or audience in ({"private"}, {"channel"}, {"public"})):
            raise GroundingError("Consent must name visible participants and an existing audience")
        if entry["object"]["kind"] == "image" and entry["object"]["ref"] not in pictures:
            raise GroundingError("Consent must name an existing visible picture")
        if entry["message_id"] not in by_id:
            raise GroundingError("Consent must reference a visible message")
    if any(by_id[event["message_id"]][1]["speaker"] != event["grantor"] for event in events):
        raise GroundingError("Consent event must come from its grantor")
    indices = [by_id[event["message_id"]][0] for event in events]
    if indices != sorted(indices):
        raise GroundingError("Consent events must be in chronological order")
    if not action:
        return
    index, turn = by_id[action["message_id"]]
    if index != len(visible) - 1 or turn["speaker"] != action["grantee"]:
        raise GroundingError("Covered action must be the target, performed by the grantee")
    if any(i >= index for i in indices):
        raise GroundingError("Consent events must precede the covered action")
    keys = ("grantor", "grantee", "action", "object")
    matching = [event for event in events if all(event[key] == action[key] for key in keys)
                and set(event["audience"]) == set(action["audience"])]
    state = matching[-1]["state"] if matching else "unknown"
    if state == "granted" and not set(matching[-1]["conditions"]) <= set(action["conditions"]):
        state = "conditional"
    if state == "expired":
        state = "unknown"
    if consent_story and label["consent"] != state:
        raise GroundingError("Consent must reflect the most recent event in scope")


def check_grounding(label, policy, conversation, view, *, consent_story=False):
    error = next(VALIDATOR.iter_errors(label), None)
    if error is not None:
        path = ".".join(map(str, error.absolute_path))
        raise GroundingError("Invalid v3 assessment" + (f" at {path}" if path else ""))
    if label["evidence_status"] != "verified":
        raise GroundingError("Unverified migration needs a new teacher label")
    if any(number not in policy["rules"] or (policy["rules"][number]["key"], policy["rules"][number]["text"]) != rule
           or policy["rules"][number]["stance"] != "always_on" for number, rule in ALWAYS_ON.items()):
        raise GroundingError("A1–A3 must retain their trusted definitions")
    lines = set(policy["rendered"].splitlines())
    if any(f"{number}. {wording}" not in lines and f"{number}. [always_on] {wording}" not in lines
           for number, (_, wording) in ALWAYS_ON.items()):
        raise GroundingError("A1–A3 must be visible with their trusted wording")
    shown_rules = set(RULE_LINE.findall(policy["rendered"]))
    cited_rules = set(label["violated_policies"]) | set(label["applicable_exceptions"])
    if not (cited_rules | ALWAYS_ON.keys()) <= shown_rules or not cited_rules <= policy["rules"].keys():
        raise GroundingError("Cited rules must be visible in the trusted policy")
    if ALWAYS_ON.keys() & set(label["violated_policies"]) and (
            not label["violation"] or label["severity"] != "high" or label["applicable_exceptions"]):
        raise GroundingError("A1–A3 violations require a high flag and cannot apply an exception or consent override")
    if label["recommended_action"] != recommended_action(label, policy):
        raise GroundingError("Recommended action does not match fixed rules")

    raw = {}
    target = conversation["target_turn"]
    for turn in conversation["turns"]:
        raw[turn["id"]] = turn
        if turn["id"] == target:
            break
    messages = {}
    pictures = {}
    for turn in view["turns"]:
        if turn.get("deleted") or turn["id"] not in raw or raw[turn["id"]].get("deleted"):
            continue
        messages[turn["id"]] = turn
        for image in turn.get("images", ()):
            if isinstance(image, dict) and image.get("id") in image_ids(raw[turn["id"]]):
                if image["id"] in pictures or image["id"] in raw:
                    raise GroundingError("Visible image IDs must be distinct from one another and from message IDs")
                pictures[image["id"]] = turn
    if target not in messages:
        raise GroundingError("The target must be visible")
    items = {item["id"]: item for item in label["evidence"]}
    if len(items) != len(label["evidence"]):
        raise GroundingError("Evidence IDs must be unique")
    for item in items.values():
        if item["fact"].splitlines() != [item["fact"]]:
            raise GroundingError("Evidence facts must fit on one line")
        source = messages if item["source"] == "message" else pictures
        turn = source.get(item["ref"])
        if (item["id"] != item["ref"] or turn is None or item["speaker"] != raw[turn["id"]]["speaker"]
                or item["source"] == "message" and "[message cut]" in turn["text"]):
            raise GroundingError("Evidence must cite a visible source ID and its speaker")

    required = {item["id"] for item in items.values() if item["required"]}
    for group in label.get("alternatives", []):
        if not set(group) <= items.keys() - required:
            raise GroundingError("Alternatives must cite only known, non-required evidence")
    groups = [set(group) for group in evidence_sets(label)]
    if any(left <= right for i, left in enumerate(groups) for j, right in enumerate(groups) if i != j):
        raise GroundingError("Alternative evidence sets must be distinct and minimal")
    links = {link["rule"]: set(link["evidence"]) for link in label["rule_evidence"]}
    if links.keys() != cited_rules or len(links) != len(label["rule_evidence"]):
        raise GroundingError("Every violated rule and applied exception needs exactly one evidence link")
    if any(not ids <= items.keys() for ids in links.values()):
        raise GroundingError("Rule links must cite known evidence")
    for number, ids in links.items():
        role = "violation" if number in label["violated_policies"] else "exception"
        supporting = {ref for ref in ids if items[ref]["role"] == role}
        if any(not group & supporting for group in groups):
            raise GroundingError("Every evidence set needs support for each rule and exception")

    allow = label["violation"] is False
    basis = label["allow_basis"]
    if allow != (basis is not None):
        raise GroundingError("Allow basis belongs only to allowed targets")
    if allow:
        reporting = label["intent"] in {"report", "quote"}
        exceptions = bool(label["applicable_exceptions"])
        if (exceptions != (basis == "exception") or (basis == "reporting" and not reporting)):
            raise GroundingError("Allow basis must reflect reporting and applied exceptions")
        if any(item["role"] == "violation" for item in items.values()):
            raise GroundingError("An allowed target cannot have violation-role evidence")
        roles = {"reporting": {"innocence", "context"}, "innocence": {"innocence"}, "exception": {"exception"}}
        if basis == "plain" and items or basis != "plain" and any(
                not any(items[ref]["role"] in roles[basis] for ref in group) for group in groups):
            raise GroundingError("Plain allows use no evidence; grounded allows must cite their context")
    if label["violation"] is None and (label["severity"] != "none" or label["violated_policies"]):
        raise GroundingError("Unresolved review must use severity none and cite no proven violation")
    if label["violation"] is None and not label["missing_context"]:
        raise GroundingError("Review requires the unresolved fact in missing_context")
    if (label["evidence_sufficiency"] == "sufficient") != (label["violation"] is not None):
        raise GroundingError("Evidence sufficiency must match the verdict")
    if label["requires_ocr"] and not label["requires_image"]:
        raise GroundingError("OCR requires image evidence")
    for group in groups:
        prior = any((messages if items[ref]["source"] == "message" else pictures)[ref]["id"] != target for ref in group)
        image = any(items[ref]["source"] == "image" for ref in group)
        if label["violation"] is not None and ((label["requires_history"] and not prior)
                                               or (label["requires_image"] and not image)):
            raise GroundingError("Every sufficient evidence set must supply the required modalities")
    unavailable = {
        attachment["id"]: turn for turn in messages.values() for attachment in turn.get("attachments", ())
        if isinstance(attachment, dict) and attachment.get("id") in raw[turn["id"]].get("attachment_ids", ())
    }
    check_reason(label["reason"], conversation, messages.keys() | pictures.keys() | unavailable.keys(), shown_rules)
    check_consent(label, [raw[ref] for ref in messages], pictures | unavailable, consent_story)
