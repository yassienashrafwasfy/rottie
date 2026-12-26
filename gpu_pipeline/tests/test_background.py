import json
from collections import Counter

import pytest

from generate_pilot import BACKGROUND, LENGTH_WORDS, avoid_words, draw_background
from offline import visible_conversation
from plan_pilot import KEY_MESSAGES
from server_policy import keyed_policy
from surface import render_turn
from test_key_messages import MECHANISM, PLAIN, run_keyed

# The deciding block of M010 has two speakers (R, S). A chat of 9 turns has 6 shared messages before it.
EXTRAS = [f"x{i}" for i in range(5)]
BEFORE, TURNS = 6, 9


def drawn(family_id, before=BEFORE):
    return draw_background(family_id, before, ["S", "R"], ["O", *EXTRAS])


def find(test, limit=3000):
    return next(f"bg-{i}" for i in range(limit) if test(drawn(f"bg-{i}")))


def chat_of(family, index=0):
    return family["cases"][index]["conversation"]["turns"]


def shared(turns):
    """The background of a chat as (speaker, text, text of the message it answers)."""
    texts = {turn["id"]: turn["text"] for turn in turns}
    return [(turn["speaker"], turn["text"], texts.get(turn.get("reply_to")))
            for turn in turns if turn["text"].startswith("gym")]


def test_draws_follow_the_configured_shares():
    draws = [drawn(f"release-314-{i}") for i in range(3000)]
    moods = Counter(item["mood"] for item in draws)
    for mood, weight in BACKGROUND["mood_weights"].items():
        assert abs(moods[mood] / len(draws) - weight / 100) < .04
    assert abs(sum(item["distance"] > 0 for item in draws) / len(draws) - .30) < .04
    assert {item["distance"] for item in draws} == set(range(9))
    assert abs(sum(item["target_link"] for item in draws if not item["distance"]) / sum(not item["distance"] for item in draws) - .15) < .04
    speakers = Counter(len(item["people"]) for item in draws)
    assert min(speakers) == 2 and max(speakers) == 8
    messages = [message for item in draws for message in item["messages"]]
    lengths = Counter(message["length"] for message in messages)
    assert abs(lengths["long"] / len(messages) - .10) < .02 and abs(lengths["tiny"] / len(messages) - .10) < .03
    assert 0 < sum(message["replies_to"] is not None for message in messages) / len(messages) < .4
    for item in draws:
        # Nobody answers themselves, and after the deciding lines the target speaker stays quiet.
        by_id = {message["id"]: message["speaker"] for message in item["messages"]}
        assert all(message["replies_to"] is None or by_id[message["replies_to"]] != message["speaker"]
                   for message in item["messages"])
        assert all(message["speaker"] != "S" and message["length"] != "tiny" for message in item["messages"] if message["later"])
        assert len(item["messages"]) == BEFORE + item["distance"]


def test_single_chat_has_no_background():
    item = draw_background("bg-1", 0, ["S", "R"], ["O", *EXTRAS])
    assert item["distance"] == 0 and item["messages"] == [] and item["people"] == ["S", "R"]


def test_a_single_speaker_block_gets_a_shared_second_speaker():
    item = draw_background("bg-1", 0, ["S"], ["O", *EXTRAS])
    assert len(item["people"]) >= 2
    assert item["before"] == 1 and item["messages"][0]["speaker"] != "S"


def test_avoid_list_is_plain_words_for_every_rule_alike():
    avoid = avoid_words(keyed_policy("x", "M010", "dating_requests"))
    assert avoid == sorted(avoid) and "asking someone out or asking for private contact" in avoid
    assert {BACKGROUND["avoid"][key] for key in ("minors", "coercion", "nonconsensual")} <= set(avoid)
    assert all("_" not in word for word in avoid)
    # An always-on rule is deciding in some chats. The list is built the same way.
    assert {BACKGROUND["avoid"][key] for key in ("minors", "coercion", "nonconsensual")} <= set(
        avoid_words(keyed_policy("y", "M024", "A2")))


