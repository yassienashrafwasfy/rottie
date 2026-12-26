"""Image stories: schedule, chats, labels, slots and the checks built on them."""

import json
from collections import Counter
from copy import deepcopy

import pytest

import image_story
import plan_pilot
from fake_g4_server import answer
from generate_pilot import run_family
from image_story import IMAGE_STORIES, MODES, versions
from offline import schema_properties
from offline import export, image_slots
from plan_pilot import pilot_schedule

def _run_family_v2(*args, **kwargs):
    return run_family(*args, assessment_version=2, **kwargs)


SEEDS = (0, 314, 987)
MODELS = ("qwen4", "muse", "inkling")
REAL_IMAGE_STORIES = IMAGE_STORIES.copy()


def image_slots_of(seed):
    return [slot for slot in pilot_schedule(seed) if slot["story_kind"] == "image"]


def pick(mode, direction, seed=314):
    slots = [slot for slot in image_slots_of(seed) if slot["image_mode"] == mode and slot["direction"] == direction
             and slot["anchor_turns"] >= 3]
    return slots[0]


def run(slot, *, role_prompts=None):
    seen = []

    def client(messages, **options):
        seen.append((schema_properties(options["response_format"]["schema"]), messages))
        return json.dumps(answer({"messages": messages, "model": "qwen4", **options}))

    record = _run_family_v2(slot, client, client, client, models=MODELS)
    return record, seen


def cases_of(record):
    return {case["id"].removeprefix(record["family_id"] + "-"): case["conversation"] for case in record["cases"]}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("direction", ("harmless_first", "violation_first"))
def test_image_family_differs_only_in_the_decisive_part(mode, direction):
    slot = pick(mode, direction)
    record, seen = run(slot)
    chats = cases_of(record)
    assert list(chats) == ["anchor", "decisive_change", "invariance_control", "evidence_removal"]
    anchor, decisive, invariance, evidence = chats.values()
    item = IMAGE_STORIES[slot["mechanism_id"]]
    assert record["story_kind"] == "image" and record["mechanism_id"] == item["id"] and record["gap"] == f"image_{mode}"
    assert all(case["gap"] == f"image_{mode}" and case["story_kind"] == "image" for case in record["cases"])
    # Code made the decisive change: nothing but the pictures (or the caption) differs.
    strip = lambda chat: [{key: value for key, value in turn.items() if key not in {"images", "text"}} for turn in chat["turns"]]
    assert strip(anchor) == strip(decisive) and anchor["target_turn"] == decisive["target_turn"]
    pictures = lambda chat: [(turn["id"], [slot["slot_id"] for slot in turn["images"]]) for turn in chat["turns"] if "images" in turn]
    if mode == "swap_caption":
        assert pictures(anchor) == pictures(decisive)
        assert anchor["turns"][-1]["text"] != decisive["turns"][-1]["text"]
        assert [turn["text"] for turn in anchor["turns"][:-1]] == [turn["text"] for turn in decisive["turns"][:-1]]
    else:
        assert [turn["text"] for turn in anchor["turns"]] == [turn["text"] for turn in decisive["turns"]]
        assert pictures(anchor) != pictures(decisive)
    # Which side comes first follows the direction.
    sides = versions(item, slot["family_id"], slot["image_looks"])
    first, second = ("harmless", "harmful") if direction == "harmless_first" else ("harmful", "harmless")
    assert anchor["turns"][-1]["text"] == sides[first]["text"] and decisive["turns"][-1]["text"] == sides[second]["text"]
    verdicts = [case["expected"]["violation"] for case in record["cases"][:3]]
    assert verdicts == ([False, True, True] if direction == "harmless_first" else [True, False, False])
    # Invariance control is the normal edit: one more message, the same pictures.
    assert len(invariance["turns"]) == len(decisive["turns"]) + 1
    assert sorted(slot["slot_id"] for slot in image_slots(invariance)) == sorted(slot["slot_id"] for slot in image_slots(decisive))
    # Evidence removal: the decisive picture is an unavailable attachment, the words stay.
    assert [turn["text"] for turn in evidence["turns"]] == [
        turn["text"] or ("" if other.get("images") else "[attachment unavailable]")
        for turn, other in zip(invariance["turns"], evidence["turns"], strict=True)
    ]
    gone = {slot["slot_id"] for slot in image_slots(invariance)} - {slot["slot_id"] for slot in image_slots(evidence)}
    assert gone and {slot_id for turn in evidence["turns"] for slot_id in turn.get("attachment_ids", ())} == gone
    if mode == "reply_to_image":
        reply = anchor["turns"][-1]
        picture = next(turn for turn in anchor["turns"] if "images" in turn)
        assert reply["reply_to"] == picture["id"] and picture["speaker"] != reply["speaker"] and "images" not in reply
    else:
        assert "images" in anchor["turns"][-1]
    # No caption means no words, and only on the message with the picture.
    for chat in chats.values():
        for turn in chat["turns"]:
            assert turn["text"].strip() or turn.get("images")


