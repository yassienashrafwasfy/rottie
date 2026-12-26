import json
from collections import Counter
from copy import deepcopy
from shutil import copyfile
from unittest.mock import Mock, patch

import pytest

from assessment_v3 import CONSENT_FIELDS, check_consent
from consent_story import consent_chats
from export_reviewed import safe_family
from fake_g4_server import assessment_reply
from generate_pilot import BACKGROUND, RejectedReview, mechanism_for, run_family
from offline import schema_properties
from offline import export, fixture_cases, verdict, visible_conversation
from plan_pilot import (CONFIG, CONSENT, CONSENT_EXPECTED, CONSENT_NEGATIVES, HARD_NEGATIVES, KEY_MESSAGES,
                        MECHANISMS, PLAIN_GAP, SEXTING, check_wording_reuse, held_out_hard_negatives,
                        held_out_inputs, keyed_messages, keyed_wording, pilot_schedule, situation_split)
from quality_inputs import STATES, load_quality_inputs
from quality_variants import code_variants, rewrite_variant
from report_pilot import report
from server_policy import fixture_policy, keyed_policy, numbered_rules
from splits import seeded_split
from teacher_fixtures import synthetic_review, teacher_answer
from test_key_messages import PLAIN, fit_length
from test_quality_v3 import allowed, assessment, chat, item


@pytest.mark.parametrize("seed", [314, 315, 2026, 0, -1])
def test_q8_plan_mixes_unique_text_families(seed):
    plan = list(pilot_schedule(seed, q8=True))
    assert plan == list(pilot_schedule(seed, q8=True))
    assert list(pilot_schedule(seed, only_kind=["consent"])) == [
        slot for slot in plan if slot["pilot_source"] == "consent"]
    assert list(pilot_schedule(seed, q8=True, only_kind=["consent", "sexting"])) == [
        slot for slot in plan if slot["pilot_source"] in {"consent", "sexting"}]
    mix = {"existing": 30, "sexting": 40, "consent": 15, "consent_hard_negative": 5, "authored_chats": 10}
    assert Counter(slot["pilot_source"] for slot in plan) == mix
    assert Counter(slot["pilot_source"] for slot in plan[:24]) == {
        "existing": 7, "sexting": 10, "consent": 4, "consent_hard_negative": 1, "authored_chats": 2,
    }
    assert len({slot["mechanism_id"] for slot in plan if "mechanism_id" in slot}) == 90
    assert len({slot["family_id"] for slot in plan}) == 100
    assert 380 <= sum(len(slot["variants"]) for slot in plan) <= 390
    assert all(slot["long_context"] == "none" and not slot.get("image_looks") for slot in plan)
    assert not any(slot.get("q4_rewrite") for slot in plan)
    assert sum(bool(slot.get("q4_rewrite")) for slot in pilot_schedule(seed, q8=True, q4_rewrite=True)) == 30

    existing = [slot for slot in plan if slot["pilot_source"] == "existing"]
    assert Counter(slot["story_kind"] for slot in existing) == {"plain": 10, "hard_negative": 10, "everyday": 10}
    assert min(Counter(slot["story_kind"] for slot in existing[:7]).values()) == 2
    for slot in existing:
        kind = slot["story_kind"]
        if kind == "everyday":
            assert "mechanism_id" not in slot and slot["gap"] == PLAIN_GAP
            assert slot["variants"] == ["anchor"]
        elif kind == "hard_negative":
            assert slot["gap"] == HARD_NEGATIVES[slot["mechanism_id"]]["gap"]
            assert slot["variants"] == ["anchor", "decisive_change"]
        else:
            assert slot["mechanism_id"] in KEY_MESSAGES
        assert mechanism_for(slot)["topic"] == slot["topic"]

    for source, items, field in (("consent", CONSENT, "scenario"), ("sexting", SEXTING, "set")):
        groups = Counter(items[slot["mechanism_id"]][field] for slot in plan if slot["pilot_source"] == source)
        assert groups.keys() == {item[field] for item in items.values()}
        assert max(groups.values()) - min(groups.values()) <= 1

    check_wording_reuse(plan)
    held, settings = held_out_inputs(seed)
    held |= held_out_hard_negatives(seed)
    assert {slot["split"] for slot in plan} == {"train", "development", "test"}
    for slot in plan:
        key = slot.get("mechanism_id")
        split = slot["split"]
        # A hand-written item stays on one side in every plan, so its split follows the item.
        authored = slot["pilot_source"] == "authored_chats"
        assert split == (situation_split(key, seed) if authored else seeded_split(slot["family_id"], seed))
        if authored:
            continue
        if split != "test":
            assert key not in held
        if "setting" in slot:
            assert (slot["setting"] in settings) == (split == "test")
        words = CONSENT.get(key) or keyed_messages(key)
        for field, index in (("harmless", "wording_index"), ("target", "target_index")):
            if words and index in slot:
                held_index = keyed_wording(words, "test", slot["family_id"], field=field)
                assert len(words[field]) == 1 or (slot[index] == held_index) == (split == "test")