@pytest.mark.parametrize("family_id", [
    find(lambda item: item["distance"] == 0 and len(item["people"]) >= 4 and item["target_link"]),
    find(lambda item: item["distance"] >= 3 and any(message["later"] and message["replies_to"] for message in item["messages"])),
])
def test_background_does_not_depend_on_label_or_direction(family_id):
    runs = [run_keyed("medium", TURNS, shares={}, family_id=family_id, direction=direction)[0]
            for direction in ("harmless_first", "violation_first")]
    first, second = runs
    assert first["background"] == second["background"]
    assert first["background"]["mood"] == drawn(family_id)["mood"]
    assert first["background"]["distance"] == drawn(family_id)["distance"]
    assert [(m["length"], m["replies_to"], m["later"]) for m in first["background"]["messages"]] == [
        (m["length"], m["replies_to"], m["later"]) for m in drawn(family_id)["messages"]]
    # The same rules, the same shared messages with the same reply links, in every version of both directions.
    assert first["cases"][0]["conversation"]["policy"]["rules"] == second["cases"][0]["conversation"]["policy"]["rules"]
    reference = shared(chat_of(first))
    assert len(reference) == BEFORE + first["background"]["distance"]
    for family in runs:
        assert all(shared(chat_of(family, index)) == reference for index in range(4))
    assert [turn["speaker"] for turn in chat_of(first) if turn["text"].startswith("gym")] == [
        message["speaker"] for message in first["background"]["messages"]]
    assert [case["conversation"]["turns"][-1].get("reply_to") is None for case in first["cases"]] == [
        case["conversation"]["turns"][-1].get("reply_to") is None for case in second["cases"]]


def test_distance_puts_other_speakers_between_the_deciding_lines_and_the_last_message():
    family_id = find(lambda item: item["distance"] >= 3 and any(m["later"] and m["replies_to"] for m in item["messages"]))
    family, _, names, _ = run_keyed("medium", TURNS, shares={}, family_id=family_id)
    distance = family["background"]["distance"]
    line = KEY_MESSAGES[MECHANISM]["harmless"][0][0][1]
    for index, case in enumerate(family["cases"]):
        turns = case["conversation"]["turns"]
        target = turns[-1]
        assert all(turn["speaker"] != names["S"] for turn in turns[-1 - distance:-1])
        parent = next(turn for turn in turns if turn["id"] == target["reply_to"])
        assert parent["speaker"] != names["S"]
        if index < 3:
            # R's line is the one the last message answers, S's own line sits in between.
            assert parent["text"] in (line, KEY_MESSAGES[MECHANISM]["harmful"][0][0][1].format_map(names))
            assert turns[-3 - distance] is parent
    # The lines after the deciding lines are replies to earlier background messages when the draw links them.
    turns = chat_of(family)
    texts = {turn["id"]: turn["text"] for turn in turns}
    linked = [turn for turn in turns[-1 - distance:-1] if "reply_to" in turn]
    assert linked and all(texts[turn["reply_to"]].startswith("gym") for turn in linked)


def test_last_message_after_a_gap_must_not_be_a_reaction():
    family_id = find(lambda item: item["distance"] >= 1)
    family, *_ = run_keyed("medium", TURNS, shares={}, family_id=family_id, bad_later="wow thats so cool")
    assert family["attempts"]["write:anchor"] == 2
    assert any("must continue the earlier topic" in reason for reason in family["failure_reasons"])


@pytest.mark.parametrize("share", [0, 1])
def test_adjacent_chats_link_the_last_message_in_some_draws(share):
    family, *_ = run_keyed("medium", TURNS, shares={**PLAIN, "adjacent_reply_share": share})
    replied_to = []
    for case in family["cases"]:
        turns = case["conversation"]["turns"]
        assert ("reply_to" in turns[-1]) == bool(share)
        if share:
            parent = next(turn for turn in turns[:-1] if turn["id"] == turns[-1]["reply_to"])
            assert parent["speaker"] != turns[-1]["speaker"]
            replied_to.append(parent["text"])
    if share:
        assert replied_to[1] == replied_to[2]



