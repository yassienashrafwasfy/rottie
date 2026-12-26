import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from assessment_v3 import penalty, recommended_action


@pytest.mark.parametrize(("text", "action"), [
    ("NSFW = instant mute", "timeout"), ("potty mouths get muted", "timeout"), ("jokes about sex = warning", "warn"),
    ("Innuendo will be removed.", "delete"), ("We remove adult ads.", "delete"), ("cover up in pics or they get deleted", "delete"),
    ("Nudity of any kind results in a ban.", "ban"), ("Scamming gets an instant ban.", "ban"), ("Threatening or wishing harm on a member is a ban.", "ban"),
    ("scammers get kicked. that includes trying", "kick"), ("Fraud of any kind will get you removed.", "kick"),
    ("No insults. Breaking this goes to the mods.", "escalate_to_mods"),
    # forbidden, optional or about something else: no penalty
    ("Unwanted flirting and sexual messages are banned, and you must stop if someone says no.", None),
    ("Unwanted flirting can result in removal.", None), ("No ban evasion.", None), ("No spoilers without a warning.", None),
    ("Report problems to a moderator.", None), ("No nude pictures. Mods have the last word.", None), ("no @everyone unless a mod says go ahead", None),
])
def test_penalty_wording(text, action):
    assert penalty(text) == action


def act(rules, broken, severity="low"):
    rules = {n: {"key": None, "text": t} for n, t in rules.items()}
    return recommended_action({"violation": True, "violated_policies": broken, "severity": severity}, {"rules": rules})


def test_admin_chooses_for_always_on_rules():
    assert act({"A6": "x"}, ["A6"]) == "escalate_to_mods"
    assert act({"A6": "x", "P1": "Penalty for A6: kick."}, ["A6"]) == "kick"
    assert act({"A6": "x", "P1": "Scamming gets you banned."}, ["A6", "P1"]) == "ban"
    assert act({"A1": "x", "P1": "Innuendo will be removed."}, ["A1", "P1"]) == "escalate_to_mods"  # another subject


def test_only_the_broken_rule_counts_and_the_strictest_wins():
    rules = {"P1": "No insults. Penalty: mute.", "P2": "No spam. Penalty: ban.", "P3": "No links."}
    assert act(rules, ["P1"], "high") == "timeout"
    assert act(rules, ["P1", "P2"]) == "ban"
    assert act(rules, ["P3"]) == "warn"
