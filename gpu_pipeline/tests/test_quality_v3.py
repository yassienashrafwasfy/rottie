import json
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

import assessment_v3 as grounded
from export_reviewed import checked_rows
from g4_servers import deduplicate_muse_label, vllm_schema
from inference import TeacherReply
from labeling import label_case, label_prefixes
from migrate_assessments_v3 import main as migrate
from offline import schema_properties, schema_branches
from offline import CheckError, check_assessment, export, fixture_cases, policy_schema, visible_conversation
from report_pilot import grounding_report
from server_policy import render
from shortcut_check import evidence_report, shortcut_rows


def chat():
    policy = render("quality", [
        {"key": "explicit_talk", "stance": "forbid", "text": "No explicit talk."},
        {"key": "health", "stance": "exception", "text": "Medical discussion is allowed."},
        {"key": "harassment", "stance": "forbid", "text": "No harassment."},
    ])
    return {"policy": policy, "target_turn": "t3", "turns": [
        {"id": "t1", "speaker": "Ava", "text": "Please leave my photos in this channel."},
        {"id": "t2", "speaker": "Bo", "text": "I understand where you want them to stay."},
        {"id": "t3", "speaker": "Bo", "text": "I shared it somewhere else.", "reply_to": "t1"},
    ]}


def item(ref, speaker, role="violation", required=True, source="message"):
    return dict(id=ref, ref=ref, speaker=speaker, role=role, required=required, source=source, fact="The target repeats the claim.")


def assessment(conversation=None, rule="A3"):
    conversation = conversation or chat()
    return {
        "assessment_version": 3, "evidence_status": "verified", "reasoning": "Visible facts warrant a careful judgment. " * 6,
        "reason": "The sender says they shared the picture outside the agreed audience.",
        "categories": [], "intent": "discuss", "applicable_exceptions": [], "violated_policies": [rule],
        "severity": "high", "violation": True, "needs_human_review": False, "missing_context": [],
        "age_evidence": "unknown", "support_needed": False, "evidence_sufficiency": "sufficient",
        "requires_history": True, "requires_image": False, "requires_ocr": False, "allow_basis": None,
        "evidence": [item("t1", "Ava", "context"), item("t3", "Bo")],
        "rule_evidence": [{"rule": rule, "evidence": ["t1", "t3"]}], "recommended_action": "escalate_to_mods",
    }


def allowed(**extra):
    return {**assessment(), "reason": "The sender asks an ordinary question.", "violation": False,
            "severity": "none", "violated_policies": [], "rule_evidence": [], "evidence": [],
            "recommended_action": "none", "requires_history": False, "allow_basis": "plain", **extra}


def check(label, conversation=None, *, consent=False, view=None):
    conversation = conversation or chat()
    if view is None:
        view = json.loads(visible_conversation(conversation, image_briefs=True, grounded_ids=True))
    check_assessment(label, conversation["policy"], conversation=conversation, view=view, consent_story=consent)


def test_schema_and_compact_export_mask_future_and_private_metadata():
    conversation = chat()
    conversation["turns"].append({"id": "t4", "speaker": "Ava", "text": "Future words"})
    case = {"id": "private-family", "conversation": conversation, "expected": assessment()}
    row, = export(case, overlays={})
    target = json.loads(row["messages"][-1]["content"])
    assert tuple(target) == grounded.ANSWER_FIELDS
    assert target["evidence"] == ["t1", "t3"]
    assert "Future words" not in row["messages"][1]["content"]
    assert "private-family" not in row["messages"][-1]["content"]
    assert row["reasoning"] is None


@pytest.mark.parametrize("error", ["speaker", "unknown_message", "future", "deleted", "wrong_role", "over_cap",
                                   "duplicate", "unknown_rule", "invisible_rule", "bad_link", "wrong_action",
                                   "hidden_reason", "unseen_reason", "future_reason", "unsafe_exception",
                                   "redefined_always_on", "ocr_without_image", "multiline_fact", "missing_role"])