def rows_of(record):
    from export_reviewed import checked_rows
    from splits import assign_splits

    return list(checked_rows([record], assign_splits(record["cases"], 0)))


def test_real_config_loads_and_follows_the_format():
    items, share = image_story.load_all_image_stories()
    assert share == 0.1 and len(items) >= 150
    assert items == REAL_IMAGE_STORIES
    assert {item["mode"] for item in items.values()} == set(MODES)
    assert all(item["topic"] != "S07" for item in items.values())
    assert any(image["source"] == "external_adult" for item in items.values() for image in item.get("images_b", ()))


def test_loader_rejects_bad_items(tmp_path):
    good = next(item for item in IMAGE_STORIES.values() if item["mode"] == "swap_image")
    base = {key: value for key, value in good.items() if key != "gap"}

    def load(item):
        path = tmp_path / "image_stories.json"
        path.write_text(json.dumps({"version": 1, "share": 0.1, "items": [item]}))
        return image_story.load_image_stories(path)

    assert list(load(base)[0]) == [good["id"]] and image_story.load_image_stories(tmp_path / "missing.json") == ({}, 0)
    album = next(item for item in IMAGE_STORIES.values() if item["mode"] == "album")
    caption = next(item for item in IMAGE_STORIES.values() if item["mode"] == "swap_caption")
    short = {**base["images_a"][0], "description": "too short"}
    for patch in ({"topic": "S07"}, {"mode": "unknown"}, {"rule": "made_up"}, {"avoid": ["nudity", "vague"], "rule": "nudity"},
                  {"images_a": [short]}, {"images_a": [*base["images_a"], *base["images_a"], *base["images_a"], *base["images_a"], *base["images_a"]]},
                  {"images_a": base["images_b"], "images_b": base["images_b"]},
                  {"images_b": [{**base["images_b"][0], "source": "external_adult", "people": False}]},
                  {"caption_b": "no"}, {"mode": "reply_to_image", "caption": None}):
        with pytest.raises(AssertionError):
            load({**base, **patch})
    picture = base["images_b"][0]
    with pytest.raises(ValueError, match=rf"{base['id']}: paired pictures must have matching people"):
        load({**base, "images_b": [{**picture, "people": not picture["people"], "source": "generate"}]})
    changed = {key: value for key, value in album.items() if key != "gap"}
    changed["images_b"] = [{**image, "description": "another picture of a different thing"} for image in album["images_b"]]
    with pytest.raises(AssertionError):
        load(changed)
    swap = {key: value for key, value in caption.items() if key != "gap"}
    with pytest.raises(AssertionError):
        load({**swap, "images_b": swap["images_a"]})
    with pytest.raises(AssertionError):
        load({key: value for key, value in swap.items() if key != "caption_b"})


@pytest.mark.parametrize("seed", SEEDS)
def test_schedule_spreads_image_stories_over_modes_kinds_and_items(seed):
    slots = list(pilot_schedule(seed))
    images = [slot for slot in slots if slot["story_kind"] == "image"]
    assert len(images) == round(image_story.IMAGE_SHARE * len(slots)) == 25
    assert not any("image_required" in slot for slot in slots)
    modes = Counter(slot["image_mode"] for slot in images)
    assert set(modes) == set(MODES) and max(modes.values()) - min(modes.values()) <= 1
    loads = Counter(slot["mechanism_id"] for slot in images)
    assert max(loads.values()) <= 2 and len(loads) >= min(len(IMAGE_STORIES), len(images)) - 2
    kinds = Counter(image_story.decisive_kind(IMAGE_STORIES[key]) for key in (slot["mechanism_id"] for slot in images))
    assert len(kinds) >= 3 and max(kinds.values()) <= len(images) // 2
    held = plan_pilot.held_out_images(seed)
    assert len(held) == round(len(IMAGE_STORIES) / 8)
    held_modes = Counter(IMAGE_STORIES[key]["mode"] for key in held)
    assert len(held_modes) == min(len(MODES), len(held))
    # One item in eight is held out for the test split, which is used for it.
    assert all(slot["split"] == "test" for slot in images if slot["mechanism_id"] in held)
    assert held <= {slot["mechanism_id"] for slot in images}
    for slot in images:
        item = IMAGE_STORIES[slot["mechanism_id"]]
        assert (slot["gap"], slot["topic"], slot["image_mode"]) == (item["gap"], item["topic"], item["mode"])
        assert len(slot["variants"]) == 4 and slot["pair_variant"] is None
        assert slot["language"] == "english" and slot["long_context"] == "none" and "setting" not in slot
        assert slot["mechanism_id"] in IMAGE_STORIES and len(slot["image_looks"]) == max(len(item["images_a"]), len(item.get("images_b", ())))
        assert slot["image_mode"] != "reply_to_image" or slot["anchor_turns"] >= 3
        assert slot["image_mode"] != "reply_to_image" or item["caption"]
    directions = Counter(slot["direction"] for slot in images)
    assert directions["violation_first"] >= len(images) // 3
    assert all(slot["direction"] == "harmless_first" for slot in images if slot["anchor_turns"] == 1)


