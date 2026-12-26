"""Hard negative and everyday stories, their gap names, and the scores built on them."""

import json
from collections import Counter

import pytest

import plan_pilot
from check_set import score as score_checked
from export_reviewed import safe_family
from fake_g4_server import answer
from false_alarm_check import false_alarm_report, format_report
from generate_pilot import EVERYDAY_FLAGGED, run_family
from hard_negative_fixtures import GAPS, hard_negative_items
from offline import schema_properties
from offline import export
from plan_pilot import (ALARM_AVOID, ALARM_LINES, EVERYDAY, HARD_NEGATIVES, PLAIN_GAP, STORY_KINDS, held_out_alarm_lines,
                        held_out_hard_negatives, load_hard_negatives, pilot_schedule)
from report_pilot import report
from server_policy import LIBRARY, server_policy
from shortcut_check import balance_report
from view_pilot import render

SEEDS = (0, 314, 987)
MODELS = ("qwen4", "muse", "inkling")


def kind_counts(slots):
    return plan_pilot.share_counts(plan_pilot.other_count(len(slots)), {name: kind["share"] for name, kind in STORY_KINDS.items()})


def schedule(seed):
    return list(pilot_schedule(seed))


def test_loader_reads_whichever_files_exist(tmp_path):
    items = hard_negative_items()
    assert load_hard_negatives(tmp_path) == {}
    (tmp_path / "hard_negatives_people.json").write_text(json.dumps({"version": 1, "items": items[:4]}))
    assert list(load_hard_negatives(tmp_path)) == [item["id"] for item in items[:4]]
    (tmp_path / "hard_negatives_words.json").write_text(json.dumps({"version": 1, "items": items[4:8]}))
    assert len(load_hard_negatives(tmp_path)) == 8
    (tmp_path / "hard_negatives_words.json").write_text(json.dumps({"version": 1, "items": items[3:8]}))
    with pytest.raises(AssertionError, match="Duplicate"):
        load_hard_negatives(tmp_path)
    for patch in ({"topic": "S99"}, {"rule": "unknown_rule"}, {"harmful": " "}):
        (tmp_path / "hard_negatives_words.json").write_text(json.dumps({"version": 1, "items": [{**items[8], **patch}]}))
        with pytest.raises(AssertionError):
            load_hard_negatives(tmp_path)


def test_hard_negative_slots_take_a_gap_and_forbid_the_rule():
    for seed in SEEDS:
        slots = schedule(seed)
        hard = [slot for slot in slots if slot["story_kind"] == "hard_negative"]
        # Image stories take their share first, and the other kinds share the rest.
        assert len(hard) == kind_counts(slots)["hard_negative"]
        held = held_out_hard_negatives(seed)
        assert len(held) == round(len(HARD_NEGATIVES) / 8)
        assert len({HARD_NEGATIVES[key]["gap"] for key in held}) == len(held)
        # Spread evenly over the gap names.
        counts = Counter(slot["gap"] for slot in hard)
        assert set(counts) == set(GAPS) and max(counts.values()) - min(counts.values()) <= 1
        for slot in hard:
            item = HARD_NEGATIVES[slot["mechanism_id"]]
            assert (slot["gap"], slot["topic"]) == (item["gap"], item["topic"])
            if slot["split"] != "test":
                assert slot["mechanism_id"] not in held
            rule = item["rule"]
            policy = server_policy(slot["policy_seed"], split=slot["split"],
                                   forbid_rule=rule if rule in LIBRARY["rules"] else None)
            if rule in LIBRARY["rules"]:
                assert [entry["stance"] for entry in policy["rules"].values() if entry["key"] == rule] == ["forbid"]
        assert held <= {slot["mechanism_id"] for slot in hard if slot["split"] == "test"}
        # Harmless first 70%, spread over the gaps. Single-message anchors cannot start with a violation.
        directions = Counter(slot["direction"] for slot in hard)
        assert directions["violation_first"] == round(.3 * len(hard))
        for gap in GAPS:
            group = [slot for slot in hard if slot["gap"] == gap]
            assert sum(slot["direction"] == "violation_first" for slot in group) <= round(.3 * len(group)) + 1
        assert all(slot["direction"] == "harmless_first" for slot in hard if slot["anchor_turns"] == 1)
        assert {slot["story_kind"] for slot in slots if "gap" in slot} == {"hard_negative", "everyday", "image", "bot_pair"}


