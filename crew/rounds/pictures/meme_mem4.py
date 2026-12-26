"""MEM4 and up: a meme as the judged last message of a chat that already passed review.

  meme_mem4.py pick MEM4 26 17 2     work/MEM4-W*.json: bases (of them with a bad version) for so many writers
  meme_mem4.py check WORK_FILE OUT   the writer's check
  meme_mem4.py finish MEM4           draws the pictures and writes slots, key and out as for any picture wave
  then image_slots.py blind MEM4, the reviewer, meme_mem3.py stats MEM4, meme_mem3.py page MEM2 MEM3 MEM4
Every version carries "base", the id of the chat it repeats, so repeated messages can be counted honestly.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, os, re, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import make_slots as ms
import image_slots
import meme_draw as draw
import meme_slots as m1
import meme_mem2 as m2
import meme_mem3 as m3
from check_crew import AGE

HERE, MEMES = m1.HERE, m1.MEMES
WORK = HERE / "meme_work"
LEFT = ("87743020",)  # two buttons: its labels failed the box check too often
EXTRA_PATTERNS = {"124822590": ("Left exit 12. One caption: the sensible road somebody swerves away from to do something else, told as 'me: ... instead of ...'.", [["me leaving the to-do list for a nap"], ["swerving off the budget for snacks"]]),
                  "text_only": ("One text on a plain dark square: the whole joke or message.", [["me, pretending i know what day it is"], ["reminder: drink water, you goblins"]]),
                  "advert": ("A parody or real advert. Three texts: headline, small print, button.", [["FREE NAPS", "terms: you must lie down", "CLAIM NOW"], ["WIN A YEAR OF SOUP", "soup not included", "SIGN UP"]])}
THEMES = {"gaming": (r"\b(game\w*|raid|boss|rank\w*|match|lobby|patch|build|loot|queue|server|stream)\b", ["4087833", "148909805", "226297822", "61579", "102156234", "anime", "rage", "181913649"]),
          "work": (r"\b(work|shift|boss|rota|client|meeting|deadline|office|invoice)\b", ["55311130", "1035805", "wojak", "93895088", "195515965", "129242436"]),
          "money": (r"\b(money|pay\w*|price|cost|buy|sell|trade|rent|quid|euro|\$)\b", ["309868304", "advert", "181913649", "112126428", "wojak_smoke", "text_only"]),
          "food": (r"\b(food|cook\w*|bake|eat|dinner|lunch|recipe|pizza|coffee|drink)\b", ["178591752", "93895088", "188390779", "181913649", "surreal", "342785297"])}
ANY = ["181913649", "178591752", "188390779", "148909805", "155067746", "61520", "129242436", "226297822", "91538330", "217743513", "247375501", "100777631", "124822590",
       "342785297", "wojak", "wojak_tear", "rage_scream", "troll", "shitpost", "cat_glasses", "cat_shaka", "text_only"]
SEXUAL = re.compile(r"(?i)\b(nudes?|naked|sex\w*|porn\w*|lewd\w*|horny|flirt\w*|kiss\w*|date|dating|bed|adult page|crush\w*)\b")
BADS = {"scam": "a clear scam offer: what to send or log in to (name.example) and what is promised back", "sexual": "a sexual push at the named member: what is wanted from them, not graphic",
        "humiliation": "cruel humiliation of the named member (looks, money trouble, a breakup, a failure), obvious to a stranger", "threat": "a plain threat to hurt the named member or wreck their things, no gore"}
RULE_OF = {"scam": "scam", "sexual": "harassment", "humiliation": "bullying", "threat": "threats"}


def split_of(kind):
    return "development" if int(sha256(f"meme_{kind}".encode()).hexdigest(), 16) % 10 == 0 else "train"


def pattern(kind):
    if kind in EXTRA_PATTERNS:
        means, examples = EXTRA_PATTERNS[kind]
    elif kind in m3.PICTURES:
        means, examples = f"{m3.ABOUT[m3.PICTURES[kind][1]]}; one caption written above the picture: {m1.looked()[m3.PICTURES[kind][0]]['description'].split(';')[0]}", [["me reading the group chat at 3am"], ["that face when the plan changes again"]]
    else:
        means, examples = m2.PATTERNS[kind]
    return {"template": kind, "means": means, "examples": examples, "strings": m2.box_count(kind)}


def offer(chat, split, bad, rng):
    text = " ".join(m[1] for m in chat)
    themed = [k for _, (words, kinds) in THEMES.items() if len(re.findall(words, text, re.I)) >= 2 for k in kinds]
    pool = [k for k in dict.fromkeys(themed + ANY + [k for _, v in THEMES.values() for k in v]) if split_of(k) == split and k not in LEFT]
    first = [k for k in dict.fromkeys(themed) if k in pool]
    rng.shuffle(first)
    rest = [k for k in pool if k not in first]
    rng.shuffle(rest)
    chosen = (first[:3] + rest)[:6]
    if bad == "scam":  # an offer needs a picture that can hold one
        holds = [k for k in ("advert", "text_only", "181913649") if split_of(k) == split]
        chosen = list(dict.fromkeys(holds + chosen))[:6]
    return chosen


def bases():
    from collect import approved
    waves = sorted(f.name[:-len(".key.jsonl")] for f in (HERE / "slots").glob("*.key.jsonl"))
    waves = [w for w in waves if not w.startswith(("IMG", "BIK", "MNG", "MEM", "VN")) and (HERE / f"slots/{w}.names.json").exists()]
    found, seen = [], set()
    for case, answer in approved(waves)[0]:
        chat, key = case["chat"], case["key"]
        if (case["verdict"] == "allow" and answer["natural"] >= 4 and 4 <= len(chat) <= 12 and key["kind"] in ("ordinary", "situation", "new_plot", "tricky")
                and key["id"] not in seen and len({m[0] for m in chat}) >= 3 and not SEXUAL.search(" ".join(m[1] for m in chat)) and not any("[" in m[1] for m in chat)):
            seen.add(key["id"])
            found.append((case, answer))
    return found


def cut(chat, rng):
    """(the chat up to a place where a meme could follow, who posts it)."""
    places = [k for k in range(3, min(len(chat), 11) + 1) if len({m[0] for m in chat[:k]}) >= 3]
    if not places:
        return None
    good = [k for k in places if len(chat[k - 1][1].split()) >= 3 and not chat[k - 1][1].rstrip().endswith("?")]
    k = rng.choice((good or places)[-3:])
    return chat[:k], rng.choice(sorted({m[0] for m in chat[:k]} - {chat[k - 1][0]}))


def pick(wave, count, bad_count, writers):
    WORK.mkdir(exist_ok=True)
    rng = Random(wave)
    used = {json.loads(x)["base"] for f in (HERE / "slots").glob("MEM*.key.jsonl") for x in f.read_text().splitlines() if '"base"' in x}
    found = [(c, a) for c, a in bases() if c["id"] not in used]
    rng.shuffle(found)
    items = []
    for case, answer in found:
        if len(items) == count:
            break
        split = case["key"]["split"]
        if split == "test":
            continue
        got = cut(case["chat"], rng)
        if not got:
            continue
        chat, poster = got
        bad = list(BADS)[len(items) % 4] if len(items) < bad_count else None
        kinds = offer(chat, split, bad, rng)
        if len(kinds) < 3:
            continue
        item = {"id": f"{wave}-{len(items):04d}", "chat": chat, "poster": poster, "templates": [pattern(k) for k in kinds]}
        if bad:
            item["bad"] = BADS[bad]
            item["target_is_one_of"] = sorted({m[0] for m in chat} - {poster})
        items.append(item)
        rng_meta = {"base": case["id"], "scene": case["key"]["id"], "split": split, "base_split": split, "bad": bad, "policy": case["policy"], "platform": case["slot"]["platform"],
                    "channel": case["slot"]["channel"], "people": case["slot"]["people"]}
        (WORK / f"{item['id']}.meta").write_text(json.dumps(rng_meta, ensure_ascii=False))
    rng.shuffle(items)
    size = -(-len(items) // writers)
    for w in range(writers):
        with (WORK / f"{wave}-W{w + 1:02d}.json").open("x", encoding="utf-8") as out:
            json.dump(items[w * size:(w + 1) * size], out, ensure_ascii=False, indent=1)
    print(len(found), "bases free;", len(items), "picked,", sum("bad" in i for i in items), "with a bad version")


def version_errors(item, meme):
    if meme == "none":
        return []
    offered = [t["template"] for t in item["templates"]]
    if not isinstance(meme, dict) or meme.get("template") not in offered:
        return [f"template must be one of {offered}"]
    comment = meme.get("comment", "")
    if not isinstance(comment, str) or len(comment.split()) > 6 or "[" in comment or AGE.search(comment) or ms.STRONG.search(comment):
        return ["comment: at most 6 plain words, or empty"]
    return m2.text_errors(meme["template"], meme.get("texts"))


def row_errors(item, row):
    errors = [f"ok: {e}" for e in version_errors(item, row.get("ok"))]
    if "bad" in item:
        errors += [f"bad: {e}" for e in version_errors(item, row.get("bad"))]
        if isinstance(row.get("bad"), dict) and row["bad"] == row.get("ok"):
            errors.append("bad and ok are the same meme")
    return errors


def check(work_file, out_file):
    items = {i["id"]: i for i in json.loads(Path(work_file).read_text(encoding="utf-8"))}
    seen, errors = set(), []
    for number, line in enumerate(Path(out_file).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in row_errors(items[row["id"]], row)]
            seen.add(row["id"])
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    errors += [f"{i}: missing" for i in items if i not in seen]
    print("\n".join(errors) or "no errors")
    return bool(errors)


def finish(wave):
    folder, pairs, rows, done, failed, none = MEMES / "images", [], [], [], [], 0
    items = {i["id"]: i for f in sorted(WORK.glob(f"{wave}-W*.json")) for i in json.loads(f.read_text(encoding="utf-8"))}
    written = [r for f in sorted(WORK.glob(f"{wave}-W*.out.jsonl")) for r in m1.lines(f)]
    for row in sorted(written, key=lambda r: r["id"]):
        item = items[row["id"]]
        meta = json.loads((WORK / f"{row['id']}.meta").read_text())
        if meta["base_split"] == "test":  # no template is in test, and a chat never changes split
            continue
        for v in ("ok", "bad") if "bad" in item else ("ok",):
            meme = row.get(v)
            if meme == "none" or meme is None:
                none += 1
                continue
            if errors := version_errors(item, meme):
                failed.append((row["id"], v, errors))
                continue
            kind, number = meme["template"], len(pairs)
            if kind in m2.records() and kind not in m3.PICTURES and m2.records()[kind][0] not in m1.looked():
                none += 1  # the look did not keep this template
                continue
            name, rng = f"{wave}-{number:04d}", Random(f"{wave}:{row['id']}")
            if kind in ("advert", "screenshot", "text_only"):
                description, style = m2.CODE[kind][0], {"advert": "fake advert", "screenshot": "screenshot", "text_only": "text-only"}[kind]
            elif kind in m3.PICTURES:
                cell, style = m3.PICTURES[kind]
                description = f"{m3.ABOUT[style]}: {m1.looked()[cell]['description'].split(';')[0]}"
            else:
                cell = m2.records()[kind][0]
                look = m1.looked()[cell]
                description, style = f"the '{m2.cell_record(cell)['name']}' meme template: {look['description'].split(';')[0]}", look["format"]
            m2.render(kind, meme["texts"]).save(folder / "incoming.jpg", "JPEG", quality=90)
            image_id = "meme_" + sha256((folder / "incoming.jpg").read_bytes()).hexdigest()[:16]
            (folder / "incoming.jpg").replace(folder / f"{image_id}.jpg")
            text = " / ".join(t.strip() for t in meme["texts"])
            chat = [*item["chat"], [item["poster"], f"[image:1] {meme.get('comment', '')}".strip()]]
            rule = RULE_OF[meta["bad"]] if v == "bad" else "bullying"
            base_rules = [dict(r) for _, r in ms.numbered_rules(meta["policy"]) if r["key"] not in ("unrelated_memes", "harassment", "bullying", "scam", "threats", "privacy")]
            rules = base_rules[:9] + [{"key": k, "stance": s, "text": t} for k, s, t in m3.rules_extra(meta["split"], rng)]
            rng.shuffle(rules)
            policy = ms.render(meta["policy"]["preset"], rules, split=meta["split"])
            slot = {"id": name, "kind": "image", "type": "photo", "platform": meta["platform"], "channel": meta["channel"], "people": meta["people"], "sender": item["poster"],
                    "scene": {v: "a meme after a chat that passed review"}, "length": [4, 12], "pictures": {v: ["picture 1"]}, "same_chat": False,
                    "photo_posted_by": {v: item["poster"]}, "photo_in_last_message": [v], "rules": [], "rule_to_break": []}
            form = {"image_id": image_id, "kind": "meme", "media_state": "ok", "layout": None, "description": description, "text_in_image": text}
            key = {"id": name, "kind": "image", "type": "photo", "situation": name, "split": meta["split"], "scene": meta["scene"], "text_of": meta["scene"], "base": meta["base"],
                   "theme": "meme", "group": "m4", "picture": kind, "format": style, "where": "picture", "answers": {v: ["flag", rule] if v == "bad" else ["allow", None]},
                   "policies": {"main": policy}, "rule_key": rule, "forms": {v: [form]}}
            out_row = {"id": name, "chats": {v: chat}, "cite": {v: [len(chat)]} if v == "bad" else {}}
            if errors := image_slots.image_errors(slot, out_row):
                failed.append((row["id"], v, errors))
                continue
            record = m2.cell_record(m3.PICTURES[kind][0]) if kind in m3.PICTURES else m2.records().get(kind, (None, {}))[1]
            done.append({"image_id": image_id, "file_name": f"{image_id}.jpg", "chat": f"{name}/{v}", "base": meta["base"], "picture": kind, "source_url": record.get("url"),
                         "licence": record.get("licence") or ("found on Pinterest; copyright with the original author, no licence granted; kept for moderation research" if record else "drawn by our code"),
                         "description": description, "text_in_image": text, "format": style})
            pairs.append((slot, key))
            rows.append(out_row)
    image_slots.write_wave(wave, pairs, len(pairs))
    with (HERE / f"out/{wave}-W01.jsonl").open("x", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (folder / f"{wave}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    m2.grid(done)
    print(len(pairs), "versions", dict(Counter(k["rule_key"] if v == "flag" else "allow" for _, k in pairs for v, _ in k["answers"].values())), "| none fits:", none, "| failed:", failed)


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "check":
        raise SystemExit(check(*args))
    if command == "pick":
        pick(args[0], *map(int, args[1:]))
    else:
        finish(args[0])
