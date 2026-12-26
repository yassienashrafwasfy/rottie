from copy import deepcopy

import pytest

import check_solicitation as cs
from image_story import load_image_stories
from quality_inputs import CONFIG, read

ITEMS = read(CONFIG, "solicitation_situations")["items"]


def test_situations_and_slots_load():
    cs.check_items(ITEMS)
    slots, share = load_image_stories(CONFIG / "solicitation_image_slots.json")
    assert slots and share == 0
    cs.guard_texts(cs.all_texts(ITEMS, slots))


def test_ambiguous_requests_keep_the_target_and_offer_abstention():
    amb = [item for item in ITEMS if item["group"] == "amb"]
    assert len(amb) >= 12
    assert all(len(item["harmless_keys"]) >= 4 and item.get("insufficient_keys") for item in amb)


@pytest.mark.parametrize("change", [
    {"scenario": ["SS-40"]},
    {"rule": "swim"},
    {"harmful_keys": []},
    {"target": ["same", "same"]},
])
def test_bad_items_are_refused(change):
    item = deepcopy(ITEMS[0]) | change
    with pytest.raises(ValueError):
        cs.check_items([item])
