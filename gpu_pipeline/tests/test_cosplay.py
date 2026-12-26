import json
import shutil

import pytest

import check_cosplay as cc


def copy_configs(tmp_path):
    for name in ("server_rules", "taxonomy", "mechanisms", "consent_families", "consent_hard_negatives",
                 "cosplay_situations", "cosplay_image_slots"):
        shutil.copy(cc.CONFIG / f"{name}.json", tmp_path)
    return tmp_path


def change(folder, name, edit):
    path = folder / name
    data = json.loads(path.read_text(encoding="utf-8"))
    edit(data["items"])
    path.write_text(json.dumps(data), encoding="utf-8")


def test_files_pass_and_cover_the_plan():
    missing = cc.missing_coverage(cc.check_situations(), cc.check_slots())
    assert missing.pop("visual classes") == ["sexualized_adult"]
    assert not any(missing.values()), missing


def test_no_case_uses_section_f_or_an_age_word():
    for item in cc.check_situations():
        assert item["topic"] != "S07" and not any(cc.MINOR_WORDS.search(t) for t in cc.texts_of(item))


@pytest.mark.parametrize("edit, problem", [
    (lambda items: items[0].update(scenario=["CP-51"]), "scenario"),
    (lambda items: items[0]["harmful_keys"][0][0].__setitem__(0, "O"), "same speakers"),
    (lambda items: items[0]["harmless_keys"][0][0].__setitem__(1, "im a teen"), "age-related"),
])
def test_bad_situations_are_rejected(tmp_path, edit, problem):
    folder = copy_configs(tmp_path)
    change(folder, cc.SITUATIONS, edit)
    with pytest.raises(ValueError, match=problem):
        cc.check_situations(folder)


@pytest.mark.parametrize("edit, problem", [
    (lambda items: items[0]["images_a"][0].update(description="an adult aged 21 in armor at a hall"), "25 or more"),
    (lambda items: next(i for i in items if i["source_type"] == "licensed_dataset").update(
        consent_verification_required=False), "verification"),
])
def test_bad_slots_are_rejected(tmp_path, edit, problem):
    folder = copy_configs(tmp_path)
    change(folder, cc.SLOTS, edit)
    with pytest.raises(ValueError, match=problem):
        cc.check_slots(folder)
