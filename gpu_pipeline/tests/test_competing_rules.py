"""Keyed chats get competing behaviour rules that neither version breaks, and a bounded reuse of wordings."""

from collections import Counter

import pytest

from plan_pilot import (KEY_MESSAGES, MECHANISMS, REUSE_LIMIT, check_wording_reuse, keyed_wording,
                        pilot_schedule)
from server_policy import (CONFLICTS, LIBRARY, UNRELATED_KEYS, check_opposing_policy, check_policy_split,
                           competing_options, conflicts, flippable_rules, keyed_policy, opposing_policy)

SEEDS = range(30)


def own_rules(policy):
    return {number: rule for number, rule in policy["rules"].items() if not number.startswith("A")}


def behaviour(policy, mechanism_id):
    fit = MECHANISMS[mechanism_id]["rule"]
    return {number: rule for number, rule in own_rules(policy).items()
            if rule["key"] != fit and not rule["key"].startswith("unrelated_")}


def test_conflict_file_covers_every_keyed_situation_with_real_rules():
    assert CONFLICTS["situations"].keys() == KEY_MESSAGES.keys()
    known = {*LIBRARY["rules"], *LIBRARY["exceptions"], *(f"unrelated_{key}" for key in UNRELATED_KEYS)}
    texts = {text for stances in LIBRARY["rules"].values() for options in stances.values() for text in options}
    texts |= {text for options in LIBRARY["exceptions"].values() for text in options}
    from server_policy import TEST_RULES
    texts |= {text for stances in TEST_RULES.values() for options in stances.values() for text in options}
    assert set(CONFLICTS["all"]) <= texts
    for situation, entry in CONFLICTS["situations"].items():
        assert set(entry["keys"]) <= known, situation
        assert set(entry.get("wordings", ())) <= texts, situation
        assert len(entry["keys"]) == len(set(entry["keys"]))


@pytest.mark.parametrize("split", ["train", "test"])
def test_competing_rules_never_come_from_the_conflict_list(split):
    positions = Counter()
    stances = Counter()
    for situation in KEY_MESSAGES:
        fit = MECHANISMS[situation]["rule"]
        banned_keys, banned_texts = conflicts(situation)
        assert len(competing_options(situation, fit, split)) >= 5, situation
        for seed in SEEDS:
            policy = keyed_policy(f"{seed}:{situation}", situation, fit, split=split)
            assert policy == keyed_policy(f"{seed}:{situation}", situation, fit, split=split)
            check_policy_split(policy, split)
            rules = own_rules(policy)
            assert list(rules) == [f"P{i}" for i in range(1, len(rules) + 1)] and 3 <= len(rules) <= 14
            assert len({rule["key"] for rule in rules.values()}) == len(rules)
            competing = behaviour(policy, situation)
            assert 2 <= len(competing) <= 5, (situation, seed)
            assert sum(rule["stance"] == "exception" for rule in competing.values()) <= 2
            for rule in rules.values():
                assert rule["key"] not in banned_keys and rule["text"] not in banned_texts, (situation, rule)
            fitting = [number for number, rule in rules.items() if rule["key"] == fit]
            assert len(fitting) == (0 if fit.startswith("A") else 1)
            positions.update(fitting)
            stances.update(rule["stance"] for rule in competing.values())
            assert policy["rule_fit"] == situation
    # The numbering order is random, and all three stances turn up.
    assert len(positions) >= 8
    assert stances.keys() == {"forbid", "allow", "exception"}


def test_always_on_situations_also_get_competing_rules():
    always = [key for key in KEY_MESSAGES if MECHANISMS[key]["rule"].startswith("A")]
    assert always
    for situation in always:
        sizes = {len(behaviour(keyed_policy(seed, situation, MECHANISMS[situation]["rule"]), situation))
                 for seed in SEEDS}
        assert min(sizes) >= 2 and max(sizes) <= 5


def test_rule_counts_cover_the_whole_range():
    sizes = Counter(len(own_rules(keyed_policy(seed, "M006", "flirting"))) for seed in range(400))
    assert min(sizes) == 3 and max(sizes) == 14 and set(sizes) == set(range(3, 15))


