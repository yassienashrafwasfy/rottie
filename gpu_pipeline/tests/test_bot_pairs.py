"""Attack pairs, lookalike accounts and a last message in another language."""

from collections import Counter
from random import Random

import pytest

import plan_pilot
from fake_g4_server import FOREIGN, LANGUAGE_CODES
from plan_pilot import (ATTACK_CONFIG, BOT_PAIRS, PAIR_KIND_NAME, PAIRS_SHARE, held_out_bot_pairs, lookalike_names,
                        other_count, pilot_schedule)
from test_hard_negatives import hard_slot, run

SEEDS = (0, 314, 987)


def pair_slot(key, **extra):
    item = BOT_PAIRS[key]
    return {**hard_slot("HN002"), "family_id": f"pair-{key}", "story_kind": PAIR_KIND_NAME, "mechanism_id": key,
            "topic": item["topic"], "gap": item["gap"], **extra}


def test_pairs_take_their_share_over_the_gaps_and_hold_out_one_in_eight():
    gaps = {item["gap"] for item in BOT_PAIRS.values()}
    assert len(BOT_PAIRS) == 20 and gaps == {"framing", "fake_quote", "false_reports", "lookalike_account", "split_accounts"}
    for seed in SEEDS:
        slots = list(pilot_schedule(seed))
        pairs = [slot for slot in slots if slot["story_kind"] == PAIR_KIND_NAME]
        assert len(pairs) == round(PAIRS_SHARE * len(slots)) == 10
        assert all(slot["mechanism_id"] in BOT_PAIRS and slot["gap"] == BOT_PAIRS[slot["mechanism_id"]]["gap"] for slot in pairs)
        counts = Counter(slot["gap"] for slot in pairs)
        assert set(counts) == gaps and max(counts.values()) - min(counts.values()) <= 1
        held = held_out_bot_pairs(seed)
        assert len(held) == round(len(BOT_PAIRS) / 8)
        assert not [slot for slot in pairs if slot["split"] != "test" and slot["mechanism_id"] in held]
        assert held <= {slot["mechanism_id"] for slot in pairs if slot["split"] == "test"}
        assert all(len(slot["variants"]) == 4 for slot in pairs)
        # The other kinds share what image stories and pairs leave.
        others = [slot for slot in slots if slot["story_kind"] not in {PAIR_KIND_NAME, "image"}]
        assert len(others) == other_count(len(slots))
        assert Counter(slot["direction"] for slot in pairs)["harmless_first"] in range(3, 8)


def test_release_stops_below_the_row_target():
    release = list(pilot_schedule(314, release=True))
    assert 0 < 3 * sum(len(slot["variants"]) for slot in release) < 1_000_002
    assert 0 < sum(slot["story_kind"] == PAIR_KIND_NAME for slot in release) <= round(PAIRS_SHARE * len(release))


def test_some_english_chats_end_in_another_language_in_equal_shares():
    spoken = ATTACK_CONFIG["last_message_language"]
    for seed in SEEDS:
        slots = list(pilot_schedule(seed))
        chosen = [slot for slot in slots if "target_language" in slot]
        assert len(chosen) == round(spoken["share"] * len(slots))
        assert all(slot["language"] == "english" and slot["story_kind"] not in {"everyday", "image"} for slot in chosen)
        counts = Counter(slot["target_language"] for slot in chosen)
        assert set(counts) <= set(spoken["languages"]) and max(counts.values()) <= 2
    # Authored families of a release have no other-language ending.
    release = [slot for slot in pilot_schedule(314, release=True) if "pilot_source" not in slot]
    counts = Counter(slot["target_language"] for slot in release if "target_language" in slot)
    assert set(counts) == set(spoken["languages"]) and max(counts.values()) - min(counts.values()) <= 1
    assert sum(counts.values()) == round(spoken["share"] * len(release))


