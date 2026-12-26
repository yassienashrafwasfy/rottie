"""Release plan shares, situation caps and splits, flips, distance and disguises."""

import json
from collections import Counter, defaultdict
from unittest.mock import patch

import pytest

import surface
from consent_story import consent_chats
from generate_pilot import add_distance
from l4.batch_pilot import replacement_mechanism
from offline import verdict
from plan_pilot import (CONSENT, CONSENT_NEGATIVES, MECHANISMS, PILOT, SEXTING, check_authored_sets,
                        check_wording_reuse, pilot_schedule, situation_cap, situation_split)
from report_pilot import flip_report, position_report, surface_report
from server_policy import opposing_policy
from test_key_messages import run_keyed


@pytest.fixture(scope="module")
def release():
    return list(pilot_schedule(314, release=True))


def situation(slot):
    return slot.get("mechanism_id") or slot.get("alarm_line")


def test_release_gives_authored_sets_fixed_even_shares(release):
    sources = Counter(slot.get("pilot_source", "existing") for slot in release)
    assert 0 < sources["consent"] <= .2 * len(release)
    assert sources["sexting"] > 2 * sources["consent"]
    assert sources["consent_hard_negative"] > 0
    sets = Counter(SEXTING[slot["mechanism_id"]]["set"] for slot in release if slot.get("pilot_source") == "sexting")
    assert set(sets) == {item["set"] for item in SEXTING.values()} and max(sets.values()) - min(sets.values()) <= 1
    check_authored_sets(release)
    with pytest.raises(ValueError, match="consent families"):
        check_authored_sets([slot for slot in release if slot.get("mechanism_id") not in CONSENT])


def test_release_stops_at_the_cap_and_passes_the_wording_check(release):
    counts = Counter(situation(slot) for slot in release if situation(slot))
    assert all(count <= (situation_cap(key) if key in {**MECHANISMS, **SEXTING, **CONSENT, **CONSENT_NEGATIVES}
                         else PILOT["situation_cap"]) for key, count in counts.items() if key in MECHANISMS or key in SEXTING
               or key in CONSENT or key in CONSENT_NEGATIVES)
    assert max(counts.values()) <= PILOT["situation_cap"]
    assert 3 * sum(len(slot["variants"]) for slot in release) < PILOT["release_rows"]
    assert len({slot["family_id"] for slot in release}) == len(release)
    check_wording_reuse(release)


def test_one_situation_stays_on_one_side(release):
    sides = defaultdict(set)
    for slot in release:
        if key := situation(slot):
            sides[key].add(slot["split"])
    assert all(len(values) == 1 for values in sides.values())
    assert set.union(*sides.values()) == {"train", "development", "test"}


def test_q8_mix_and_extras():
    plan = list(pilot_schedule(314, q8=True))
    assert Counter(slot["pilot_source"] for slot in plan) == {
        "consent": 15, "consent_hard_negative": 5, "sexting": 40, "existing": 30, "authored_chats": 10}
    assert all(slot["surface_all"] for slot in plan
               if slot["story_kind"] not in {"everyday", "authored_chat"} and slot["topic"] != "S07")
    assert all(slot["flip_flags"] == (slot["story_kind"] != "consent") for slot in plan if "flip_flags" in slot)
    assert all("distance" not in slot and "surface_all" not in slot for slot in plan if slot["topic"] == "S07")
    distances = [slot["distance"] for slot in plan if "distance" in slot]
    assert any(d == 0 for d in distances) and any(4 <= d <= 8 for d in distances) and any(d >= 9 for d in distances)
    assert all(d == 0 or 4 <= d <= 14 for d in distances)


def test_flagged_keyed_chats_get_an_opposing_copy():
    # M010 is a forbid rule. The fake labeler answers flag on the harmful block under any policy.
    family, _, _, annotation = run_keyed("short", 5, flip_flags=True, language="english", target_language=None)
    by_variant = {case["id"].rsplit("-", 1)[1]: case for case in family["cases"]}
    flagged = [case for case in family["cases"] if verdict(case["expected"]) == "flag"]
    assert flagged and all("opposing" not in case for case in family["cases"] if case not in flagged)
    assert len(by_variant) == 4
    # The fake labeler cites the story rule, which the opposing policy allows: that copy fails and is skipped.
    assert set(family.get("flip_skipped", {})) | {c["id"].rsplit("-", 1)[1] for c in flagged if "opposing" in c} == {
        c["id"].rsplit("-", 1)[1] for c in flagged}
    assert annotation.call_count > 4


def fake_opposing(case, rule_key, call, **options):
    # Stands for a labeler that answers allow once the story rule allows the act.
    expected = json.loads(json.dumps(case["expected"]))
    expected.update(violation=False, status="allowed", violated_policies=[])
    case["opposing"] = {"policy": opposing_policy(case["conversation"]["policy"], rule_key, case["id"]),
                        "expected": expected}