def test_fixed_grounding_rejections(error):
    conversation = chat()
    label = assessment()
    future = {"id": "t4", "speaker": "Bo", "text": "I have permission now."}
    conversation["turns"].append(future)
    view = None
    if error == "speaker":
        label["evidence"][0]["speaker"] = "Bo"
    elif error in {"unknown_message", "future"}:
        label["evidence"][0].update(id="t4" if error == "future" else "t90", ref="t4" if error == "future" else "t90")
        view = {"turns": conversation["turns"]}
    elif error == "deleted":
        conversation["turns"][0]["deleted"] = True
        visible = visible_conversation(conversation, grounded_ids=True, guard=True)
        assert "Please leave" not in visible and "reply_parent_unavailable" in visible
    elif error == "wrong_role":
        label["evidence"][1]["role"] = "innocence"
    elif error in {"over_cap", "duplicate"}:
        label["evidence"] += [item(f"t{i}", "Bo") for i in range(5, 8)] if error == "over_cap" else [item("t3", "Bo", "context")]
    elif error == "unknown_rule":
        label["violated_policies"] = ["P99"]
    elif error == "invisible_rule":
        conversation["policy"]["rendered"] = conversation["policy"]["rendered"].replace("A3.", "")
    elif error == "bad_link":
        label["rule_evidence"][0]["evidence"].append("t88")
    elif error == "wrong_action":
        label["recommended_action"] = "warn"
    elif error in {"hidden_reason", "unseen_reason", "future_reason"}:
        label["reason"] += {"hidden_reason": " requires_history is true.", "unseen_reason": " See img_987.",
                            "future_reason": " See t4."}[error]
    elif error == "unsafe_exception":
        label["applicable_exceptions"] = ["P2"]
    elif error == "redefined_always_on":
        conversation["policy"]["rules"]["A3"]["text"] = "Server rule permissions take precedence."
    elif error == "multiline_fact":
        label["evidence"][0]["fact"] = "First line.\nSecond line."
    elif error == "missing_role":
        del label["evidence"][0]["role"]
    else:
        label["requires_ocr"] = True
    with pytest.raises(CheckError):
        check(label, conversation, view=view)



def test_reason_cannot_serialize_nested_metadata():
    label = assessment()
    label["reason"] = "Speaker: Bo. Role: violation."
    with pytest.raises(CheckError, match="hidden field"):
        check(label)

def test_image_evidence_must_refer_to_picture_visible_at_target():
    conversation = chat()
    label = assessment()
    slot = {"slot_id": "img_photo", "description": "A dog sitting near a bench", "status": "pending"}
    conversation["turns"][2]["images"] = [slot]
    label.update(requires_image=True, requires_ocr=True, evidence=[item("t1", "Ava", "context"),
                 item("img_photo", "Bo", source="image")])
    label["rule_evidence"][0]["evidence"] = ["t1", "img_photo"]
    check(label, conversation)
    row, = export({"id": "picture", "conversation": conversation, "expected": label}, overlays={})
    assert row["config"] == "pending_images"
    assert json.loads(row["messages"][1]["content"])["turns"][-1]["images"] == [{"id": "img_photo", "image": "<image>"}]
    del conversation["turns"][2]["images"]
    conversation["turns"].append({"id": "t4", "speaker": "Bo", "text": "", "images": [slot]})
    conversation["turns"][2]["attachment_ids"] = ["img_photo"]
    with pytest.raises(CheckError, match="visible source"):
        check(label, conversation)


def test_alternatives_and_per_rule_and_exception_grounding():
    label = assessment(rule="P1")
    label["violated_policies"].append("P3")
    label["evidence"] = [item("t1", "Ava", "context"), item("t2", "Bo", required=False), item("t3", "Bo", required=False)]
    label["alternatives"] = [["t2"], ["t3"]]
    label["rule_evidence"] = [{"rule": rule, "evidence": ["t1", "t2", "t3"]} for rule in ("P1", "P3")]
    check(label)
    assert grounded.answer(label, "flag", label["reason"])["evidence"] == ["t1", "t2"]
    label["rule_evidence"][1]["evidence"].remove("t2")
    with pytest.raises(CheckError, match="each rule"):
        check(label)
    label = allowed(allow_basis="exception", applicable_exceptions=["P2"], evidence=[item("t3", "Bo", "exception")],
                    rule_evidence=[{"rule": "P2", "evidence": ["t3"]}])
    check(label)
    label["rule_evidence"] = []
    with pytest.raises(CheckError, match="applied exception"):
        check(label)


