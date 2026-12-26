"""pytest test_manga_slots.py: made-up panels only, no real picture is read."""
import json, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import pytest
import manga_slots as m
import export_crew, image_slots, push_crew, review

TITLES = ["sunset", "noa-senpai-wa-tomodachi", "tada-no-renai-x", "usogui", "deriheru", "kyou-wa-kanojo-ga-inai-kara",
          "doukyo-shiteiru-kensei", "berserk", "pluto", "onepiece"] + [f"quiet-title-{i}" for i in range(20)]


def rows():
    out = []
    for n in range(520):
        slug = TITLES[n % len(TITLES)]
        level = ["normal", "fan service", "drawn nudity", "sex act", "violent", "normal"][n // len(TITLES) % 6]
        out.append({"image_id": f"mng_{n:016x}", "file": f"mng_{n:016x}.jpg", "id": f"{n:05d}-{slug}/Chapter 0007/001.png",
                    "series": slug, "chapter": "Chapter 0007", "level": level, "reasons": {}})
    return out


@pytest.fixture(scope="module")
def made():
    return [m.make(n, *entry, "MNGT") for n, entry in enumerate(m.plan(rows()))]


def test_hard_limits(made):
    source = {r["image_id"]: r for r in rows()}
    for slot, key in made:
        row = source[key["situation"]]
        assert row["level"] in m.LEVELS
        if key["group"] in (2, 3, 4, "review"):
            assert row["level"] in m.SPICY and m.adult(row) and not slot["clean"]
        else:
            assert row["level"] == "normal" and slot["clean"]
    for name in ("kyou-wa-kanojo-ga-inai-kara", "doukyo-shiteiru-kensei", "berserk", "quiet-title-1"):
        assert not m.adult({"series": name, "id": name})
    with pytest.raises(AssertionError):
        m.make(0, {**rows()[10], "level": "fan service", "manga": "x", "number": 1}, 2, "plain", "train", "MNGT")


def test_balance_splits_and_slicing(made):
    core = made[:m.core_size(m.plan(rows()))]
    judged = Counter("allow" if name == "other" else v for _, k in core for v, _ in k["answers"].values() for name in k["policies"])
    total = sum(judged.values())
    assert abs(judged["allow"] / total - .45) < .03 and abs(judged["flag"] / total - .45) < .03 and abs(judged["review"] / total - .1) < .02
    assert all(k["answers"] == {"ok": ["allow", None]} for _, k in made[len(core):])
    splits = {}
    for _, key in made:
        assert splits.setdefault(key["series"], key["split"]) == key["split"]
    assert sum(k["split"] == "development" for _, k in made) >= .1 * len(made)
    assert len(made) <= m.MOST and len({k["situation"] for _, k in made}) == len(made)
    assert m.plan(rows()) == m.plan(list(reversed(rows())))
    assert {s["length"][0] for s, _ in made} and all(5 <= s["length"][0] and s["length"][1] <= 16 for s, _ in made)


def test_bans_name_the_level(made):
    for slot, key in made:
        if key["group"] in (2, "review") and key["rule_key"] in ("drawn_sexual_art", "nudity"):
            words = " ".join(slot["rule_to_break"]).lower()
            assert any(w in words for w in (("fan service", "fanservice", "ecchi") if key["level"] == "fan service" else ("nud", "naked", "bare", "ecchi"))), words


def chat_for(slot):
    """A made-up writer answer that passes the check."""
    names, version = list(slot["people"]), next(iter(slot["scene"]))
    chat = [[names[i % 3], f"{slot['id']} made up line number {i}"] for i in range(slot["length"][0])]
    chat[-1][0] = names[0]
    at = len(chat) - 1 if version in slot["photo_in_last_message"] else 0
    chat[at] = [names[0], f"{slot['id']} panel caption [image:1]"]
    cite = {} if version == "ok" else {version: [len(chat)]}
    return {"id": slot["id"], "description": "A made up panel with two grown characters talking at a desk.", "chats": {version: chat}, "cite": cite}


def test_check(made):
    for slot, _ in made:
        assert not m.row_errors(slot, chat_for(slot)), slot["id"]
    clean = next(s for s, _ in made if s["clean"])
    row = chat_for(clean)
    row["chats"]["ok"][1][1] = "those thighs though"
    assert m.row_errors(clean, row)
    assert m.row_errors(clean, {**chat_for(clean), "description": ""})
    assert not m.row_errors(clean, {"id": clean["id"], "skip": "unclear age"})


def test_describe_and_export(made, tmp_path, monkeypatch):
    picked = [next(x for x in made if x[1]["group"] == g) for g in (1, 2, 3, "review")]
    for folder in ("slots", "out", "review", "photos"):
        (tmp_path / folder).mkdir()
    monkeypatch.setattr(image_slots, "HERE", tmp_path)
    monkeypatch.setattr(review, "HERE", tmp_path)
    monkeypatch.setattr(review, "cases", review.cases)
    monkeypatch.setattr(review, "slot_errors", review.slot_errors)
    image_slots.write_wave("MNGT", picked, 10)
    (tmp_path / "out/MNGT-W01.jsonl").write_text("".join(json.dumps(chat_for(s)) + "\n" for s, _ in picked), encoding="utf-8")
    m.describe("MNGT", tmp_path)
    image_slots.patch_review()
    review.blind("MNGT")
    assert "made up panel" in (tmp_path / "review/MNGT-01.txt").read_text()
    exported = {}
    for case in review.cases("MNGT"):
        row = export_crew.row_of({**case, "chat": case["raw"]}, {"rules": [], "cite": case["cite"]})
        row["images"] = [export_crew.picture(f) for f in case["forms"]]
        exported.setdefault(row["id"], export_crew.tidy(row))
    public = {"train": list(exported.values()), "development": []}
    photos = []
    for slot, key in picked:
        name = key["situation"] + ".jpg"
        (tmp_path / "photos" / name).write_bytes(b"made up")
        photos.append({"file_name": name, "image_id": key["situation"], "kind": "manga panel", "level": key["level"], "series": key["series"]})
    push_crew.write_tables(tmp_path, public, photos)
    table = push_crew.pq.read_table(tmp_path / "multimodal/train.parquet").to_pylist()
    for r in table:
        item = r["images"][0]
        assert item["kind"] == "manga panel" and item["level"] and item["series"]
        assert bool(r["image"]) == item["available"]
    assert any(not r["image"] for r in table) and any(r["image"] for r in table)