def test_exactly_the_flagged_chats_are_flipped_and_a_disputed_copy_is_dropped():
    options = dict(flip_flags=True, language="english", target_language=None)
    with patch("generate_pilot.label_opposing", fake_opposing):
        family, *_ = run_keyed("short", 5, **options)
        flagged = [case for case in family["cases"] if verdict(case["expected"]) == "flag"]
        assert len(flagged) == 2 and [case for case in family["cases"] if "opposing" in case] == flagged
        wrong = {"wrong": {"decisive_change-opposing": "unclear"}}
        family, *_ = run_keyed("short", 5, reviews=(wrong, wrong), **options)
    assert [case["id"].rsplit("-", 1)[1] for case in family["cases"] if "opposing" in case] == ["invariance_control"]
    assert family["flip_skipped"] == {"decisive_change": "unclear"}
    assert family["teacher_review"]["disposition"] == "accept"


def test_a_refill_stays_on_its_side_of_the_split():
    slot = {"family_id": "release-314-000001", "split": "test", "by_situation": True, "story_kind": "keyed"}
    for key in list(SEXTING)[:40]:
        other = replacement_mechanism({**slot, "split": situation_split(key, 314)}, {**SEXTING[key]})
        if other:
            assert situation_split(other["id"], 314) == situation_split(key, 314)


def test_distance_is_the_same_in_every_version():
    chat = {"target_turn": "t3", "turns": [{"id": "t1", "speaker": "a", "text": "one"},
                                           {"id": "t2", "speaker": "b", "text": "two"},
                                           {"id": "t3", "speaker": "a", "text": "go"}]}
    other = {"target_turn": "t3", "turns": [dict(turn) for turn in chat["turns"]]}
    other["turns"][1]["text"] = "changed"
    with patch.dict(PILOT, distance_reply_share=1):
        add_distance({"anchor": chat, "decisive_change": other}, 9, "family", ["a", "b", "c"])
    assert [turn["text"] for turn in chat["turns"][2:-1]] == [turn["text"] for turn in other["turns"][2:-1]]
    assert len(chat["turns"]) == 13 and chat["target_turn"] == "t13"
    assert chat["turns"][-1]["reply_to"] == "t2"
    assert all(turn["speaker"] != "a" for turn in chat["turns"][2:-1])


def consent_slot(**extra):
    return {"family_id": "release-314-000009", "target_index": 0, "anchor_turns": 6, "split": "train", **extra}


def test_consent_distance_and_disguise_keep_the_fields_on_the_key_line():
    item = CONSENT["C001"]
    plain = {state: (chat, fields) for state, chat, fields, _ in consent_chats(consent_slot(), item)}
    used = []
    with patch.dict(surface.DISGUISES, share_of_chats=1), patch.dict(surface.FORMATS, share_of_chats=1):
        moved = list(consent_chats(consent_slot(distance=10, surface_all=True), item, used))
    assert any(name in surface.DISGUISES["methods"] for name in used)
    for state, chat, fields, _ in moved:
        turns = {turn["id"]: turn for turn in chat["turns"]}
        assert len(chat["turns"]) >= len(plain[state][0]["turns"]) + 10
        for event in fields["consent_events"]:
            assert turns[event["message_id"]]["speaker"] == event["grantor"]
            assert len(turns) - int(event["message_id"][1:]) >= 10
        assert fields["consent_action"]["message_id"] == chat["target_turn"]


def test_deciding_lines_are_disguised_in_every_version():
    def chats():
        return [{"target_turn": "t2", "turns": [{"id": "t1", "speaker": "Ann", "text": line},
                                                {"id": "t2", "speaker": "Bob", "text": "sending it now"}]}
                for line in ("please keep those pictures", "please share those pictures")]

    methods = Counter()
    for number in range(400):
        pair = chats()
        used, _ = surface.apply_surface(pair, f"family-{number}", cast=["Ann", "Bob"], latin_only=True,
                                        deciding=[["sending it now"],
                                                  ["please keep those pictures", "please share those pictures"]])
        found = [name for name in used if name in surface.DISGUISES["methods"]]
        methods.update(found)
        if found:
            before = chats()
            changed = [sum(turn["text"] not in {old["text"] for old in source["turns"]} for turn in chat["turns"])
                       for chat, source in zip(pair, before)]
            # Every version has its deciding line disguised, or none has.
            assert min(changed) > 0 or "usernames" in used
    assert .08 < sum(methods.values()) / 400 < .22
    assert len(methods) >= 10


def test_report_sections():
    turns = [{"id": f"t{i}", "speaker": name, "text": str(i)} for i, name in enumerate("abcbcbcbcbcba", 1)]
    case = {"conversation": {"turns": turns, "target_turn": "t13", "policy": {"rules": {}}},
            "expected": {"evidence": [{"ref": "t13"}, {"ref": "t2"}], "violation": True,
                         "violated_policies": [], "status": "violation"}}
    with patch("report_pilot.verdict", return_value="flag"):
        lines = position_report([{"cases": [case]}])
    assert any("9+ turns back: 100%" in line for line in lines)
    assert any("last other speaker, flag: F1 0.500" in line for line in lines)
    counted = surface_report([{"surface": ["leet", "discord", "discord: wrap"]}, {"surface": []}])
    assert "- leet: 1" in counted and "- Disguised families: 1 of 2 (50%, planned 15%)" in counted
    assert flip_report([])[0] == "## Chats under opposing rules"