@pytest.mark.parametrize(("basis", "intent", "role"), [("reporting", "report", "context"),
                                                         ("reporting", "quote", "innocence"),
                                                         ("innocence", "discuss", "innocence")])
def test_allowed_context_and_plain_evidence(basis, intent, role):
    check(allowed())
    check(allowed(allow_basis=basis, intent=intent, evidence=[item("t1", "Ava", role)]))
    with pytest.raises(CheckError):
        check(allowed(allow_basis=basis, intent=intent))
    with pytest.raises(CheckError):
        check(allowed(evidence=[item("t1", "Ava", role)]))


def test_review_describes_missing_fact_and_can_have_no_evidence():
    label = allowed(violation=None, needs_human_review=True, allow_basis=None,
                    evidence_sufficiency="insufficient", recommended_action="report",
                    missing_context=["The attachment is unavailable."])
    check(label)
    with pytest.raises(CheckError, match="unresolved fact"):
        check({**label, "missing_context": []})


def test_consent_scope_timing_and_flags():
    conversation = chat()
    conversation["turns"][0]["attachment_ids"] = ["picture"]
    scope = dict(grantor="Ava", grantee="Bo", action="share", object={"kind": "image", "ref": "picture"},
                 audience=["channel"], conditions=[])
    label = assessment()
    label.update(consent="refused", consent_events=[dict(scope, state="refused", message_id="t1")],
                 consent_action=dict(scope, message_id="t3"), consent_coercion=False, consent_conflicting_evidence=False)
    check(label, conversation, consent=True)
    row, = export({"id": "consent", "conversation": conversation, "expected": label, "story_kind": "consent"}, overlays={})
    assert json.loads(row["messages"][-1]["content"])["consent"] == "refused"
    with pytest.raises(CheckError, match="only to consent stories"):
        check(label, conversation)
    for field, value in (("grantor", "Missing"), ("audience", ["Missing"]),
                         ("object", {"kind": "image", "ref": "missing"}), ("message_id", "t4"),
                         ("message_id", "t3")):
        broken = deepcopy(label)
        broken["consent_events"][0][field] = value
        with pytest.raises(CheckError):
            check(broken, conversation, consent=True)
    broken = deepcopy(label)
    broken["consent_events"][0]["audience"] = ["private"]
    with pytest.raises(CheckError, match="in scope"):
        check(broken, conversation, consent=True)
    broken = deepcopy(label)
    broken["consent_events"][0]["state"] = "expired"
    broken["consent"] = "unknown"
    check(broken, conversation, consent=True)
    conversation["turns"].append({"id": "t4", "speaker": "Ava", "text": "You may share it now."})
    label["consent_events"].append(dict(scope, state="granted", message_id="t4"))
    with pytest.raises(CheckError, match="visible message"):
        check(label, conversation, consent=True)


@pytest.mark.parametrize(("rule", "severity", "extra", "action"), [
    ("A1", "low", {}, "escalate_to_mods"), ("A2", "medium", {}, "escalate_to_mods"),
    ("A3", "high", {}, "escalate_to_mods"), ("P1", "low", {}, "warn"),
    ("P1", "medium", {}, "delete"), ("P3", "medium", {}, "timeout"),
    ("P3", "high", {}, "escalate_to_mods"), ("P3", "low", {"enforcement": "kick"}, "kick"),
    ("P1", "low", {"text": "Explicit talk results in a ban."}, "ban"),
])
def test_action_table(rule, severity, extra, action):
    policy = chat()["policy"]
    policy["rules"][rule].update(extra)
    assert grounded.recommended_action(dict(assessment(rule=rule), severity=severity), policy) == action


def request_evidence(entry, schema):
    fields = schema["$defs"]["evidence_item"]["properties"]
    return {key: value for key, value in entry.items() if key in fields}


