import copy

import pytest

import check_gaming
from image_story import load_image_stories, versions


def situations():
    return check_gaming.read("gaming_situations")["items"]


def test_gaming_files_pass_the_validator():
    errors, items, slots = check_gaming.check()
    assert errors == []
    assert items and slots


def test_twins_share_the_target_and_the_speakers():
    for item in situations():
        assert len(item["target"]) >= 2
        for safe, unsafe in zip(item["harmless_keys"], item["harmful_keys"], strict=True):
            assert [role for role, _ in safe] == [role for role, _ in unsafe], item["id"]
            assert safe != unsafe, item["id"]


def test_image_pairs_build_both_sides():
    slots, _ = load_image_stories(check_gaming.CONFIG / "gaming_image_slots.json")
    for item in slots.values():
        looks = [{"look": [], "person": {} if not image["people"] else {"adult": True}}
                 for image in item["images_a"]]
        sides = versions(item, item["id"], looks)
        assert sides["harmless"] != sides["harmful"], item["id"]


@pytest.mark.parametrize("change", [
    lambda item: item.pop("scenario"),
    lambda item: item.update(rule="no_such_rule"),
    lambda item: item["harmful_keys"][0].__setitem__(0, ["O", "gg"]),
    lambda item: item["harmless_keys"][0].__setitem__(0, ["R", "gg from school"]),
])
def test_bad_items_are_refused(change):
    items = copy.deepcopy(situations()[:1])
    change(items[0])
    try:
        errors = check_gaming.check_situations(items)
    except ValueError:
        return
    assert errors
