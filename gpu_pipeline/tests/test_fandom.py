"""The fandom drafts load through the existing validators and keep the project's limits."""

import re

import check_fandom
from server_policy import LIBRARY, fixture_policy

ITEMS, IMAGES = check_fandom.check()


def test_drafts_load_and_use_existing_rules():
    assert 65 <= len(ITEMS) <= 80 and 20 <= len(IMAGES) <= 30
    assert {item["rule"] for item in ITEMS.values()} <= {*LIBRARY["rules"], "A2", "A3"}
    assert not any(item["topic"] == "S07" for item in ITEMS.values())


def test_only_owned_scenarios_and_no_cosplay():
    assert {key for item in ITEMS.values() for key in item["scenario"]} == set(check_fandom.SCENARIOS)
    assert not any("cosplay" in text.casefold() for text in check_fandom.texts(ITEMS))


def test_every_rule_renders_in_a_policy():
    for item in ITEMS.values():
        rules = () if item["rule"].startswith("A") else (item["rule"],)
        policy = fixture_policy(item["id"], rules, split="train")
        assert not rules or rules[0] in {entry["key"] for entry in policy["rules"].values()}


def test_pictures_are_prompts_or_the_external_placeholder():
    for item in IMAGES.values():
        for image in item["images_a"] + item.get("images_b", []):
            if image["source"] == "external_adult":
                assert image["description"].startswith("adult nude photo, to be taken from the external")
            else:
                assert not re.search(r"\b(?:nude|naked|topless|sex)\b", image["description"], re.I)