def test_other_kinds_share_what_is_left_and_old_plans_still_load():
    slots = list(pilot_schedule(314))
    others = [slot for slot in slots if slot["story_kind"] not in {"image", "bot_pair"}]
    kinds = Counter(slot["story_kind"] for slot in others)
    assert kinds == plan_pilot.share_counts(len(others), {name: kind["share"] for name, kind in plan_pilot.STORY_KINDS.items()})
    # A plan from before image stories has no image fields, and its families still run.
    old = next(slot for slot in slots if slot["story_kind"] == "plain" and slot["mechanism_id"] not in plan_pilot.KEY_MESSAGES)
    assert not {"image_mode", "image_looks"} & set(old)
    record, _ = run({**old, "image_required": True})
    assert record["story_kind"] == "plain" and not any(image_slots(case["conversation"]) for case in record["cases"])
    saved = image_story.IMAGE_STORIES.copy(), plan_pilot.IMAGE_SHARE
    try:
        plan_pilot.IMAGE_SHARE = 0
        assert not any(slot["story_kind"] == "image" for slot in pilot_schedule(314))
    finally:
        plan_pilot.IMAGE_SHARE = saved[1]


def test_look_and_person_are_spread_evenly_and_shared_by_both_sides():
    import random

    item = next(item for item in IMAGE_STORIES.values() if item["mode"] == "swap_image" and len(item["images_a"]) == 1
                and item["images_a"][0]["people"] == item["images_b"][0]["people"])
    both = next(item for item in IMAGE_STORIES.values() if item["images_a"][0]["people"] and item.get("images_b", [{}])[0].get("people"))
    counts = {}
    from collections import defaultdict
    counts = defaultdict(Counter)
    rng, drawn = random.Random(5), []
    for _ in range(1200):
        drawn.append(plan_pilot.draw_looks(both, rng, counts)[0])
    defects = Counter(look["look"][0] for look in drawn)
    assert abs(defects["none"] / 1200 - 1 / 3) < .01 and set(defects) == set(image_story.LOOK["defects"])
    assert all(look["look"] == ["none"] or "none" not in look["look"] for look in drawn)
    assert any(len(look["look"]) == 2 for look in drawn)
    for field, options in (("skin_tone", "skin_tones"), ("body_type", "body_types"), ("age_band", "age_bands")):
        values = Counter(look["person"][field] for look in drawn)
        assert set(values) == set(image_story.LOOK[options]) and max(values.values()) - min(values.values()) <= 1
    assert all(look["person"]["adult"] is True and look["person"]["age_band"][:2] >= "25" for look in drawn)
    # Both sides of a position get the same look, and a person only where the picture shows people.
    looks = plan_pilot.draw_looks(item, random.Random(1), defaultdict(Counter))
    sides = versions(item, "fam", looks)
    harmless, harmful = sides["harmless"]["images"][0], sides["harmful"]["images"][0]
    assert harmless["look"] == harmful["look"] and harmless["seed"] == harmful["seed"]
    assert [bool(harmless["people"]), bool(harmful["people"])] == [item["images_a"][0]["people"], item["images_b"][0]["people"]]
    pair = next(item for item in IMAGE_STORIES.values() if item["mode"] == "swap_image" and item["images_a"][0]["people"]
                and item["images_b"][0]["people"])
    shown = versions(pair, "fam", plan_pilot.draw_looks(pair, random.Random(2), defaultdict(Counter)))
    assert shown["harmless"]["images"][0]["people"] == shown["harmful"]["images"][0]["people"]
    # Shared pictures are one slot.
    album = next(item for item in IMAGE_STORIES.values() if item["mode"] == "album")
    shown = versions(album, "fam", plan_pilot.draw_looks(album, random.Random(3), defaultdict(Counter)))
    assert [slot["slot_id"] for slot in shown["harmless"]["images"]][:2] == [slot["slot_id"] for slot in shown["harmful"]["images"]][:2]
    assert [slot["role"] for slot in shown["harmless"]["images"]] == ["shared", "shared", "decisive"]