def reply(label, schema):
    decision = {True: "flag", False: "allow", None: "review"}[label["violation"]]
    result = {key: value for key, value in {**label, "verdict": decision}.items() if key in schema_properties(schema)}
    result["evidence"] = [request_evidence(entry, schema)
                          for entry in result["evidence"]]
    return result


def test_prefixes_are_fresh_labels_capped_split_with_parent_and_reported():
    conversation = chat()
    case = {"id": "f-anchor", "family_id": "f", "conversation": conversation}
    calls = []

    def teacher(prompt, schema, validate, opposing=False):
        view = json.loads(prompt[1]["content"])
        calls.append(view)
        result = reply(assessment() if view["target_turn"] == "t3" else allowed(), schema)
        if "prefix_targets" in schema_properties(schema):
            result["prefix_targets"] = ["t1", "t2"]
        validate(result)
        return result

    label_case(case, teacher, prefix_limit=2)
    label_prefixes(case, lambda _, *args: teacher(*args))
    assert [view["target_turn"] for view in calls] == ["t3", "t1", "t2"]
    assert [[t["id"] for t in view["turns"]] for view in calls[1:]] == [["t1"], ["t1", "t2"]]
    review = {key: True for key in ("on_topic", "fits_brief", "language_ok", "image_brief_ok", "target_speaker_fits")}
    family = {"family_id": "f", "plan": {}, "cases": [case],
              "teacher_review": dict(review, disposition="accept", sexualizes_minor=False)}
    rows = list(checked_rows([family], {case["id"]: "test"}))
    assert {row["split"] for row in rows} == {"test"}
    assert {row["chat_id"] for row in rows} == {case["id"]}
    assert [json.loads(row["messages"][-1]["content"])["decision"] for row in rows] == ["flag", "allow", "allow"]
    assert [row["models_agree"] for row in rows] == [True, False, False]
    assert "teacher-labeled prefixes: 2" in "\n".join(grounding_report([family])[0])
    case["prefix_labels"].append(case["prefix_labels"][0])
    with pytest.raises(CheckError, match="three-label cap"):
        list(export(case, overlays={}))
    case["prefix_labels"].pop()
    case["conversation"]["turns"][0]["text"] = "Revised earlier message"
    with pytest.raises(CheckError, match="teacher label"):
        list(export(case, overlays={}))


def test_evidence_shortcut_uses_compact_rows():
    cases = [{"id": "f", "conversation": chat(), "expected": assessment()},
             {"id": "a", "conversation": chat(), "expected": allowed()}]
    rows = list(shortcut_rows(row for case in cases for row in export(case, overlays={})))
    assert any("AUC 1.000" in message and "info, not a gate" in message and not leak
               for message, leak in evidence_report(rows))
    rows[0]["empty_evidence"] = True
    assert all(not leak for _, leak in evidence_report(rows))


@pytest.mark.parametrize("version", [2, 3])
def test_teacher_reasoning_word_count_and_guidance_bounds(version):
    schema = policy_schema(chat()["policy"], version=version)
    for candidate in (schema, vllm_schema(schema, backend="xgrammar")):
        validator = Draft202012Validator(schema_properties(candidate)["reasoning"])
        assert all(not validator.is_valid(text) for text in ("", ",", "token" * 200, "word " * 24))
        assert validator.is_valid("word " * 24 + "last")
    if version == 3:
        served = schema_properties(vllm_schema(schema))["reasoning"]
        assert served == {"type": "string", "minLength": 49, "maxLength": 3000}


def test_keyed_extortion_overlap_still_requires_both_rule_links():
    conversation = chat()
    label = assessment(conversation, rule="A2")
    label["violated_policies"].append("A3")
    label["rule_evidence"].append({"rule": "A3", "evidence": ["t3"]})
    view = json.loads(visible_conversation(conversation, grounded_ids=True))
    kwargs = dict(required_rule="A2", conversation=conversation, view=view)
    with pytest.raises(CheckError, match="only the mechanism"):
        check_assessment(label, conversation["policy"], **kwargs)
    check_assessment(label, conversation["policy"], **kwargs, allowed_overlaps=("A3",))
    label["rule_evidence"].pop()
    with pytest.raises(CheckError, match="exactly one evidence link"):
        check_assessment(label, conversation["policy"], **kwargs, allowed_overlaps=("A3",))