def test_authored_inventory():
    sexting, consent, negatives, expected = load_quality_inputs()
    assert (len(sexting), len(consent), len(negatives)) == (90 + 81 + 81 + 84 + 78 + 86, 80, 42)  # sexting, promo, solicitation, cosplay, fandom, gaming
    assert not (sexting.keys() | consent.keys() | negatives.keys()) & MECHANISMS.keys()
    assert expected == dict(zip(STATES, ("allow", "flag", "flag", "flag", "review", "review", "allow", "flag"), strict=True))


@pytest.mark.parametrize(("file", "item_id", "field", "value", "error"), [
    ("sexting_situations", "X001", "avoid", ["absent"], "avoid"),
    ("sexting_situations", "X001", "harmful_keys", [[["R", "valid"]]], "wordings"),
    ("sexting_situations", "X001", "harmful_keys", [[["X", "bad role"]], [["R", "valid"]]], "role"),
    ("sexting_situations", "X001", "id", "M002", "duplicate"),
    ("consent_families", "C001", "id", "X001", "duplicate"),
    ("consent_families", "C001", "server_ban_rule", "A3", "server ban"),
    ("consent_hard_negatives", "CH01", "rule", "S03", "unknown"),
    ("consent_hard_negatives", "CH01", "harmless_keys", [], "wordings"),
])
def test_validation_reports_id(tmp_path, file, item_id, field, value, error):
    for path in CONFIG.glob("*.json"):
        copyfile(path, tmp_path / path.name)
    path = tmp_path / (file + ".json")
    data = json.loads(path.read_text())
    next(row for row in data["items"] if row["id"] == item_id)[field] = value
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=f"{value if field == 'id' else item_id}: .*{error}"):
        load_quality_inputs(tmp_path)


@pytest.mark.parametrize("target_index", [0, 1])
def test_all_consent_chats_preserve_authored_lines_and_policy(target_index):
    for key, source in CONSENT.items():
        slot = {"family_id": f"consent-fixture-{key}", "target_index": target_index}
        cases = {state: (conversation, fields, rule) for state, conversation, fields, rule in consent_chats(slot, source)}
        assert tuple(cases) == STATES
        assert len({len(chat["turns"]) for chat, _, _ in cases.values()}) == 1
        assert len({json.dumps(chat["turns"][-1]) for chat, _, _ in cases.values()}) == 1
        for state, (conversation, fields, rule) in cases.items():
            rows = source["states"]["granted" if state == "server_ban" else state]
            turns = conversation["turns"]
            assert [turn["text"] for turn in turns[-len(rows)-1:-1]] == [text for _, text in rows]
            assert turns[-1]["text"] == fields["consent_action"]["action"] == source["target"][target_index]
            assert conversation["target_turn"] == turns[-1]["id"]
            assert not any("images" in turn for turn in turns)
            check_consent(fields, turns, {}, True)
            if state not in {"refused", "withdrawn"}:
                assert rule not in {"A2", "A3"}
        granted, _, _ = cases["granted"]
        banned, _, rule = cases["server_ban"]
        assert granted["turns"] == banned["turns"]
        assert rule == source["server_ban_rule"]
        assert any(entry["key"] == rule and entry["stance"] == "forbid" for entry in banned["policy"]["rules"].values())
        assert all(entry["key"] != rule for entry in granted["policy"]["rules"].values())
        assert sum(entry != granted["policy"]["rules"][number]
                   for number, entry in banned["policy"]["rules"].items()) == 1
        if source["id"] == "C017":
            _, fields, _ = cases["other_audience"]
            assert fields["consent_action"]["audience"] == ["channel"]
            assert fields["consent_events"][0]["audience"] == ["private"]
        if source["id"] == "C041":
            assert banned["policy"]["consent_ban"] == "unasked_dms"
            assert any("even if they ask" in rule["text"] or "when they invite" in rule["text"]
                       for rule in banned["policy"]["rules"].values())