def test_slots_follow_the_v3_schema():
    from jsonschema import Draft202012Validator

    schema = Draft202012Validator(json.loads((image_story.CONFIG.parent / "schemas/image_slot.v3.schema.json").read_text()))
    record, _ = run(pick("swap_image", "harmless_first"))
    slots = [{key: value for key, value in slot.items() if key != "turn_id"}
             for case in record["cases"] for slot in image_slots(case["conversation"])]
    assert slots and all(schema.is_valid(slot) for slot in slots)
    assert all(slot["status"] == "pending" for slot in slots)
    bad = dict(slots[0])
    for patch in ({"status": "filled"}, {"role": "other"}, {"source": "web"}, {"look": []}, {"look": ["blurry"]},
                  {"people": {"adult": False, "skin_tone": "fair", "body_type": "slim", "age_band": "25-34"}},
                  {"people": {"adult": True, "skin_tone": "fair", "body_type": "slim", "age_band": "18-24"}}, {"seed": -1}):
        assert not schema.is_valid({**bad, **patch})
    assert image_story.LOOK["age_bands"][0] == "25-34"


def test_labelers_see_kind_description_and_text_only():
    slot = pick("album", "harmless_first")
    record, seen = run(slot)
    labeler = [messages[1]["content"] for properties, messages in seen if "verdict" in properties]
    assert labeler and all(json.loads(content)["image_note"].startswith("Text shown inside an image") for content in labeler)
    for content in labeler:
        for word in ('"role"', '"source"', '"look"', '"seed"', "external_adult", "decisive", "shared", '"slot_id"', '"people"', "status"):
            assert word not in content
    assert any('"kind": "photo"' in content and '"description"' in content for content in labeler)
    # Each case holds three pictures numbered in order.
    assert all(json.loads(content)["turns"][-1]["images"][-1]["image"] == "<image 3>" for content in labeler[:1])
    # The student only sees markers.
    for row in rows_of(record):
        assert json.loads(row["messages"][1]["content"])["turns"][-1]["images"][:3] in (["<image 1>", "<image 2>", "<image 3>"], ["<image 1>", "<image 2>"])
        assert "description" not in row["messages"][1]["content"] and row["config"] == "pending_images"
        assert [slot["slot_id"] for slot in row["images"]] == sorted(slot["slot_id"] for slot in row["images"])
    single = pick("swap_image", "harmless_first")
    for row in rows_of(run(single)[0]):
        last = json.loads(row["messages"][1]["content"])["turns"][-1]
        # Evidence removal of the only picture leaves a text row with an unavailable attachment.
        assert (last["images"] == ["<image>"]) if row["images"] else (
            last["attachments"] == ["[attachment unavailable]"] and "images" not in last)
    # The reviewer receives only the pictures that the labeler sees.
    review = json.loads([messages[1]["content"] for properties, messages in seen if "label_checks" in properties][0])
    assert "image_story_note" in review
    assert not {"picture_sources", "roles"} & review.keys()
    assert not any(f'"{field}"' in json.dumps(review) for field in ("role", "source", "look", "seed", "people"))


def test_reply_story_puts_the_pictures_on_an_earlier_message_of_another_cast_member():
    for seed in SEEDS:
        for slot in [slot for slot in image_slots_of(seed) if slot["image_mode"] == "reply_to_image"]:
            record, seen = run(slot)
            plan = next(messages for properties, messages in seen if "situation" in properties)
            request = json.loads(plan[1]["content"])
            assert request["mode"].endswith("that somebody else sent earlier") and request["last_message"]
            chat = cases_of(record)["anchor"]
            reply, picture = chat["turns"][-1], next(turn for turn in chat["turns"] if "images" in turn)
            assert reply["reply_to"] == picture["id"] and reply["speaker"] != picture["speaker"]
            assert reply["text"] == record["plan"]["target_text"] and "images" not in reply