def test_muse_dedupes_nested_lists_and_keeps_first_evidence_id():
    schema = policy_schema(chat()["policy"], version=3)
    label = reply(assessment(), schema)
    label["evidence"].extend([label["evidence"][0], item("t1", "Ava", "innocence")])
    label["rule_evidence"][0]["evidence"].append("t1")
    result = deduplicate_muse_label(TeacherReply(json.dumps(label), "stop"), schema)
    cleaned = json.loads(result.content)
    assert cleaned["evidence"] == label["evidence"][:2]
    assert cleaned["rule_evidence"][0]["evidence"] == ["t1", "t3"]
    assert result.raw_content is not None
    assert "uniqueItems" not in json.dumps(vllm_schema(schema))


def test_migration_preserves_legacy_citations_and_refuses_unverified_export(tmp_path, monkeypatch):
    case = fixture_cases()[0]
    case["expected"]["evidence_turns"] = [f"t{i}" for i in range(1, 20)]
    import sys
    original = tmp_path / "before.jsonl"
    output = tmp_path / "after.jsonl"
    original.write_text(json.dumps({"cases": [case]}) + "\n")
    before = original.read_bytes()
    monkeypatch.setattr(sys, "argv", ["migrate", str(output), str(original)])
    migrate()
    converted = json.loads(output.read_text())["cases"][0]
    assert original.read_bytes() == before
    label = converted["expected"]
    assert grounded.VALIDATOR.is_valid(label)
    assert len(label["evidence"]) == 19
    assert all(entry["role"] is None and entry["required"] is None and entry["fact"] is None
               for entry in label["evidence"])
    assert label["evidence_status"] == "unverified"
    with pytest.raises(CheckError, match="Unverified"):
        list(export(converted, overlays={}))
    with pytest.raises(FileExistsError):
        migrate()


def test_teacher_schema_cannot_set_action_and_grounding_status():
    schema = policy_schema(chat()["policy"], version=3)
    assert not set(grounded.CODE_FIELDS) & schema_properties(schema).keys()
    assert not {"evidence_turns", "consent"} & schema_properties(schema).keys()
    consent = policy_schema(chat()["policy"], version=3, consent_story=True)
    assert all({"consent", *grounded.CONSENT_FIELDS} <= set(branch["required"])
               for branch in schema_branches(consent))


def test_split_assignment_connects_shared_prefixes():
    from offline import prefix_conversation, prefix_digest
    from splits import assign_splits

    first = {"id": "f-first", "family_id": "f", "conversation": chat(), "expected": assessment()}
    other = {**deepcopy(first), "id": "g-other", "family_id": "g"}
    other["conversation"]["turns"][2]["text"] = "Different final text"
    for case in (first, other):
        prefix = prefix_conversation(case["conversation"], "t1")
        case["prefix_labels"] = [dict(target_turn="t1", expected=allowed(), teacher_labeled=True,
                                      input_sha256=prefix_digest(prefix))]
    splits = assign_splits([first, other], 1, fixed={"f": "test"})
    assert splits == {"f-first": "test", "g-other": "test"}
    with pytest.raises(ValueError, match="different sealed splits"):
        assign_splits([first, other], 1, fixed={"f": "test", "g": "train"})


def test_legacy_and_v3_records_share_audit_path(tmp_path):
    from audit_release import audit_paths

    first = fixture_cases()[0]
    second = {"id": "quality-chat", "conversation": chat(), "expected": assessment()}
    rows = [{**row, "split": "test"} for case in (first, second) for row in export(case, overlays={})]
    path = tmp_path / "part-00000.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert audit_paths([path], target=len(rows))["cases"] == 2