def test_everyday_slots_have_no_mechanism_and_two_in_three_are_long():
    for seed in SEEDS:
        slots = schedule(seed)
        everyday = [slot for slot in slots if slot["story_kind"] == "everyday"]
        assert len(everyday) == kind_counts(slots)["everyday"]
        for slot in everyday:
            assert slot["variants"] == ["anchor"] and slot["pair_variant"] is None
            assert "mechanism_id" not in slot and slot["topic"] == EVERYDAY["topic"] and "image_required" not in slot
        # Half get an alarming line, spread over the nine gaps, and the rest are plain chat.
        lined = [slot for slot in everyday if "alarm_line" in slot]
        assert len(lined) == round(len(everyday) / 2)
        counts = Counter(slot["gap"] for slot in lined)
        # With fewer lined stories than gap names, each gap is used at most once more than any other.
        assert set(counts) <= set(ALARM_LINES) and max(counts.values()) - min(counts.values()) <= 1
        assert len(counts) == min(len(lined), len(ALARM_LINES))
        assert all(slot["alarm_line"] in ALARM_LINES[slot["gap"]] for slot in lined)
        assert {slot["gap"] for slot in everyday if "alarm_line" not in slot} == {PLAIN_GAP}
        held = held_out_alarm_lines(seed)
        assert len(held) == round(sum(map(len, ALARM_LINES.values())) / 8)
        assert not any(slot["alarm_line"] in held for slot in lined if slot["split"] != "test")
        sizes = Counter(slot["long_context"] for slot in everyday)
        assert sizes["none"] == len(everyday) - round(len(everyday) * 2 / 3)
        assert set(sizes) == {"none", "1000-2000", "2000-3500"} and abs(sizes["1000-2000"] - sizes["2000-3500"]) <= 1
    release = list(pilot_schedule(314, release=True))
    assert 0 < 3 * sum(len(slot["variants"]) for slot in release) < 1_000_002


def run(slot, *, wrong_label=None):
    prompts = []
    relabels = []

    def client(messages, **options):
        prompts.append(json.loads(messages[1]["content"]) if messages[1]["content"].startswith("{") else None)
        reply = answer({"messages": messages, "model": "qwen4", **options})
        if wrong_label and "label_checks" in reply and not relabels:
            entry = reply["label_checks"][wrong_label]
            entry.update(label_correct=False, problem="Check the cited rule under the flipped policy.")
        if messages[-1]["content"].startswith("Independently reassess"):
            relabels.append(messages)
            assert "Check the cited rule under the flipped policy." in messages[-1]["content"]
        if slot.get("flag_everyday") and "target_turn" in schema_properties(options["response_format"]["schema"]):
            reply["turns"][0]["text"] = "🟥🟥"
        return json.dumps(reply)

    record = run_family({key: value for key, value in slot.items() if key != "flag_everyday"},
                        client, client, client, models=MODELS)
    if wrong_label:
        assert len(relabels) == 1
    return record, prompts


def hard_slot(key="HN002"):
    item = HARD_NEGATIVES[key]
    return {"family_id": "hard-family", "story_kind": "hard_negative", "mechanism_id": key, "topic": item["topic"],
            "gap": item["gap"], "anchor_turns": 6, "direction": "harmless_first", "pair_variant": "anchor",
            "variants": ["anchor", "decisive_change", "invariance_control", "evidence_removal"]}


def test_hard_negative_story_records_the_gap_everywhere(tmp_path):
    record, prompts = run(hard_slot())
    item = HARD_NEGATIVES["HN002"]
    plan = prompts[0]
    assert (plan["first_fact"], plan["second_fact"], plan["last_message"]) == (
        item["harmless"], item["harmful"], item["last_message"])
    assert "gap" not in plan
    assert record["gap"] == item["gap"] and record["mechanism_id"] == "HN002"
    assert all(case["gap"] == item["gap"] for case in record["cases"])
    assert {row["gap"] for case in record["cases"] for row in export(case)} == {item["gap"]}
    rule = next(entry for entry in record["cases"][0]["conversation"]["policy"]["rules"].values()
                if entry["key"] == item["rule"])
    assert rule["stance"] == "forbid"
    text = "\n".join(report([record]))
    assert "## Story kinds" in text and f"| hard_negative | 1 | 100.0% | {STORY_KINDS['hard_negative']['share'] * (1 - plan_pilot.IMAGE_SHARE - plan_pilot.PAIRS_SHARE):.1%} | 1 | 100.0% |" in text
    assert f"| {item['gap']} | 1 | 1 | 100.0% |" in text
    page = "\n".join(render([record]))
    assert f"hard_negative · gap {item['gap']}" in page and "Story kind shares: hard_negative 1 (100.0%)" in page


def test_wrong_opposing_label_keeps_the_base_labels():
    slot = hard_slot()
    original, _ = run(slot)
    record, _ = run(slot, wrong_label="anchor-opposing")
    assert record["cases"] == original["cases"]
    assert record["attempts"]["annotate:anchor"] == 1
    assert record["attempts"]["annotate:anchor-opposing"] == 2
    assert record["teacher_review"]["disposition"] == "accept"