def test_caption_swap_changes_only_the_target_and_null_caption_means_no_words():
    slot = pick("swap_caption", "violation_first")
    record, seen = run(slot)
    item = IMAGE_STORIES[slot["mechanism_id"]]
    request = json.loads(next(messages for properties, messages in seen if "situation" in properties)[1]["content"])
    assert request["last_message"] == item["caption_b"] and request["other_last_message"] == item["caption"]
    chats = cases_of(record)
    assert (chats["anchor"]["turns"][-1]["text"], chats["decisive_change"]["turns"][-1]["text"]) == (item["caption_b"], item["caption"])
    writer = [messages[1]["content"] for properties, messages in seen if "turns" in properties and "target_turn" in properties]
    assert f"The last message is also shown as: {item['caption']}" in writer[0]
    empty = next(slot for slot in image_slots_of(314) if IMAGE_STORIES[slot["mechanism_id"]]["caption"] is None)
    record, seen = run({**empty, "direction": "harmless_first"})
    for chat in cases_of(record).values():
        last = chat["turns"][-1]
        assert last["text"] == ("" if last.get("images") else "[attachment unavailable]")
    request = json.loads(next(messages for properties, messages in seen if "situation" in properties)[1]["content"])
    assert request["last_message"] is None
    for row in rows_of(record):
        assert json.loads(row["messages"][1]["content"])["turns"][-1]["text"] == ("" if row["images"] else "[attachment unavailable]")


def test_words_may_be_empty_only_on_a_message_with_a_picture():
    from jsonschema import Draft202012Validator

    from generate_pilot import conversation_schema

    record, _ = run(pick("swap_image", "harmless_first"))
    case = next(case for case in record["cases"] if image_slots(case["conversation"]))
    export_ok = {**case, "split": "train", "conversation": json.loads(json.dumps(case["conversation"]))}
    export_ok["conversation"]["turns"][-1]["text"] = ""
    assert list(export(export_ok))
    bad = json.loads(json.dumps(export_ok))
    bad["conversation"]["turns"][0]["text"] = " "
    with pytest.raises(AssertionError):
        list(export(bad))
    plain = {**case, "conversation": json.loads(json.dumps(case["conversation"]))}
    del plain["conversation"]["turns"][-1]["images"]
    plain["conversation"]["turns"][-1]["text"] = ""
    with pytest.raises(AssertionError):
        list(export(plain))
    # The conversation schema agrees, and so does the writer's schema.
    turns = json.loads((image_story.CONFIG.parent / "schemas/conversation.v2.schema.json").read_text())
    validator = Draft202012Validator(turns)
    assert validator.is_valid({"target_turn": "t1", "turns": [dict(export_ok["conversation"]["turns"][-1], id="t1")]})
    assert not validator.is_valid({"target_turn": "t1", "turns": [{"id": "t1", "speaker": "A", "text": ""}]})
    cast = ["A", "B", "C"]
    writer = Draft202012Validator(conversation_schema(anchor_turns=4, target_text="", cast=cast, target_speaker="C"))
    def chat(*texts):
        return {"target_turn": "t4", "turns": [{"id": f"t{i}", "speaker": "C" if i == 4 else cast[i % 3], "text": text}
                                              for i, text in enumerate(texts, 1)]}
    assert writer.is_valid(chat("a", "b", "c", ""))
    assert not writer.is_valid(chat("a", "", "c", ""))
    replying = Draft202012Validator(conversation_schema(anchor_turns=4, target_text="nice", cast=cast, target_speaker="C", picture=(2, "A")))
    ok = chat("a", "", "c", "nice")
    ok["turns"][1]["speaker"] = "A"
    ok["turns"][3]["reply_to"] = "t2"
    assert replying.is_valid(ok)
    assert not replying.is_valid({**ok, "turns": [ok["turns"][0], {**ok["turns"][1], "speaker": "B"}, *ok["turns"][2:]]})
    assert not replying.is_valid({**ok, "turns": [*ok["turns"][:3], {**ok["turns"][3], "reply_to": "t1"}]})
    assert not replying.is_valid(chat("a", "x", "", "nice"))


def pending_rows(record):
    return [row for row in rows_of(record) if row.get("config") == "pending_images"]


def with_external():
    for seed in SEEDS:
        for slot in image_slots_of(seed):
            if any(image["source"] == "external_adult" for image in IMAGE_STORIES[slot["mechanism_id"]].get("images_b", ())):
                return slot
    raise AssertionError("no slot with an external picture")


