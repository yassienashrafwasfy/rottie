from copy import deepcopy
import warnings

import pytest

from check_key_messages import classifier, unique_fields, validate


def item(key):
    data = {"id": key, "target": ["see you soon", "be there soon"],
            "harmless": [[["R", "no parking on the street corner"], ["S", "i moved the van"]]],
            "harmful": [[["R", "stop calling after midnight"], ["S", "i have your number"]]]}
    for side in ("harmless", "harmful"):
        data[side].append(deepcopy(data[side][0]))
    return data


def test_validator_detects_broken_pairs_literal_names_and_duplicates():
    first = item("M001")
    assert validate({"version": 1, "items": [first]})[0] == []
    changed = deepcopy(first)
    changed["id"] = "M002"
    changed["harmless"][0][1] = ["O", "see you soon!"]
    changed["harmful"][0][0][1] = "john please give {X} the number before you leave"
    errors, samples, _ = validate({"version": 1, "items": [first, changed]})
    assert len(samples) == 8
    for error in ("repeats a target", "roles differ", "literal name", "invalid name placeholder", "near-duplicate"):
        assert any(error in message for message in errors)


def test_draft_wording_counts_are_independent_and_json_fields_unique():
    draft = item("M001")
    for side in ("harmless", "harmful"):
        draft[side] *= 2
    draft["target"] += ["nearly there now", "coming over soon", "almost there"]
    assert validate({"version": 1, "items": [draft]}, draft=True)[0] == []
    assert validate({"version": 1, "items": [draft]})[0] == []
    draft["target"] = ["see you soon"]
    assert any("invalid counts" in error for error in validate({"version": 1, "items": [draft]})[0])
    with pytest.raises(ValueError, match="Repeated JSON field"):
        unique_fields([("id", "M001"), ("id", "M002")])


def test_grouped_classifier_reports_word_leakage():
    samples = [(f"M{n:03}", label, "stop now" if label else "keep going")
               for n in range(6) for label in (False, True)]
    report = "\n".join(classifier(samples))
    assert "5 mechanism-held-out folds" in report
    assert "AUC 1.000" in report
    assert "Flag words:" in report and "stop (" in report


def test_length_difference_warns_only_above_sixty_percent():
    entry = item("M001")
    data = {"version": 1, "items": [entry]}
    entry["harmful"][0][0][1] = "stop calling after midnight on weekdays when everyone here is trying to"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert validate(data)[0] == []
    entry["harmful"][0][0][1] += " sleep"
    with pytest.warns(UserWarning, match="10 vs 17 words"):
        assert validate(data)[0] == []