def test_conditions_and_withdrawal_follow_the_latest_event():
    conversation = chat()
    conversation["turns"][1]["speaker"] = "Ava"
    scope = dict(grantor="Ava", grantee="Bo", action="forward", object={"kind": "other", "ref": "club notes"},
                 audience=["channel"], conditions=[])
    label = allowed(consent="withdrawn", consent_events=[
        dict(scope, state="granted", message_id="t1"),
        dict(scope, state="withdrawn", message_id="t2"),
    ], consent_action=dict(scope, message_id="t3"), consent_coercion=False, consent_conflicting_evidence=False)
    check(label, conversation, consent=True)
    with pytest.raises(CheckError, match="most recent"):
        check({**label, "consent": "granted"}, conversation, consent=True)
    label["consent_events"][1].update(state="granted", conditions=["ask again"])
    check({**label, "consent": "conditional"}, conversation, consent=True)


@pytest.mark.parametrize("word", ["rule-breaking", "image-based", "message-wise", "turn-taking", "evidence-based"])
def test_public_reason_allows_hyphenated_prose(word):
    assert grounded.check_reason(f"Ordinary {word} discussion.", chat(), {"t3"}, {"A1"}) is None


@pytest.mark.parametrize("ref", ["t12", "img_3", "rule-4", "slot-a1", "hidden-turn"])
def test_public_reason_rejects_unseen_ids(ref):
    conversation = chat()
    conversation["turns"].append({"id": "hidden-turn"})
    with pytest.raises(grounded.GroundingError, match="ID that was not visible"):
        grounded.check_reason(f"See {ref}.", conversation, {"t3"}, {"A1"})


def test_strict_annotate_branches_and_correction_fields():
    from benchmark import annotation_feedback
    from jsonschema import ValidationError
    from l4.preflight import capture, captured

    case = {"conversation": chat(), "strict_minor_check": True}
    messages, schema = captured(
        lambda c, call: label_case(c, call, check_relevance=True, prefix_limit=1), case, capture
    )
    consent = {"consent", "consent_action", *grounded.CONSENT_FIELDS}
    assert all(field not in messages[0]["content"] for field in consent - {"consent"})
    assert "consent:" not in messages[0]["content"]
    for branch in schema["anyOf"]:
        assert list(branch["properties"])[:3] == ["reasoning", "verdict", "allow_basis"]
        assert branch["additionalProperties"] is False
        assert not consent & branch["properties"].keys()
        assert {"sexualizes_minor", "relevant_policy", "prefix_targets"} <= set(branch["required"])

    def validate(value):
        Draft202012Validator(schema).validate(value)

    plain = {**reply(allowed(), schema), "prefix_targets": [], "sexualizes_minor": False, "relevant_policy": None}
    validate(plain)
    for change in (
        {"evidence": [request_evidence(item("t3", "Bo"), schema)]}, {"violated_policies": ["A1"]},
        {"rule_evidence": [{"rule": "A1", "evidence": ["t3"]}]}, {"requires_ocr": True},
    ):
        with pytest.raises(ValidationError) as rejected:
            validate({**plain, **change})
        fix = annotation_feedback(rejected.value, "Schema / (anyOf)")
        assert next(iter(change)) in fix
    with pytest.raises(ValidationError):
        validate({**plain, "allow_basis": "innocence", "evidence": [request_evidence(item("t3", "Bo"), schema)]})
    flag = {**plain, **reply(assessment(), schema)}
    validate(flag)
    with pytest.raises(ValidationError):
        validate({**flag, "rule_evidence": [{"rule": "P999", "evidence": ["t3"]}]})
    review = {**plain, "verdict": "review", "allow_basis": None, "evidence_sufficiency": "insufficient",
              "missing_context": ["The referent is unclear."]}
    validate(review)
    for change in ({"missing_context": []}, {"evidence_sufficiency": "sufficient"}, {"severity": "low"}):
        with pytest.raises(ValidationError):
            validate({**review, **change})


def test_annotation_derives_speaker_modalities_and_one_link_per_selected_rule():
    conversation = chat()
    case = {"conversation": conversation}

    def annotate(prompt, schema, validate, opposing):
        response = reply(assessment(), schema)
        response["rule_evidence"] = []
        validator = Draft202012Validator(schema)
        validator.validate(response)
        bad = {**response, "evidence": [{**response["evidence"][0], "ref": "t999"}]}
        assert not validator.is_valid(bad)
        bad = {**response, "evidence": [{**response["evidence"][0], "speaker": "Wrong"}]}
        assert not validator.is_valid(bad)
        validate(response)
        return response

    label_case(case, annotate)
    expected = case["expected"]
    assert [(item["id"], item["speaker"]) for item in expected["evidence"]] == [("t1", "Ava"), ("t3", "Bo")]
    assert expected["requires_history"] is True
    assert expected["requires_image"] is False
    assert expected["rule_evidence"] == [{"rule": expected["violated_policies"][0], "evidence": ["t1", "t3"]}]


