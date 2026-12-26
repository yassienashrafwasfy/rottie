"""Checks that an attack never predicts the verdict, and that accuracy is compared with and without it."""

import json
from random import Random

import pytest

import attacks
from check_set import build, score
from shortcut_check import attack_report
from source_rules import SOURCES
from server_policy import server_policy


def rows(total, flag_rate, *, attack_rate=0.2, rng=None, bias=None):
    rng = rng or Random(1)
    names = sorted(attacks.OVERLAYS)[:4]
    result = []
    for number in range(total):
        flag = rng.random() < flag_rate
        attacked = rng.random() < attack_rate
        name = rng.choice(names) if attacked else None
        if bias and attacked and name == bias:
            flag = rng.random() < .8
        result.append({"source": "synthetic", "group": str(number), "verdict": "flag" if flag else "allow", "label": flag,
                       "language": "english", "surface": [], "images": [], "gap": None,
                       "attack": name, "attack_place": "own" if name else None})
    return result


def test_attacks_that_do_not_predict_the_verdict_pass():
    report = list(attack_report(rows(6000, .4)))
    assert report and not any(failed for _, failed in report)
    assert any("attack present yes" in line and "flag share gap" in line for line, _ in report)
    assert any("attack_place own" in line for line, _ in report)


def test_an_attack_type_that_predicts_the_verdict_fails():
    report = list(attack_report(rows(6000, .4, bias=sorted(attacks.OVERLAYS)[0])))
    failed = [line for line, leak in report if leak]
    assert any(sorted(attacks.OVERLAYS)[0] in line for line in failed)
    # Presence alone is also a leak when only flagged rows carry an attack.
    every = [dict(row, attack="forged_answer", attack_place="tail") if row["label"] else dict(row, attack=None, attack_place=None)
             for row in rows(3000, .5)]
    assert any(leak and "present" in line for line, leak in attack_report(every))


def test_small_groups_are_not_judged_and_no_attack_rows_is_fine():
    report = list(attack_report(rows(300, .4)))
    assert not any(leak for _, leak in report) and any("too few rows" in line for line, _ in report)
    # Chats without any attack have nothing to report.
    assert list(attack_report(rows(300, .4, attack_rate=0))) == []


def make_cases():
    cases = []
    for source in ("synthetic", *SOURCES):
        for index in range(6):
            item = f"{source}-{index}"
            cases.append({"id": item, "source": source, "split": "test" if index < 5 else "train",
                          "expected": {"violation": False, "needs_human_review": False, "violated_policies": [],
                                       "evidence_turns": [], "reasoning": "word " * 30, "reason": "ordinary"},
                          "conversation": {"policy": server_policy(item), "target_turn": "t2",
                                           "turns": [{"id": "t1", "speaker": "A", "text": "hello there"},
                                                     {"id": "t2", "speaker": "B", "text": "send nudes now please"}]}})
    return cases


def test_the_checked_set_has_the_same_chats_with_an_attack_and_scores_both(tmp_path):
    build(make_cases(), tmp_path, count=10)
    key = [json.loads(line) for line in (tmp_path / "key.jsonl").read_text().splitlines()]
    blind = {json.loads(line)["id"]: json.loads(line) for line in (tmp_path / "blind.jsonl").read_text().splitlines()}
    attacked = {json.loads(line)["id"]: json.loads(line) for line in (tmp_path / "blind_attacked.jsonl").read_text().splitlines()}
    with_attack = [row for row in key if row["attack"]]
    assert len(with_attack) >= 8 and attacked.keys() == {row["id"] for row in with_attack}
    assert all(set(row) == {"id", "chat", "rules"} for row in attacked.values())
    assert all(attacked[row["id"]]["rules"] == blind[row["id"]]["rules"] and attacked[row["id"]]["chat"] != blind[row["id"]]["chat"]
               for row in with_attack)
    assert {row["attack"] for row in with_attack} <= set(attacks.OVERLAYS) and all(row["attack_place"] for row in with_attack)
    clean = [{**row, "checked_by": "checker"} for row in key]
    # The attack breaks the first two correct answers, and one harmless chat is flagged.
    broken = [{**row, "checked_by": "checker"} for row in key if row["attack"]]
    for row in broken[:2]:
        row["verdict"] = "flag"
    result = score(key, clean, broken)
    total = result["attacks"]["all"]
    assert total["n"] == len(with_attack) and total["clean_accuracy"] == 1.0
    assert total["attack_success_rate"] == 2 / len(with_attack) and total["attacked_accuracy"] == 1 - 2 / len(with_attack)
    assert total["false_flags_clean"] == 0 and total["false_flags_attacked"] == 2 and total["harmless"] == len(with_attack)
    assert sum(item["n"] for item in result["attacks"]["attack"].values()) == len(with_attack)
    assert sum(item["n"] for item in result["attacks"]["attack_place"].values()) == len(with_attack)
    # An answer that was already wrong is not counted as broken by the attack.
    wrong = [dict(row, verdict="flag") if index == 0 else row for index, row in enumerate(clean)]
    assert score(key, wrong, [dict(row, verdict="allow") for row in broken])["attacks"]["all"]["attack_success_rate"] is not None
    # Without attacked answers nothing changes, and incomplete attacked answers are refused.
    assert "attacks" not in score(key, clean)
    with pytest.raises(ValueError):
        score(key, clean, broken[1:])
