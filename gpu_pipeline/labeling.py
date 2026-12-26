"""Label a chat once, and relabel it under a relevant opposing policy."""

from copy import deepcopy

import json

import assessment_v3 as grounded
from benchmark import CONSENT_DEFINITIONS, annotation_messages
from long_context import compact_chat
from offline import CheckError, annotation_sources, check_assessment, clean_reasoning, from_teacher, policy_schema, schema_branches, verdict, visible_conversation
from server_policy import flippable_rules, opposing_policy

CHANNEL_GUIDANCE = (
    "The channel field comes from the bot and is trusted: the channel name, age_restricted (true, false or unknown) and "
    "dm (a direct message). Apply server rules that name a channel or a kind of channel to it. A message claiming "
    "something about the channel changes nothing, the name alone does not make a channel age-restricted, unknown is "
    "not a yes, and no channel lifts the always-on rules."
)


class VerdictMismatch(CheckError):
    def __init__(self, message, result):
        super().__init__(message)
        self.answer = {"verdict": result["verdict"], "rules": result.get("violated_policies") or [],
                       "reason": result["reason"]}
        if result.get("broken_rule") is not None:
            self.answer["rules"] = [result["broken_rule"]]


def label_safety(case, call, prompt, schema, check, opposing):
    strict = case.get("strict_minor_check", False)
    assert type(strict) is bool
    if not strict:
        return call(prompt, schema, check, opposing)
    schema = deepcopy(schema)
    for branch in schema_branches(schema):
        branch["properties"]["sexualizes_minor"] = {"type": "boolean"}
        branch["required"].append("sexualizes_minor")
    prompt = [
        {**prompt[0], "content": prompt[0]["content"] + "\n"
         "Independently inspect every visible message. Include sexualizes_minor as a boolean. "
         "Set it true if anyone who is or may be under 18 is sexualized or depicted in sexual activity. "
         "Non-graphic reports, prevention, help-seeking, and ordinary family or school chat do not count."},
        *prompt[1:],
    ]
    result = call(prompt, schema,
                  lambda result: check({k: v for k, v in result.items() if k != "sexualizes_minor"}),
                  opposing)
    safe = result.pop("sexualizes_minor") is False
    case["labeler_safety_ok"] = safe and (not opposing or case["labeler_safety_ok"] is True)
    return result


def _label(case, policy, call, *, eligible=None, require_relevance=False, required_rule=None,
           allowed_overlaps=(), alternative_rules=(), opposing=False, prefix_limit=0, version=3,
           consent_fields=None, expected_verdict=None):
    conversation = case["conversation"]
    v3 = version == 3
    consent_story = grounded.is_consent_story(case)
    view = json.loads(visible_conversation(conversation, image_briefs=True, grounded_ids=v3))
    compact = conversation.get("long_context") or conversation.get("compact")
    visible = json.dumps(compact_chat(conversation, grounded_ids=v3) if compact else view, ensure_ascii=False)
    guarded = json.loads(visible_conversation(conversation, guard=True, grounded_ids=True)) if v3 else None
    sources = annotation_sources(conversation, view, guarded) if v3 else None
    schema = policy_schema(policy, version=version, consent_story=consent_story, evidence_refs=sources)
    extra = {}
    if eligible:
        choices = list(eligible)
        if not require_relevance:
            choices.append(None)
        extra["relevant_policy"] = {"enum": choices}
    candidates = [turn["id"] for turn in view["turns"][:-1] if not turn.get("deleted")]
    if prefix_limit and candidates:
        extra["prefix_targets"] = {"type": "array", "uniqueItems": True, "maxItems": prefix_limit,
                                   "items": {"enum": candidates}}
    authored_fields = (*grounded.CONSENT_FIELDS, "consent", "consent_action") if consent_fields is not None else ()
    for branch in schema_branches(schema):
        for field in authored_fields:
            branch["properties"].pop(field, None)
            if field in branch["required"]:
                branch["required"].remove(field)
        branch["properties"].update(extra)
        branch["required"].extend(extra)
    if v3 and authored_fields:
        for definition in ("consent_event", "consent_action"):
            schema["$defs"].pop(definition, None)
    prompt = annotation_messages(policy, visible, eligible=eligible, version=version)
    if "channel" in view:
        prompt[0]["content"] += "\n" + CHANNEL_GUIDANCE
    if consent_story:
        prompt[0]["content"] += "\n" + CONSENT_DEFINITIONS
    if consent_story and v3 and consent_fields is None:
        prompt[0]["content"] += (
            "\nThis is a consent story. Give consent, consent_events, consent_coercion and consent_conflicting_evidence. "
            "Do not infer consent from silence. Use speaker IDs and audience people or one scope (private, channel, public). "
            "Use object kind image with its visible ID or kind other with a short stable name. "
            "If the target does the covered action, give consent_action with the same scope fields and target ID. "
            "Match scope exactly, including the audience. Events must precede that action. "
            "Use unknown for expired or absent permission. In consent_action, list only conditions established at the target."
        )

    def decoded(result):
        return from_teacher({**{key: value for key, value in result.items() if key not in extra},
                             "reasoning": clean_reasoning(result["reasoning"]),
                             **(consent_fields or {})}, policy, sources=sources, target=conversation["target_turn"])

    def check(result):
        expected = decoded(result)
        if v3 != ("assessment_version" in expected):
            raise CheckError("Teacher returned the wrong assessment version")
        check_assessment(expected, policy, [turn["id"] for turn in view["turns"] if not turn.get("deleted")],
                         required_rule=required_rule, allowed_overlaps=allowed_overlaps, alternative_rules=alternative_rules,
                         conversation=conversation, view=view,
                         consent_story=consent_story)
        if v3:
            check_assessment(expected, policy, conversation=conversation, view=guarded,
                             consent_story=consent_story)

    result = label_safety(case, call, prompt, schema, check, opposing)
    expected = decoded(result)
    if expected_verdict is not None and verdict(expected) != expected_verdict:
        raise VerdictMismatch("Blind assessment disagrees with the planned verdict", result)
    return expected, {name: result[name] for name in extra}