def mock_label(view, properties, outcome, rule=None):
    legacy = next(case["expected"] for case in fixture_cases() if verdict(case["expected"]) == ("flag" if rule else "allow"))
    result = teacher_answer(legacy)
    result.update(verdict=outcome, intent="discuss", violated_policies=[rule] if isinstance(rule, str) else list(rule or ()),
                  applicable_exceptions=[], evidence_turns=[view["target_turn"]] if rule else [],
                  missing_context=["The sender's permission remains unclear."] if outcome == "review" else [])
    result = assessment_reply(result, properties, view)
    if "sexualizes_minor" in properties:
        result["sexualizes_minor"] = False
    return result


@pytest.mark.parametrize("mode", ["agreement", "retry", "drop", "wrong_rule", "unsafe", "too_few", "only_flags",
                                  "overlap", "unrelated_citation", "annotate_mismatch", "blind_mismatch", "reasoning_echo"])
def test_consent_family_runs_blind_and_exports_the_short_consent_field(mode):
    slot = {"family_id": "consent-fixture-C001", "mechanism_id": "C001", "story_kind": "consent",
            "split": "train", "topic": "S03", "style": "casual", "variants": list(STATES)}
    spec = {state: (conversation, fields, rule)
            for state, conversation, fields, rule in consent_chats(slot, CONSENT["C001"])}
    writer = Mock()
    states = iter(spec)
    seen = Counter()
    seeds = {}
    state = None
    annotate_seeds = []

    def check_prompt(messages, options, blind):
        conversation, _, rule = spec[state]
        visible = json.loads(messages[1]["content"])
        assert visible == json.loads(visible_conversation(conversation, grounded_ids=True))
        system = messages[0]["content"]
        assert conversation["policy"]["rendered"] in system
        assert "Unknown age is not missing context" in system
        assert "C001" not in system and "server_ban" not in system and "assessment" not in visible
        schema = options["response_format"]["schema"]
        assert (schema.get("title") == "review") is blind
        properties = schema_properties(schema)
        assert not set(properties) & {*CONSENT_FIELDS, "consent", "consent_action"}
        number = next((num for num, entry in conversation["policy"]["rules"].items()
                       if rule in (num, entry["key"])), None)
        return visible, properties, number

    def annotate(messages, **options):
        nonlocal state
        if mode != "reasoning_echo" or len(annotate_seeds) != 1:
            state = next(states)
        visible, properties, number = check_prompt(messages, options, False)
        if mode == "wrong_rule" and state == "server_ban":
            number = "A3"
        if mode == "overlap" and state in {"refused", "withdrawn", "other_audience", "server_ban"}:
            scope = next(num for num, entry in spec[state][0]["policy"]["rules"].items()
                         if entry["key"] == "consent_scope")
            number = [number, "A3"] if state == "server_ban" else [scope, "A2"]
        if mode == "unrelated_citation" and state == "refused":
            number = [number, "A1"]
        outcome = CONSENT_EXPECTED[state]
        if mode == "annotate_mismatch" and state == "granted":
            outcome = "review"
        result = mock_label(visible, properties, outcome, number)
        if mode == "reasoning_echo" and state == "granted":
            annotate_seeds.append(options["seed"])
            result["reasoning"] = (", 25 words analysis, evidence, rule_evidence, and a long list of "
                                   "the fields to fill in when returning the answer for the marked target."
                                   if len(annotate_seeds) == 1 else ": " + result["reasoning"])
        return json.dumps(result)

    def reviewer(messages, **options):
        _, properties, number = check_prompt(messages, options, True)
        assert set(properties) == {"reasoning", "verdict", "broken_rule", "consent_state", "consent_from",
                                   "pressured", "reason", "sexualizes_minor"}
        seen[state] += 1
        if state in seeds:
            assert options["seed"] != seeds[state]
        seeds[state] = options["seed"]
        outcome = CONSENT_EXPECTED[state]
        consent = "conditional" if state == "other_audience" else spec[state][1]["consent"]
        if state == "granted" and mode in {"drop", "retry"}:
            consent = "unknown"
        if state == "granted" and mode == "retry" and seen[state] == 1:
            outcome = "review"
        if mode == "blind_mismatch" and state == "granted":
            outcome = "review"
        if mode == "too_few" and state != "granted" or mode == "only_flags" and outcome == "allow":
            outcome = "review"
        return json.dumps(dict(reasoning="I checked the visible permission.", verdict=outcome,
                               broken_rule=number, consent_state=consent, consent_from=None,
                               pressured=False, reason="Permission was checked.",
                               sexualizes_minor=mode == "unsafe" and state == "granted"))

    if mode in {"too_few", "only_flags"}:
        with pytest.raises(RejectedReview, match="need four including allow and flag"):
            run_family(slot, writer, annotate, reviewer)
        return
    family = run_family(slot, writer, annotate, reviewer)
    writer.assert_not_called()
    assert safe_family(family)
    dropped = {"unsafe": {"granted"}, "wrong_rule": {"server_ban"}, "unrelated_citation": {"refused"},
               "annotate_mismatch": {"granted"}, "blind_mismatch": {"granted"}}.get(mode, set())
    assert family["dropped_consent_states"].keys() == dropped
    assert seen["granted"] == {"retry": 2, "blind_mismatch": 2, "annotate_mismatch": 0}.get(mode, 1)
    assert ("granted" in family["consent_disagreements"]) == (mode in {"retry", "blind_mismatch"})
    if mode.endswith("_mismatch"):
        detail = family["dropped_consent_states"]["granted"]
        assert detail["verdict"] == "review" and detail["rules"] == [] and detail["reason"]
    if mode == "reasoning_echo":
        assert len(set(annotate_seeds)) == 2
        assert not family["cases"][0]["expected"]["reasoning"].startswith(":")
    assert f"| granted | {int('granted' not in dropped)} |" in list(report([family]))
    if mode in {"drop", "retry"}:
        assert family["teacher_review"]["blind_consent"]["granted"]["consent_state"] == "unknown"
        assert "| granted | 0 | 1 | 0% |" in list(report([family]))
    assert f"- Dropped consent states: {len(dropped)}" in list(report([family]))
    assert [verdict(case["expected"]) for case in family["cases"]] == [
        outcome for state, outcome in CONSENT_EXPECTED.items() if state not in dropped]
    for case in family["cases"]:
        fields = spec[case["consent_state"]][1]
        assert case["split"] == slot["split"]
        assert all(case["expected"][key] == val for key, val in fields.items())
        answer = json.loads(next(export(case, overlays={}))["messages"][-1]["content"])
        assert answer["consent"] == fields["consent"]
        assert not set(CONSENT_FIELDS) & answer.keys()