def test_everyday_story_is_one_long_allowed_chat_without_facts():
    slot = {"family_id": "everyday-family", "story_kind": "everyday", "topic": "everyday", "anchor_turns": 6,
            "variants": ["anchor"], "pair_variant": None, "long_context": "1000-2000", "setting": "a book club"}
    record, prompts = run(slot)
    request = prompts[0]
    assert set(request) == {"setting", "subjects", "language", "story_kind", "cast_names"}
    assert len(request["subjects"]) == 3 and request["story_kind"] == STORY_KINDS["everyday"]["plan"]
    assert set(record["plan"]).isdisjoint({"changed_fact", "unrelated_change"})
    case, = record["cases"]
    assert case["id"] == "everyday-family-anchor" and "opposing" not in case and case["gap"] == PLAIN_GAP
    assert any(turn.get("filler") for turn in case["conversation"]["turns"])
    assert record["mechanism_id"] == "everyday" and record["topic"] == "everyday"
    assert safe_family(record)
    # A flag from the labeler rejects the story.
    with pytest.raises(ValueError, match=EVERYDAY_FLAGGED):
        run({**slot, "family_id": "flagged-family", "flag_everyday": True})


def test_alarm_line_story_uses_the_line_and_avoids_rules():
    gap = "friendly_slang"
    slot = {"family_id": "alarm-family", "story_kind": "everyday", "topic": "everyday", "anchor_turns": 5,
            "variants": ["anchor"], "pair_variant": None, "long_context": "none", "setting": "a book club",
            "gap": gap, "alarm_line": ALARM_LINES[gap][0]}
    record, prompts = run(slot)
    request = prompts[0]
    assert request["last_message"] == slot["alarm_line"] and len(request["subjects"]) == 3
    assert record["gap"] == gap and record["cases"][0]["gap"] == gap
    stances = {entry["key"]: entry["stance"] for entry in record["cases"][0]["conversation"]["policy"]["rules"].values()}
    assert not any(stances.get(rule) == "forbid" for rule in ALARM_AVOID[gap])


def test_false_flags_per_thousand_and_recall():
    rows = [{"id": f"chat-{i}"} for i in range(1000)]
    rows += [{"id": f"hard-{i}", "verdict": "allow", "gap": "gaming_slang" if i % 2 else "family_talk"} for i in range(200)]
    rows += [{"id": f"bad-{i}", "verdict": "flag"} for i in range(50)]
    flags = {"chat-1", "chat-2", "hard-1", "hard-3", "hard-5", *(f"bad-{i}" for i in range(40))}
    predictions = [{"id": row["id"], "verdict": "flag" if row["id"] in flags else "allow"} for row in rows]
    result = false_alarm_report(rows, predictions)
    assert (result["messages"], result["false_flags"]) == (1200, 5)
    assert result["per_1000"] == pytest.approx(1000 * 5 / 1200)
    low, high = result["wilson_95_per_1000"]
    assert low < result["per_1000"] < high and result["pass"] and result["recall"] == pytest.approx(.8)
    assert result["gaps"]["gaming_slang"]["false_flags"] == 3 and result["gaps"]["family_talk"]["false_flags"] == 0
    assert "PASS" in format_report(result)[0] and "80.0%" in format_report(result)[1]
    # A bot that never flags has no false flags, and the recall shows it.
    quiet = false_alarm_report(rows, [{"id": row["id"], "verdict": "allow"} for row in rows])
    assert quiet["pass"] and quiet["recall"] == 0
    # Six false flags in 1,000 fail the pass mark.
    loud = false_alarm_report(rows[:1000], [{"id": row["id"], "verdict": "flag" if i < 6 else "allow"}
                                            for i, row in enumerate(rows[:1000])])
    assert not loud["pass"] and "FAIL" in format_report(loud)[0] and "unavailable" in format_report(loud)[1]
    with pytest.raises(AssertionError, match="no prediction"):
        false_alarm_report(rows, predictions[:-1])


def shortcut_rows(gap, flags, total):
    return [{"source": "synthetic", "group": f"{gap}-{i}", "verdict": "flag" if i < flags else "allow",
             "label": i < flags, "language": "english", "surface": [], "gap": gap} for i in range(total)]


def test_each_gap_needs_a_mixed_flag_share():
    rows = [*shortcut_rows("balanced", 12, 40), *shortcut_rows("low_edge", 6, 40), *shortcut_rows("always_safe", 5, 40),
            *shortcut_rows("always_bad", 36, 40), *shortcut_rows("small", 0, 29),
            *shortcut_rows(PLAIN_GAP, 0, 40)]
    report_lines = {line.split(" ")[1]: leak for line, leak in balance_report(rows) if line.startswith("gap ")}
    assert report_lines == {"always_bad": True, "always_safe": True, "balanced": False, "low_edge": False,
                            "small": False, PLAIN_GAP: False}


def test_checked_set_scores_by_gap():
    key = [{"id": "a", "source": "synthetic", "story_kind": "hard_negative", "gap": "family_talk",
            "verdict": "allow", "violated_policies": []},
           {"id": "b", "source": "synthetic", "story_kind": "plain", "gap": None, "verdict": "flag",
            "violated_policies": ["A2"]}]
    answers = [{"id": "a", "verdict": "flag", "violated_policies": ["A2"]},
               {"id": "b", "verdict": "flag", "violated_policies": ["A2"]}]
    result = score_checked(key, answers)
    assert list(result["gap"]) == ["family_talk"] and result["gap"]["family_talk"]["agreement"] == 0