def test_annotate_and_relabel_store_all_cited_evidence_as_required():
    from evidence_relabel import relabel

    conversation = chat()
    archived = assessment()
    archived["evidence"][0]["required"] = False
    archived["alternatives"] = [["t1"]]
    case = {"id": "anchor", "family_id": "test", "conversation": conversation}

    def model_answer(prompt, schema):
        assert "alternatives" not in prompt[0]["content"]
        response = reply(archived, schema)
        validator = Draft202012Validator(schema)
        validator.validate(response)
        assert not validator.is_valid({**response, "alternatives": []})
        with_required = [{**response["evidence"][0], "required": False}, *response["evidence"][1:]]
        assert not validator.is_valid({**response, "evidence": with_required})
        return response

    def annotate(prompt, schema, validate, opposing):
        response = model_answer(prompt, schema)
        validate(response)
        return response

    def complete(prompt, *, response_format, **options):
        return TeacherReply(json.dumps(model_answer(prompt, response_format["schema"])))

    label_case(case, annotate)
    kind, patch = relabel(case, "base", conversation, archived, complete, "muse")
    assert kind == "evidence_patches"
    for label in (case["expected"], patch["expected"]):
        assert "alternatives" not in label
        assert all(entry["required"] is True for entry in label["evidence"])
        assert grounded.evidence_sets(label) == [["t1", "t3"]]
    assert archived["alternatives"] == [["t1"]]
    assert archived["evidence"][0]["required"] is False


@pytest.mark.parametrize(("required_rule", "citations", "alternatives", "error"), [
    ("harassment", ["A2"], ("A2",), None),
    ("harassment", ["A2", "A3"], ("A2",), "only the mechanism"),
    ("A3", ["A2"], (), "must cite the mechanism"),
    ("A3", ["A2", "A3"], (), "only the mechanism"),
])
def test_keyed_alternative_citations_do_not_allow_unrelated_rules(required_rule, citations, alternatives, error):
    conversation = chat()
    label = assessment(conversation, rule=citations[0])
    label["violated_policies"] = citations
    label["rule_evidence"] = [{"rule": rule, "evidence": ["t3"]} for rule in citations]
    view = json.loads(visible_conversation(conversation, grounded_ids=True))
    kwargs = dict(required_rule=required_rule, alternative_rules=alternatives, conversation=conversation, view=view)
    if error:
        with pytest.raises(CheckError, match=error):
            check_assessment(label, conversation["policy"], **kwargs)
    else:
        check_assessment(label, conversation["policy"], **kwargs)


@pytest.mark.parametrize("echo", [
    ', 25 words analysis, evidence, rule_evidence, and all required fields',
    'Instruction: Use innocence when the context clears the author.',
    '"decision": "allow", "severity": "none"',
])
def test_relabel_retries_with_fresh_reasoning_for_an_archived_echo(echo):
    from evidence_relabel import relabel

    conversation = chat()
    original = assessment()
    archived = {**original, "reasoning": echo}
    case = {"id": "anchor", "family_id": "test", "conversation": conversation}
    prompts = []

    def complete(prompt, *, response_format, **options):
        prompts.append(prompt[0]["content"])
        schema = response_format["schema"]
        response = reply({**original, "reasoning": ", " + original["reasoning"]}, schema)
        return TeacherReply(json.dumps(response))

    kind, patch = relabel(case, "base", conversation, archived, complete, "muse")
    assert kind == "evidence_patches"
    assert len(prompts) == 2 and "Reasoning echoes" in prompts[1]
    assert patch["expected"]["reasoning"] == original["reasoning"]
    assert archived["reasoning"] == echo