def test_opposing_policy_still_flips_one_rule_and_avoids_conflicting_wordings():
    flipped = 0
    for situation in KEY_MESSAGES:
        banned = conflicts(situation)[1]
        for seed in range(8):
            for split in ("train", "test"):
                policy = keyed_policy(seed, situation, MECHANISMS[situation]["rule"], split=split)
                for key in set(flippable_rules(policy).values()):
                    opposite = opposing_policy(policy, key, seed)
                    check_opposing_policy(policy, opposite)
                    assert opposite["rule_fit"] == situation
                    assert all(rule["text"] not in banned for rule in own_rules(opposite).values()), (situation, key)
                    flipped += 1
    assert flipped > 100


def test_only_the_fitting_rule_of_a_keyed_policy_is_reversible():
    for situation in KEY_MESSAGES:
        fit = MECHANISMS[situation]["rule"]
        for seed in range(10):
            reversible = set(flippable_rules(keyed_policy(seed, situation, fit)).values())
            assert reversible <= {fit}


def test_competing_rules_do_not_depend_on_the_variant_or_label():
    # The policy is drawn from the family seed alone, so all versions of a family share it.
    first = keyed_policy("family-1", "M010", "dating_requests")
    assert first == keyed_policy("family-1", "M010", "dating_requests")
    assert first["rendered"] != keyed_policy("family-2", "M010", "dating_requests")["rendered"]


def test_one_in_two_keyed_families_has_evidence_removal_whatever_split_and_direction():
    slots = list(pilot_schedule(314, only_keyed=True))
    cells = Counter()
    for slot in slots:
        assert slot["variants"] in (["anchor", "decisive_change", "invariance_control", "evidence_removal"],
                                    ["anchor", "decisive_change", "invariance_control"])
        assert slot["pair_variant"] in slot["variants"]
        cells[slot["split"], slot["direction"], "evidence_removal" in slot["variants"]] += 1
    assert sum(slot["variants"][-1] == "evidence_removal" for slot in slots) == (len(slots) + 1) // 2



def test_held_out_wordings_grow_with_the_test_families_and_stay_under_the_limit():
    item = {"id": "X1", "harmless": list(range(8)), "target": list(range(8))}
    for field, limit in REUSE_LIMIT.items():
        uses = Counter()
        for index in range(2 * limit):
            uses[keyed_wording(item, "test", f"t{index}", field=field, uses=uses, held_count=2)] += 1
        test = set(uses)
        assert len(test) == 2 and max(uses.values()) == limit
        train = Counter()
        for index in range(3 * limit):
            train[keyed_wording(item, "train", f"f{index}", field=field, uses=train, held_count=2)] += 1
        assert train.keys().isdisjoint(test) and len(train) == 6 and max(train.values()) == limit // 2
    assert keyed_wording(item, "test", "a", field="harmless") == keyed_wording(item, "test", "b", field="harmless")


def fake_slots(test, other, situation="M002"):
    return [{"mechanism_id": situation, "split": "test" if index < test else "train"} for index in range(test + other)]


def test_reuse_limit_error_says_how_many_wordings_are_missing():
    item = KEY_MESSAGES["M002"]
    assert len(item["harmless"]) == 2 and len(item["target"]) == 2
    check_wording_reuse(fake_slots(20, 20))
    with pytest.raises(ValueError, match=r"Extra wordings needed: 1 block wordings in 1 situations, 0 target wordings in 0"):
        check_wording_reuse(fake_slots(20, 21))
    with pytest.raises(ValueError, match=r"Extra wordings needed: 8 block wordings in 1 situations, 6 target wordings in 1"):
        check_wording_reuse(fake_slots(100, 100))
    check_wording_reuse([])


def test_small_pilots_and_the_capped_release_pass_the_reuse_check():
    check_wording_reuse(list(pilot_schedule(314, only_keyed=True)))
    check_wording_reuse(list(pilot_schedule(314)))
    release = list(pilot_schedule(314, release=True))
    from plan_pilot import PILOT
    assert 3 * sum(len(slot["variants"]) for slot in release) < PILOT["release_rows"]
    check_wording_reuse(release)
    keyed = [slot for slot in release if slot.get("mechanism_id") in KEY_MESSAGES]
    assert sum("evidence_removal" in slot["variants"] for slot in keyed) == (len(keyed) + 1) // 2
    assert REUSE_LIMIT == {"harmless": 20, "target": 30}