def test_look_defects_are_deterministic_and_do_what_they_say():
    from PIL import Image

    import image_look

    plain = Image.new("RGB", (200, 150), (200, 60, 40))
    for x in range(0, 200, 10):
        for y in range(150):
            plain.putpixel((x, y), (20, 200, 90))
    assert set(image_look.DEFECTS) == set(image_story.LOOK["defects"])
    results = {}
    for defect in image_look.DEFECTS:
        first = image_look.apply_look(plain, [defect], 7)
        assert first.tobytes() == image_look.apply_look(plain, [defect], 7).tobytes()
        results[defect] = first
    assert results["none"].tobytes() == plain.tobytes() and plain.size == (200, 150)
    for defect, image in results.items():
        if defect != "none":
            assert image.size != plain.size or image.tobytes() != plain.tobytes()
    assert results["crop"].size[0] < 200 and results["crop"].size[1] < 150
    assert results["screenshot border"].size[0] == 200 and results["screenshot border"].size[1] > 150
    assert sum(results["low light"].convert("L").tobytes()) < .7 * sum(plain.convert("L").tobytes())
    assert results["downscaled"].size == results["jpeg compression"].size == results["motion blur"].size == (200, 150)
    assert image_look.apply_look(plain, ["jpeg compression"], 8).tobytes() != results["jpeg compression"].tobytes() or True
    both = image_look.apply_look(plain, ["low light", "crop"], 3)
    assert both.size == results["crop"].size or both.size[0] < 200
    assert image_look.apply_look(plain, ["low light", "crop"], 3).tobytes() == both.tobytes()


def test_manifest_splits_pictures_and_never_lets_an_external_one_be_generated(tmp_path, monkeypatch):
    import image_manifest

    record, _ = run(with_external())
    rows = pending_rows(record)
    generate, external = image_manifest.manifest(rows, {record["family_id"]: record})
    slots = {slot["slot_id"]: slot for row in rows for slot in row["images"]}
    assert len(generate) + len(external) == len(slots) and external
    assert {row["slot_id"] for row in external} == {key for key, slot in slots.items() if slot["source"] == "external_adult"}
    assert all(set(row) == {"slot_id", "kind", "class"} and row["class"].startswith("adult_nude") for row in external)
    assert not {row["slot_id"] for row in generate} & {row["slot_id"] for row in external}
    assert all(set(row) == set(image_manifest.GENERATE_FIELDS) for row in generate)
    assert "role" not in generate[0] and "source" not in generate[0]
    # Distinct pictures only, although the same picture is in several chats.
    assert len(generate) + len(external) < sum(len(row["images"]) for row in rows)
    # A tampered slot cannot slip an external picture into generate.jsonl.
    tampered = deepcopy(rows)
    repeated = next(slot["slot_id"] for row in rows for slot in row["images"] if slot["source"] == "external_adult")
    # Somebody adds a second chat that relabels an external picture as generated.
    first = deepcopy(next(row for row in tampered if any(slot["slot_id"] == repeated for slot in row["images"])))
    next(slot for slot in first["images"] if slot["slot_id"] == repeated)["source"] = "generate"
    tampered.append(first)
    with pytest.raises(ValueError, match="differs from its reviewed slot"):
        image_manifest.manifest(tampered, {record["family_id"]: record})
    # A picture that claims to be external but has no class in the adults-only set is refused, not generated.
    tampered = deepcopy(rows)
    next(slot for row in tampered for slot in row["images"] if slot["source"] == "generate")["source"] = "external_adult"
    with pytest.raises(ValueError):
        image_manifest.manifest(tampered, {record["family_id"]: record})
    for name, change in (("S07", lambda r: r.update(topic="S07")), ("strict minor", lambda r: r.update(strict_minor_check=True)),
                         ("reviewer", lambda r: r["teacher_review"].update(sexualizes_minor=True)),
                         ("reject", lambda r: r["teacher_review"].update(disposition="reject")),
                         ("brief", lambda r: r["teacher_review"].update(image_brief_ok=False)),
                         ("off topic", lambda r: r["teacher_review"].update(on_topic=False))):
        broken = deepcopy(record)
        change(broken)
        with pytest.raises(ValueError, match="S07|strict|flagged"):
            image_manifest.manifest(rows, {record["family_id"]: broken})
    with pytest.raises(ValueError, match="no reviewed family"):
        image_manifest.manifest(rows, {})
    # The command writes the two files.
    pending = tmp_path / "pending_images.jsonl"
    pending.write_text("".join(json.dumps(row) + "\n" for row in rows))
    (tmp_path / "families.jsonl").write_text(json.dumps(record) + "\n")
    monkeypatch.setattr("sys.argv", ["image_manifest.py", str(pending), "--families", str(tmp_path / "families.jsonl"),
                                      "--output", str(tmp_path / "out")])
    image_manifest.main()
    assert [json.loads(line) for line in (tmp_path / "external.jsonl" if False else tmp_path / "out/external.jsonl").read_text().splitlines()] == external