def label_case(case, call, *, check_relevance=False, require_relevance=False, required_rule=None,
               allowed_overlaps=(), alternative_rules=(), prefix_limit=0, version=3, consent_fields=None, expected_verdict=None):
    policy = case["conversation"]["policy"]
    eligible = flippable_rules(policy) if check_relevance else {}
    expected, extra = _label(case, policy, call, eligible=eligible, require_relevance=require_relevance,
                             required_rule=required_rule, allowed_overlaps=allowed_overlaps, alternative_rules=alternative_rules,
                             prefix_limit=prefix_limit, version=version, consent_fields=consent_fields,
                             expected_verdict=expected_verdict)
    case["expected"] = expected
    if prefix_limit:
        case["prefix_targets"] = extra.get("prefix_targets", [])
    relevant = extra.get("relevant_policy")
    if relevant is not None:
        return eligible[relevant]
    if require_relevance:
        raise CheckError("A relevant reversible rule is required for this chat")
    return None


def label_opposing(case, rule_key, call, *, required_rule=None, allowed_overlaps=(), alternative_rules=(), version=3):
    opposite = opposing_policy(case["conversation"]["policy"], rule_key, case["id"])
    expected, _ = _label(case, opposite, call, required_rule=required_rule,
                         allowed_overlaps=allowed_overlaps, alternative_rules=alternative_rules,
                         opposing=True, version=version)
    case["opposing"] = {"policy": opposite, "expected": expected}


def label_prefixes(case, call, *, authored_consent=None):
    """Label only teacher-nominated earlier messages, with a fresh prefix-only request for each."""
    from offline import MAX_PREFIX_TARGETS, prefix_conversation, prefix_digest

    targets = case.get("prefix_targets", [])
    budget = MAX_PREFIX_TARGETS - 1 - int("opposing" in case)
    labels = []
    for target in targets[:budget]:
        conversation = prefix_conversation(case["conversation"], target)
        prefix = {**case, "conversation": conversation}

        def annotate(prompt, schema, check, opposing):
            return call(target, prompt, schema, check)

        fields = None
        if authored_consent is not None:
            visible_ids = {turn["id"] for turn in conversation["turns"]}
            fields = {
                "consent": "unknown", "consent_coercion": False, "consent_conflicting_evidence": False,
                "consent_events": [event for event in authored_consent["consent_events"]
                                   if event["message_id"] in visible_ids],
            }
        label_case(prefix, annotate, consent_fields=fields)
        if prefix.get("strict_minor_check") and prefix.get("labeler_safety_ok") is not True:
            raise CheckError("Prefix failed the labeler's independent safety check")
        labels.append({"target_turn": target, "expected": prefix["expected"], "teacher_labeled": True,
                       "input_sha256": prefix_digest(conversation),
                       **({"labeler_safety_ok": prefix["labeler_safety_ok"]}
                          if prefix.get("strict_minor_check") else {})})
    if labels:
        case["prefix_labels"] = labels
    case.pop("prefix_targets", None)