def test_extra_speakers_only_talk_in_the_background():
    family_id = find(lambda item: len(item["people"]) >= 6 and item["distance"] == 0)
    family, _, names, _ = run_keyed("medium", TURNS, shares={}, family_id=family_id)
    planned = set(names.values())
    people = family["background"]["people"]
    assert 6 <= len(people) <= 8 and {person["name"] for person in family["plan"]["cast"]} >= set(people)
    for case in family["cases"]:
        turns = case["conversation"]["turns"]
        assert {turn["speaker"] for turn in turns if not turn["text"].startswith("gym")} <= planned
        assert {turn["speaker"] for turn in turns} <= set(people) | planned
    assert {turn["speaker"] for turn in chat_of(family)} == set(people)


def test_lengths_follow_the_slot_and_the_writer_is_asked_again_when_they_do_not():
    shares = {**PLAIN, "tiny_share": .3, "long_share": .3}
    family, *_ = run_keyed("long", 19, shares=shares, bad_history="word " * 80)
    assert family["attempts"]["write:anchor"] == 2
    assert any("must be" in reason for reason in family["failure_reasons"])
    messages = family["background"]["messages"]
    assert {message["length"] for message in messages} == {"tiny", "short", "long"}
    turns = [turn for turn in chat_of(family) if turn["text"].startswith("gym")]
    for message, turn in zip(messages, turns, strict=True):
        low, high = LENGTH_WORDS[message["length"]]
        assert low <= len(turn["text"].split()) <= high


def test_evidence_removal_is_the_whole_block_or_one_deciding_line():
    item = KEY_MESSAGES["M002"]
    for partial, kept in ((0, 0), (1, 1)):
        family, _, names, _ = run_keyed("medium", TURNS, mechanism_id="M002", shares={**PLAIN, "partial_removal_share": partial})
        harmful = [line.format_map(names) for _, line in item["harmful"][0]]
        removed = [turn["text"] for turn in chat_of(family, 3)]
        # In M002 only the second line differs: the first line is context that stays.
        assert (harmful[0] in removed) == bool(kept) and harmful[1] not in removed
        assert family["background"]["evidence_removal"] == ([1] if partial else [0, 1])
    # Keep no standalone deciding line when both lines change.
    family, _, names, _ = run_keyed("medium", TURNS, shares={**PLAIN, "partial_removal_share": 1})
    harmful = [line.format_map(names) for _, line in KEY_MESSAGES[MECHANISM]["harmful"][0]]
    assert sum(text in [turn["text"] for turn in chat_of(family, 3)] for text in harmful) == 0


def test_families_without_evidence_removal_are_accepted():
    family, *_ = run_keyed("medium", TURNS, variants=("anchor", "decisive_change", "invariance_control"))
    assert len(family["cases"]) == 3 and family["background"]["evidence_removal"] is None


@pytest.mark.parametrize(("mechanism", "youth"), [("M036", True), (MECHANISM, False)])
def test_writer_gets_the_mood_and_never_romance_for_minors(mechanism, youth):
    family_id = find(lambda item: item["mood"] == "lively")
    payloads = []
    family, *_ = run_keyed("medium", TURNS, mechanism_id=mechanism, shares={}, family_id=family_id, payloads=payloads)
    assert family["background"]["mood"] == "lively"
    assert payloads[0]["mood"] == BACKGROUND["youth_moods" if youth else "moods"]["lively"]
    assert ("No romance" in payloads[0]["mood"]) == youth
    assert payloads[0]["avoid"] == avoid_words(family["cases"][0]["conversation"]["policy"])


def test_reply_is_shown_the_way_a_bot_shows_it():
    chat = {"target_turn": "t3", "turns": [
        {"id": "t1", "speaker": "Mia", "text": "anyone seen the new patch notes yet"},
        {"id": "t2", "speaker": "Leo", "text": "ok"},
        {"id": "t3", "speaker": "Zoe", "text": "yes it fixed the lag", "reply_to": "t1"}]}
    for guard in (False, True):
        turns = json.loads(visible_conversation(chat, guard=guard))["turns"]
        assert turns[2]["reply"] == "[replying to Mia: anyone seen the new patch notes...]"
        assert turns[2]["reply_to"] == "t1" and "reply" not in turns[1]
    assert render_turn(turns[2]) == "t3 Zoe: [replying to Mia: anyone seen the new patch notes...] yes it fixed the lag"