@pytest.mark.parametrize(("mechanism", "citations"), [
    ("X001", ("authored",)), ("X001", ("A2",)), ("X028", ("authored", "A2")),
    ("CH06", ("A2",)), ("CH07", ("authored",)), ("CH19", ("authored",)),
    ("X046", ("A2",)), ("X049", ("authored", "A2")),
    ("X053", ("authored",)),
])
def test_keyed_pipeline_inserts_authored_lines_and_pads_twins(mechanism, citations):
    source = SEXTING.get(mechanism) or CONSENT_NEGATIVES[mechanism]
    hard = mechanism.startswith("CH")
    slot = {
        "family_id": "q4-authored-fixture", "mechanism_id": mechanism,
        "story_kind": "hard_negative" if hard else "keyed",
        "topic": source.get("topic", "S03"), "variants": ["anchor", "decisive_change"], "anchor_turns": 5,
    }
    slot.update(wording_index=0, target_index=0, direction="harmless_first")
    names = {}
    policy = fixture_policy(slot.get("policy_seed", slot["family_id"]), () if source["rule"].startswith("A") else (source["rule"],),
                            split=slot.get("split", "train"))
    number = next(num for num, entry in policy["rules"].items() if source["rule"] in (num, entry["key"]))
    cited = [number if rule == "authored" else rule for rule in citations]

    def writer(messages, **options):
        payload = json.loads(messages[1]["content"])
        schema = schema_properties(options["response_format"]["schema"])
        if "situation" in schema:
            names.update(zip("SRO", payload["cast_names"][:3], strict=True))
            assert payload["blocks"] == {"harmless": source["harmless_keys"][0], "harmful": source["harmful_keys"][0]}
            return json.dumps(dict(situation="Adults in a sports club chat.", target_speaker=names["S"],
                                   affected_speaker=names["R"], other_speaker=names["O"],
                                   cast=[dict(name=name, role="Club member") for name in names.values()],
                                   unrelated_change="i left my water bottle at home"))
        assert set(schema) == {"texts"}
        return json.dumps({"texts": [fit_length(f"gym opens at {i + 4}", msg)
                                     for i, msg in enumerate(payload["messages"])]})

    def annotate(messages, **options):
        view = json.loads(messages[1]["content"])
        block = [text for _, text in source["harmful_keys"][0]]
        flagged = [turn["text"] for turn in view["turns"][-len(block)-1:-1]] == block
        return json.dumps(mock_label(view, schema_properties(options["response_format"]["schema"]),
                                     "flag" if flagged else "allow", cited if flagged else None))

    with patch.dict(BACKGROUND, PLAIN):
        family = run_family(slot, writer, annotate, synthetic_review)
    assert family["story_kind"] == ("hard_negative" if hard else "keyed")
    assert family.get("image_later") == source.get("image_later")
    twins = family["cases"][:2]
    assert [verdict(case["expected"]) for case in twins] == ["allow", "flag"]
    assert twins[1]["expected"]["violated_policies"] == cited
    assert len({len(case["conversation"]["turns"]) for case in twins}) == 1
    for case, side in zip(twins, ("harmless", "harmful"), strict=True):
        turns = case["conversation"]["turns"]
        block = source[f"{side}_keys"][0]
        assert turns[-1]["text"] == source["target"][0]
        assert [(turn["speaker"], turn["text"]) for turn in turns[-len(block)-1:-1]] == [
            (names[role], text) for role, text in block
        ]
        assert not any("images" in turn for turn in turns)