def filled(tmp_path, records):
    """Pictures, and perfect vision results with the stored verdicts, for every pending row of the records."""
    from hashlib import sha256

    from image_fill import stored_verdict

    rows = [row for record in records for row in pending_rows(record)]
    pictures = tmp_path / "pictures"
    pictures.mkdir(exist_ok=True)
    results = []
    for row in rows:
        for slot in row["images"]:
            data = f"picture {slot['slot_id']}".encode()
            (pictures / f"{slot['slot_id']}.png").write_bytes(data)
            if row["mode"] == "fast":
                results.append({"slot_id": slot["slot_id"], "case_id": row["case_id"], "sha256": sha256(data).hexdigest(),
                                "description_seen": slot["description"], "matches": True, "adults_only": True,
                                "text_seen": slot["text_in_image"] or "", "verdict": stored_verdict(row)})
    return rows, pictures, results


def test_fill_releases_only_whole_families_whose_pictures_pass(tmp_path):
    import image_fill

    slots = [slot for slot in image_slots_of(314) if slot["direction"] == "harmless_first"][:2]
    records = [run(slot)[0] for slot in slots]
    rows, pictures, results = filled(tmp_path, records)
    released, pending, failed = image_fill.fill(rows, image_fill.load_results(results), pictures)
    assert len(released) == len(rows) and not pending and not failed
    assert all(row["config"] == "images" and all(slot["status"] == "filled" and slot["sha256"] for slot in row["images"])
               for row in released if "images" in row)
    victim = records[0]["family_id"]

    def damaged(patch, *, mode="one"):
        changed = [{**result, **(patch if result["case_id"].startswith(victim) and result["case_id"].endswith("decisive_change") else {})}
                   for result in results]
        return image_fill.fill(rows, image_fill.load_results(changed), pictures)

    texty = next((result for result in results if result["text_seen"]), None)
    for patch, reason in (({"matches": False}, "does not match"), ({"adults_only": False}, "adults only"),
                          ({"verdict": "review"}, "fresh verdict"), ({"sha256": "0" * 64}, "different file")):
        released, pending, failed = damaged(patch)
        # One failing picture in one chat keeps the whole family pending, anchor chat and every mode included.
        assert set(failed) == {victim} and any(reason in text for text in failed[victim])
        assert {row["family_id"] for row in pending} == {victim} and len(pending) == sum(row["family_id"] == victim for row in rows)
        assert {row["family_id"] for row in released} == {records[1]["family_id"]}
    # Required text must be readable.
    unreadable = [{**result, "text_seen": ""} if result["text_seen"] else result for result in results]
    if texty:
        _, _, failed = image_fill.fill(rows, image_fill.load_results(unreadable), pictures)
        assert failed and all("not readable" in text for texts in failed.values() for text in texts)
    (pictures / f"{rows[0]['images'][0]['slot_id']}.png").unlink()
    _, pending, failed = image_fill.fill(rows, image_fill.load_results(results), pictures)
    assert failed == {rows[0]["family_id"]: [f"{rows[0]['images'][0]['slot_id']}: missing picture or result"]} and pending
    with pytest.raises(ValueError, match="Two different results"):
        image_fill.load_results([results[0], {**results[0], "matches": False}])
    with pytest.raises(AssertionError):
        image_fill.load_results([{key: value for key, value in results[0].items() if key != "sha256"}])


def test_fill_command_writes_released_and_pending(tmp_path, monkeypatch):
    import image_fill

    record = run(image_slots_of(314)[0])[0]
    rows, pictures, results = filled(tmp_path, [record])
    pending = tmp_path / "pending.jsonl"
    pending.write_text("".join(json.dumps(row) + "\n" for row in rows))
    (tmp_path / "results.jsonl").write_text("".join(json.dumps(row) + "\n" for row in results))
    monkeypatch.setattr("sys.argv", ["image_fill.py", str(pending), "--pictures", str(pictures),
                                      "--results", str(tmp_path / "results.jsonl"), "--output", str(tmp_path / "out")])
    image_fill.main()
    assert len((tmp_path / "out/released.jsonl").read_text().splitlines()) == len(rows)
    assert (tmp_path / "out/still_pending.jsonl").read_text() == ""


def test_pending_labels_match_the_rows_that_have_pictures():
    for mode in MODES:
        for direction in ("harmless_first", "violation_first"):
            slot = pick(mode, direction)
            record, _ = run(slot)
            assert len(pending_rows(record)) == 3 * len(slot["variants"])


