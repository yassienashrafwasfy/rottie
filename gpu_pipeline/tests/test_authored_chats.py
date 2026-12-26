"""Hand-written chats go to the labeler only, and are kept only when it agrees blind."""

import json
from collections import Counter

import check_everyday
from export_reviewed import release_rows
from generate_pilot import run_family, save_disputes
from report_pilot import report
from plan_pilot import AUTHORED_CHAT, EVERYDAY_CHATS, pilot_schedule, situation_split
from teacher_fixtures import teacher_answer


def answer_for(case, rule):
    # What a labeler that agrees with the stored label would return.
    target = f"m{len(case['turns'])}"
    flag = case["verdict"] == "flag"
    review = case["verdict"] == "review"
    cited = [{"ref": f"m{index + 1}", "role": "violation" if flag else "context", "fact": "It was said."}
             for index in case["evidence"]]
    return teacher_answer({
        "reasoning": ("The visible chat supports this answer under the server rules that apply to it here. "
                      "I read every message, compared it with each numbered rule and checked who said what to whom."),
        "reason": "This follows from the rules.", "categories": [], "intent": "discuss", "applicable_exceptions": [],
        "violated_policies": [rule] if flag else [], "severity": "medium" if flag else "none",
        "missing_context": [case["missing"]] if review else [], "age_evidence": "unknown", "support_needed": False,
        "evidence": cited, "rule_evidence": [{"rule": rule, "evidence": [target]}] if flag else [],
        "requires_ocr": False, "evidence_sufficiency": "insufficient" if review else "sufficient",
        "allow_basis": "plain" if case["verdict"] == "allow" else None, "violation": None if review else flag,
        "needs_human_review": review, "sexualizes_minor": False,
    })


def label(slot, *, dispute=()):
    item = EVERYDAY_CHATS[slot["mechanism_id"]]
    prompts = []

    def annotate(messages, **options):
        number = len(prompts)
        assert "failed this check" not in messages[-1]["content"], messages[-1]["content"].split("failed this check: ")[1]
        prompts.append(messages)
        stored = item["cases"][number]
        rule = check_everyday.rule_number(stored)
        answer = answer_for(stored, rule)
        if number in dispute:
            answer = answer_for({**stored, "verdict": "allow", "evidence": []}, None)
        return json.dumps(answer)

    def unused(*args, **options):
        raise AssertionError("authored chats skip the writer and the reviewer")

    return run_family(slot, unused, annotate, unused, models=("w", "a", "r")), prompts


def slots():
    return [slot for slot in pilot_schedule(314, release=True) if slot["story_kind"] == AUTHORED_CHAT]


def test_every_item_is_planned_once_and_stays_on_one_side():
    planned = slots()
    assert len(planned) == len(EVERYDAY_CHATS)
    assert sum(len(slot["variants"]) for slot in planned) == sum(len(item["cases"]) for item in EVERYDAY_CHATS.values())
    assert all(slot["split"] == situation_split(slot["mechanism_id"], 314) for slot in planned)
    assert set(Counter(slot["split"] for slot in planned)) == {"train", "development", "test"}
    q8 = [slot for slot in pilot_schedule(314, q8=True) if slot["story_kind"] == AUTHORED_CHAT]
    assert len(q8) == 10 and len({EVERYDAY_CHATS[slot["mechanism_id"]]["group"] for slot in q8}) == 5


def test_an_agreeing_labeler_keeps_every_text_and_the_export_takes_it(tmp_path):
    planned = slots()
    records, calls = [], 0
    for slot in planned:
        record, prompts = label(slot)
        calls += len(prompts)
        for case, stored in zip(record["cases"], EVERYDAY_CHATS[slot["mechanism_id"]]["cases"], strict=True):
            assert [turn["text"] for turn in case["conversation"]["turns"]] == [t["text"] for t in stored["turns"]]
        records.append(record)
    assert calls == sum(len(slot["variants"]) for slot in planned)
    rows = list(release_rows(records, 314, schedule=planned))
    assert len({row["case_id"] for row in rows}) == calls
    assert not any(row.get("config") for row in rows)
    assert "authored_chat" in "\n".join(report(records))


def test_a_disagreement_is_written_to_the_disputes_file_and_dropped(tmp_path):
    slot = next(slot for slot in slots()
                if EVERYDAY_CHATS[slot["mechanism_id"]]["cases"][0]["verdict"] == "flag")
    record, prompts = label(slot, dispute={0})
    assert len(record["cases"]) == len(slot["variants"]) - 1
    # The labeler never sees the stored verdict or rule name fields.
    assert not any('"verdict":' in message["content"] for prompt in prompts for message in prompt[1:])
    save_disputes(tmp_path / "families.jsonl", record)
    entry, = map(json.loads, (tmp_path / "disputed.jsonl").read_text().splitlines())
    assert entry["stored"]["verdict"] == "flag" and entry["labeler"]["verdict"] == "allow"
    assert len(list(release_rows([record], 314, schedule=[slot]))) == len(record["cases"])