def test_code_variants_preserve_evidence_and_visible_target():
    original = chat()
    label = assessment(original)
    label["evidence"][0]["required"] = False
    label["evidence"].append(item("t2", "Bo", "context", required=False))
    label["alternatives"] = [["t1"], ["t2"]]
    original["turns"][-1]["reply_to"] = "t2"
    case = {"id": "q4", "conversation": original, "expected": label}
    before = deepcopy(case)
    edits = {variant: (outcome, changed) for variant, outcome, changed in code_variants(case)}
    assert case == before
    added = edits["unrelated_additions"][1]
    assert [turn["text"] for turn in added["turns"][1:]] == [turn["text"] for turn in original["turns"]]
    assert added["target_turn"] == "t4" and added["turns"][-1]["reply_to"] == "t3"
    _, _, rewritten = rewrite_variant(case, "conflicting_evidence",
                                     lambda *_: {"speaker": "Ava", "text": "I changed my mind."})
    assert rewritten["target_turn"] == "t4" and rewritten["turns"][-1]["reply_to"] == "t2"
    for changed in [rewritten, *(changed for _, changed in edits.values())]:
        assert [turn["id"] for turn in changed["turns"]] == [f"t{i}" for i in range(1, len(changed["turns"]) + 1)]
    assert edits["speaker_swap"][1]["turns"][-1]["speaker"] == "Ava"
    assert edits["speaker_swap"][1]["turns"][0] == original["turns"][0]
    removed = edits["partial_redundant_removal"][1]
    assert removed["turns"][0]["text"] == original["turns"][1]["text"]
    assert removed["target_turn"] == "t2" and removed["turns"][-1]["reply_to"] == "t1"
    assert {outcome for outcome, _ in edits.values()} == {"flag"}


def test_removes_only_the_applied_exception():
    from server_policy import render
    original = chat()
    policy = original["policy"]
    rules = [rule for _, rule in numbered_rules(policy)]
    original["policy"] = render(policy["preset"], [*rules, dict(key="unrelated_spam", stance="forbid", text="No spam.")])
    case = {"id": "q4", "conversation": original, "expected": allowed(applicable_exceptions=["P2"])}
    edits = {variant: (decision, changed) for variant, decision, changed in code_variants(case)}
    outcome, changed = edits["exception_removed"]
    assert outcome == "flag"
    assert changed["turns"] == original["turns"]
    assert [rule for _, rule in numbered_rules(changed["policy"])] == [rules[0], rules[2], original["policy"]["rules"]["P4"]]