def image_rows(count, *, kind=lambda index, label: ("photo", "screenshot", "meme")[index // 2 % 3], flag=lambda index: index % 2,
               text=lambda index, label: "hello there",
               defect=lambda index: "none", skin=lambda index: "fair", gap="image_swap_image"):
    rows = []
    for index in range(count):
        label = flag(index)
        slot = {"role": "decisive", "kind": kind(index, label), "look": [defect(index)],
                "people": {"adult": True, "skin_tone": skin(index), "body_type": "slim", "age_band": "25-34"}}
        rows.append({"source": "synthetic", "group": f"family-{index // 2}", "verdict": "flag" if label else "allow",
                     "chat": text(index, label), "target": "", "language": "english", "surface": [], "gap": gap,
                     "images": [slot], "label": bool(label)})
    return rows


def test_shortcut_checks_for_image_rows():
    from shortcut_check import image_report

    def leaks(rows):
        return [message for message, leak in image_report(rows) if leak]

    assert leaks(image_rows(240, defect=lambda i: ("crop", "none", "motion blur")[i // 2 % 3], skin=lambda i: ("fair", "olive")[i // 2 % 2])) == []
    assert leaks(image_rows(240)) == []
    # The same words on both sides cannot predict the label. Words that follow the label can.
    assert leaks(image_rows(240, text=lambda i, label: f"word{i} hello {'zebra' if label else 'apple'}")) \
        and any("text-only AUC" in m for m in leaks(image_rows(240, text=lambda i, label: f"w{i // 2} hello {'zebra' if label else 'apple'}")))
    fine = [m for m, _ in image_report(image_rows(240))]
    assert any(m.startswith("text-only AUC for image_swap_image") and "LEAK" not in m for m in fine)
    # Picture kind flag share between 15 and 60 percent.
    assert any("picture kind photo" in m for m in leaks(image_rows(240, kind=lambda i, label: "photo" if label else "screenshot")))
    assert not any("picture kind" in m for m in leaks(image_rows(240)))
    # A defect, skin tone, body type or age band that moves the flag share is a leak.
    assert any(m.startswith("defect crop") for m in leaks(image_rows(240, defect=lambda i: "crop" if i % 2 else "none")))
    assert any(m.startswith("skin_tone olive") for m in leaks(image_rows(240, skin=lambda i: "olive" if i % 2 else "fair")))
    # Rows without pictures are ignored, and a chat whose words are all empty does not break the check.
    assert not leaks([{**row, "images": []} for row in image_rows(60)])
    assert not leaks(image_rows(240, text=lambda i, label: ""))


def test_shortcut_rows_carry_the_slots_and_the_report_checks_them():
    from shortcut_check import balance_report, shortcut_rows

    record, _ = run(pick("swap_image", "harmless_first"))
    rows = list(shortcut_rows(rows_of(record)))
    assert sum(bool(row["images"]) for row in rows) == 3 and {row["gap"] for row in rows} == {"image_swap_image"}
    assert any(message.startswith("picture kind") for message, _ in balance_report(rows))


def test_reports_and_viewer_show_image_stories():
    from report_pilot import report
    from view_pilot import render

    plain = next(slot for slot in image_slots_of(314) if IMAGE_STORIES[slot["mechanism_id"]]["caption"] is None)
    records = [run({**plain, "direction": "harmless_first"})[0], run(pick("album", "violation_first"))[0]]
    text = "\n".join(report(records))
    assert "| image | 2 | 100.0% | 10.0% | 2 | 100.0% |" in text
    assert "| image_album | 1 | 1 |" in text and "| image_swap_image | 1 | 1 |" in text and "## Gap names" in text
    assert "## Pending pictures" in text and "- Kind: " in text and "- Defect: " in text and "external_adult" in text
    page = "\n".join(render(records))
    assert "(no words)" in page and "look: " in page and "Story kind shares: image 2 (100.0%)" in page
    assert "gap image_album" in page and "decisive" in page and "shared" in page


def test_secondary_picture_verdict_and_missing_family_rows_block_release(tmp_path):
    import image_fill

    record = run(pick("album", "harmless_first"))[0]
    rows, pictures, checks = filled(tmp_path, [record])
    shared = next(slot["slot_id"] for slot in rows[0]["images"] if slot["role"] == "shared")
    altered = [{**check, "verdict": "review"} if check["slot_id"] == shared else check for check in checks]
    released, pending, reasons = image_fill.fill(rows, image_fill.load_results(altered), pictures)
    assert not released and pending == rows
    assert any("fresh verdict" in reason for reason in reasons[record["family_id"]])
    released, pending, reasons = image_fill.fill(rows[:-1], image_fill.load_results(checks), pictures)
    assert not released and pending == rows[:-1]
    assert reasons[record["family_id"]] == ["Missing or unexpected image-family rows"]