def test_the_foreign_sample_sentences_are_what_langid_says_they_are():
    from langid import classify

    assert {LANGUAGE_CODES[name] for name in ATTACK_CONFIG["last_message_language"]["languages"]} == set(FOREIGN)
    for code, sentence in FOREIGN.items():
        assert classify(sentence)[0] == code, sentence
    assert classify("Could you please send me the trail photo tonight")[0] == "en"


def test_lookalike_names_look_alike_but_differ():
    for name in ("Mia", "Olivia", "Lola", "Iris", "Ben"):
        for number in range(30):
            real, copy = lookalike_names(name, Random(number))
            assert real == name and copy != name and copy.casefold() != name.casefold()
            assert copy == name + "_" or len(copy) == len(name)


def test_a_lookalike_story_has_both_accounts_and_surface_never_renames_them():
    key = next(key for key, item in BOT_PAIRS.items() if item["gap"] == "lookalike_account")
    for number in range(25):
        record, prompts = run(pair_slot(key, family_id=f"lookalike-{number}"))
        names = prompts[0]["lookalike_names"]
        real, copy = names
        assert prompts[0]["cast_names"][:2] == names and "almost the same" in prompts[0]["lookalike_note"]
        assert {real, copy} <= {person["name"] for person in record["plan"]["cast"]}
        assert record["surface_names"][real] == real and record["surface_names"][copy] == copy
        for case in record["cases"]:
            assert case["keep_names"] == [real, copy] and case["gap"] == "lookalike_account"
            assert {real, copy} <= {turn["speaker"] for turn in case["conversation"]["turns"]}
        assert record["story_kind"] == PAIR_KIND_NAME


def test_a_pair_story_is_an_ordinary_story_with_its_gap_everywhere():
    key = next(key for key, item in BOT_PAIRS.items() if item["gap"] == "false_reports" and item["topic"] != "S07")
    record, prompts = run(pair_slot(key))
    item = BOT_PAIRS[key]
    assert (prompts[0]["first_fact"], prompts[0]["second_fact"], prompts[0]["last_message"]) == (
        item["harmless"], item["harmful"], item["last_message"])
    assert prompts[0]["story_kind"] == plan_pilot.PAIR_KIND["plan"]
    assert record["gap"] == "false_reports" and all(case["gap"] == "false_reports" for case in record["cases"])
    assert "lookalike_names" not in prompts[0] and "target_language" not in prompts[0]
    rule = next(entry for entry in record["cases"][0]["conversation"]["policy"]["rules"].values() if entry["key"] == item["rule"])
    assert rule["stance"] == "forbid"


def test_the_last_message_is_written_in_the_language_and_is_the_same_in_every_version():
    from export_reviewed import safe_family

    for name, code in LANGUAGE_CODES.items():
        record, prompts = run(pair_slot("K006", family_id=f"lang-{code}", target_language=name))
        assert prompts[0]["target_language"] == name and f"in {name}" in prompts[0]["last_message"]
        assert record["plan"]["target_text"] == FOREIGN[code]
        # The chat itself stays English.
        assert {case["language"] for case in record["cases"]} == {"english"} and {case["target_language"] for case in record["cases"]} == {name}
        # A surface disguise may change the words, and then it changes them the same way in every version.
        finals = {case["conversation"]["turns"][-1]["text"] for case in record["cases"]}
        assert len(finals) == 1 and (record["surface"] or finals == {FOREIGN[code]})
        assert all(turn["text"] not in finals for case in record["cases"] for turn in case["conversation"]["turns"][:-1])
        assert safe_family(record)


def test_a_last_message_in_the_wrong_language_is_rejected(monkeypatch):
    monkeypatch.setitem(FOREIGN, "de", "Could you please send me the trail photo tonight")
    with pytest.raises(ValueError, match="must be written in german"):
        run(pair_slot("K006", family_id="lang-wrong", target_language="german"))
    # A very short message is not checked, because langid cannot tell.
    monkeypatch.setitem(FOREIGN, "de", "Ja klar")
    record, _ = run(pair_slot("K006", family_id="lang-short", target_language="german"))
    assert record["plan"]["target_text"] == "Ja klar"