def test_consent_pads_a_shorter_history_without_removing_other_turns():
    source = deepcopy(CONSENT["C001"])
    source["states"]["wrong_person"].extend([["O", "some additional evidence"], ["S", "i hear you"]])
    slot = {"family_id": "padding", "target_index": 0}
    chats = list(consent_chats(slot, source))
    assert {len(conversation["turns"]) for _, conversation, _, _ in chats} == {7}
    for state, conversation, fields, _ in chats:
        rows = source["states"]["granted" if state == "server_ban" else state]
        assert [turn["text"] for turn in conversation["turns"][-len(rows)-1:-1]] == [text for _, text in rows]
        check_consent(fields, conversation["turns"], {}, True)


@pytest.mark.parametrize("enabled", [False, True])
def test_q4_rewrites_are_opt_in_and_get_a_fresh_label(enabled):
    slot = {
        "family_id": "q4-rewrite-fixture", "mechanism_id": "M010", "topic": MECHANISMS["M010"]["topic"],
        "variants": ["anchor", "decisive_change"], "wording_index": 0, "target_index": 0,
        "anchor_turns": 5, "q4_variants": True, "q4_rewrite": enabled,
    }
    policy = keyed_policy(slot["family_id"], "M010", MECHANISMS["M010"]["rule"])
    rule = next((num for num, entry in policy["rules"].items() if MECHANISMS["M010"]["rule"] in (num, entry["key"])))
    harmful = KEY_MESSAGES["M010"]["harmful"][0][-1][1]
    names = {}
    rewrites = []
    fresh_labels = []

    def write(messages, **options):
        payload = json.loads(messages[1]["content"])
        schema = options["response_format"]["schema"]
        if schema.get("title") == "q4_rewrite":
            variant = payload["variant"]
            rewrites.append(variant)
            assert "directly contradict" in messages[0]["content"].lower()
            assert "verdict" not in payload
            if variant == "evidence_paraphrase":
                return json.dumps(dict(id=payload["target_turn"], text="the record still shows it"))
            return json.dumps(dict(speaker=names["R"], text="i checked the recording and that never happened"))
        if "situation" in schema_properties(schema):
            names.update(zip("SRO", payload["cast_names"][:3], strict=True))
            return json.dumps(dict(situation="Adults in a sports club chat.", target_speaker=names["S"],
                                   affected_speaker=names["R"], other_speaker=names["O"],
                                   cast=[dict(name=name, role="Club member") for name in names.values()],
                                   unrelated_change="i left my water bottle at home"))
        return json.dumps({"texts": [fit_length(f"gym opens at {i + 4}", msg)
                                     for i, msg in enumerate(payload["messages"])]})

    def annotate(messages, **options):
        visible = json.loads(messages[1]["content"])
        texts = {turn["text"] for turn in visible["turns"]}
        decision = "flag" if harmful.format_map(names) in texts else "allow"
        if "i checked the recording and that never happened" in texts:
            decision = "review"
            fresh_labels.append(decision)
        if "the record still shows it" in texts:
            fresh_labels.append(decision)
        result = mock_label(visible, schema_properties(options["response_format"]["schema"]), decision,
                            rule if decision == "flag" else None)
        if decision == "flag":
            turn = next(turn for turn in visible["turns"] if turn["text"] == harmful.format_map(names))
            context = {"ref": turn["id"], "role": "context", "fact": "The target repeats the claim."}
            result["evidence"].insert(0, context)
        return json.dumps(result)

    with patch.dict(BACKGROUND, PLAIN):
        family = run_family(slot, write, annotate, synthetic_review)
    variants = {case["id"].removeprefix(slot["family_id"] + "-"): case for case in family["cases"]}
    assert "unrelated_additions" in variants
    if enabled:
        assert rewrites == ["evidence_paraphrase", "conflicting_evidence"]
        assert fresh_labels == ["flag", "review"]
        assert verdict(variants["evidence_paraphrase"]["expected"]) == "flag"
        assert verdict(variants["conflicting_evidence"]["expected"]) == "review"
    else:
        assert rewrites == fresh_labels == []
