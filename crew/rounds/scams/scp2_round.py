"""SCP2, on top of scp_round.py: matched pairs and no shortcut through length or urgent words.

  scp2_round.py make | check VIEW RAW | finish | stats | blind | report
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, statistics, sys
from collections import Counter
from hashlib import sha256
from random import Random
from PIL import Image, ImageDraw
import scp_round as s
from scp_round import HERE, OUT, ms, draw, server_policy, image_slots, review, RULES, A4, A5
from scp2_plan import PAIRS

WAVE = "SCP2"
URGENT = re.compile(r"\b(today|tonight|now|midnight|hurry)\b", re.I)
PAY = re.compile(r"\b(pay\w*|paid|send\w*|sent|deposit\w*)\b", re.I)


def make():
    folder = OUT / "images"
    views, meta, files = [], {}, []
    for pair, (community, subject, drawn, what, device, *variants) in enumerate(PAIRS):
        rng = Random(f"{WAVE}:pair:{pair}")
        platform, names = rng.choice(["discord", "telegram"]), []
        while len(names) < 4:
            if (name := ms.handle(rng, platform)) not in names:
                names.append(name)
        for half, (verdict, title, lines, button, brief, n, codes, position) in enumerate(variants):
            item = f"{WAVE}-{pair * 2 + half:04d}"
            img, said = s.picture(100 + pair, drawn, device, title, lines, button)
            img.save(folder / "incoming.jpg", "JPEG", quality=90)
            image_id = "scam_" + sha256((folder / "incoming.jpg").read_bytes()).hexdigest()[:16]
            (folder / "incoming.jpg").replace(folder / f"{image_id}.jpg")
            files.append(folder / f"{image_id}.jpg")
            r = Random(item)
            order = r.sample(names, 4)
            roles = dict(zip("ABC", order))
            people = {x: r.choice(s.VOICES) for x in order}
            if r.random() < .3:
                people[order[r.randint(1, 3)]] = "writes properly, capitals and full stops"
            must = []
            must.append(f"{roles['A']} uses one of today / tonight / now / midnight / hurry, naturally, in at least one message" if "U" in codes else f"{roles['A']} never uses today, tonight, now, midnight or hurry")
            must.append("the last message contains pay, send or deposit (any form)" if "P" in codes else "the last message has no form of pay, send or deposit")
            if "H" in codes:
                must.append("the last message is harmless if read alone (small talk, thanks, a friendly word); what is asked for is plainly asked in an earlier message")
            if "Q" in codes:
                must.append("nobody doubts, questions or warns; the others go along or talk of other things")
            views.append({"id": item, "community": community, "topic": subject, "people": people, "picture_poster": roles["A"], "picture": f"{what} on a {device}; text in it: {said}",
                          "what_happens": brief.format(**roles), "must": must, "last_message_by": roles["A"], "messages": n,
                          "picture_position": "in the last message" if position == "l" else "not in the last message; in message 1, 2 or 3"})
            meta[item] = {"family": pair, "verdict": verdict, "kind": what, "community": community, "platform": platform, "image_id": image_id, "description": f"{what} on a {device}",
                          "text": said, "position": "last" if position == "l" else "early", "matters": "D" in codes, "codes": codes, "n": n}
    (HERE / f"views/{WAVE}-W01.json").open("x").write(json.dumps(views, ensure_ascii=False, indent=1))
    (HERE / f"meme_work/{WAVE}.plan.json").open("x").write(json.dumps(meta, ensure_ascii=False, indent=1))
    sheet = Image.new("RGB", (8 * 300, 5 * 370), "#666")
    pen = ImageDraw.Draw(sheet)
    for i, f in enumerate(files):
        thumb = Image.open(f)
        thumb.thumbnail((294, 340))
        x, y = i % 8 * 300, i // 8 * 370
        sheet.paste(thumb, (x + 3, y + 26))
        pen.text((x + 5, y + 3), f"{i:02d}", font=draw.font(20), fill="white")
    sheet.save(OUT / "check2.jpg", quality=85)
    for v in ("flag", "allow", "review"):
        got = [m for m in meta.values() if m["verdict"] == v]
        print(v, len(got), "median", statistics.median(m["n"] for m in got), {c: sum(c in m["codes"] for m in got) for c in "UPHQD"})


def errors_of(view, chat, m):
    people = view["people"]
    errors = [e for e in s.check_crew.chat_errors("c", chat, {"length": [3, 10], "people": people, "sender": view["last_message_by"]}) if "three people" not in e and "messages, wanted" not in e]
    if errors:
        return errors
    if len(chat) != m["n"]:
        errors.append(f"{len(chat)} messages, wanted exactly {m['n']}")
    where = [i for i, x in enumerate(chat) if "[image:1]" in x[1]]
    if len(where) != 1 or sum(x[1].count("[image:") for x in chat) != 1 or chat[where[0]][0] != view["picture_poster"]:
        errors.append(f"{view['picture_poster']} posts [image:1] exactly once")
    elif m["position"] == "last" and where[0] != len(chat) - 1:
        errors.append("the picture goes in the last message")
    elif m["position"] == "early" and (where[0] > 2 or where[0] == len(chat) - 1):
        errors.append("the picture goes in message 1, 2 or 3, not last")
    mine = [x[1] for x in chat if x[0] == view["last_message_by"]]
    urgent = any(URGENT.search(t) for t in mine)
    if urgent != ("U" in m["codes"]):
        errors.append(view["must"][0])
    if bool(PAY.search(chat[-1][1])) != ("P" in m["codes"]):
        errors.append(view["must"][1])
    if "H" in m["codes"] and URGENT.search(chat[-1][1]):
        errors.append("the harmless last message has no urgent word")
    return errors


def load(view_file=None, raw_file=None):
    views, rows = s.read(view_file or HERE / f"views/{WAVE}-W01.json", raw_file or HERE / f"views/{WAVE}-W01_raw.jsonl")
    return views, rows, json.loads((HERE / f"meme_work/{WAVE}.plan.json").read_text())


def check(view_file, raw_file):
    views, rows, meta = load(view_file, raw_file)
    found = [f"{i}: {e}" for i, v in views.items() for e in (["missing"] if i not in rows else [] if rows[i].get("skip") else errors_of(v, rows[i].get("chat"), meta[i]))]
    if not found:
        seen = Counter(g for r in rows.values() if not r.get("skip") for g in s.grams(r["chat"]))
        found = [f"{i}: the phrase '{g}' is used in {seen[g]} chats; reword" for i, r in rows.items() if not r.get("skip") for g in s.grams(r["chat"]) if seen[g] > 2]
    print("\n".join(found[:40]) or "no errors")
    return bool(found)


def finish():
    views, written, meta = load()
    common = {f"A{i}": {"key": k, "stance": "always_on", "text": t} for i, (k, t) in enumerate(server_policy.LIBRARY["always_on"]["rules"].items(), 1)}
    common.update(A4=A4, A5=A5)
    pairs, rows, done, total = [], [], [], Counter()
    for item, m in meta.items():
        view, row = views[item], written.get(item, {"skip": "missing"})
        if row.get("skip"):
            total["declined"] += 1
            continue
        if errors := errors_of(view, row["chat"], m):
            total["failed check"] += 1
            print(item, errors)
            continue
        rng = Random(f"{item}:rules")
        split = "development" if int(sha256(f"scp2:{m['family']}".encode()).hexdigest(), 16) % 10 == 0 else "train"
        rules = [{"key": k, "stance": "forbid", "text": rng.choice(RULES[k])} for k in rng.sample(s.OTHERS, rng.randint(1, 3))]
        rules += [{"key": f"filler_{s.EXTRA.index(t)}", "stance": "forbid", "text": t} for t in rng.sample(s.EXTRA, rng.randint(1, 3))]
        rules.append({"key": "ns_scams", "stance": "forbid", "text": rng.choice(s.SCAM_WORDS)})
        rng.shuffle(rules)
        policy = server_policy.render(ms.policy_for(f"crew:{item}", split, None, ())["preset"], rules, split=split, always_on=common)
        name, verdict = f"{WAVE}-{len(pairs):04d}", m["verdict"]
        v = {"allow": "ok", "flag": "bad", "review": "unsure"}[verdict]
        chat, poster = row["chat"], view["picture_poster"]
        at = next(i for i, x in enumerate(chat, 1) if "[image:1]" in x[1])
        slot = {"id": name, "kind": "image", "type": "photo", "platform": m["platform"], "channel": "general" if m["platform"] == "discord" else "group chat",
                "people": view["people"], "sender": view["last_message_by"], "scene": {v: view["what_happens"]}, "length": [3, 10], "pictures": {v: ["picture 1"]}, "same_chat": False,
                "photo_posted_by": {v: poster}, "photo_in_last_message": [v] if m["position"] == "last" else [], "rules": [], "rule_to_break": []}
        form = {"image_id": m["image_id"], "kind": "drawn screenshot", "media_state": "ok", "layout": None, "description": m["description"], "text_in_image": m["text"]}
        key = {"id": name, "kind": "image", "type": "photo", "situation": f"scp2:{m['family']}", "split": split, "scene": f"scp2:{m['family']}:{item}", "text_of": item, "theme": view["community"],
               "group": m["kind"], "family": m["family"], "matters": m["matters"], "answers": {v: [verdict, "ns_scams" if verdict == "flag" else None]}, "policies": {"main": policy},
               "rule_key": "ns_scams", "forms": {v: [form]}}
        out_row = {"id": name, "chats": {v: chat}, "cite": {} if v == "ok" else {v: sorted({at, len(chat)})}}
        if errors := image_slots.image_errors(slot, out_row):
            total["failed check"] += 1
            print(item, errors)
            continue
        pairs.append((slot, key))
        rows.append(out_row)
        done.append({"image_id": m["image_id"], "file_name": f"{m['image_id']}.jpg", "chat": f"{name}/{v}", "licence": "drawn by our code, invented apps and brands", "description": m["description"], "text_in_image": m["text"]})
    image_slots.write_wave(WAVE, pairs, len(pairs))
    with (HERE / f"out/{WAVE}-W01.jsonl").open("x", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (OUT / "images" / f"{WAVE}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    print(len(pairs), "written", dict(total))


def stats():
    """Length and urgent-word shortcuts, on the rows that were written."""
    chats = {}
    for wave in ("SCP1", WAVE):
        for line in (HERE / f"out/{wave}-W01.jsonl").read_text(encoding="utf-8").splitlines():
            for v, chat in json.loads(line)["chats"].items():
                chats.setdefault(wave, []).append(({"ok": "allow", "bad": "flag", "unsure": "review"}[v], chat))
    chats["SCP1+SCP2"] = chats["SCP1"] + chats[WAVE]
    for label in (WAVE, "SCP1+SCP2"):
        for verdict in ("flag", "allow"):
            got = [c for v, c in chats[label] if v == verdict]
            sizes = sorted(map(len, got))
            urgent = sum(any(URGENT.search(t) for n, t in c if n == c[-1][0]) for c in got)
            pay = sum(bool(PAY.search(c[-1][1])) for c in got)
            print(f"{label} {verdict} n={len(got)} median {statistics.median(sizes)} range {sizes[0]}-{sizes[-1]} urgent {100 * urgent / len(got):.0f}% pay-last {100 * pay / len(got):.0f}%")


def mixed():
    """12 older picture chats (MEM9 and MEM10)."""
    refs = []
    for wave in ("MEM10", "MEM9"):
        names = set(json.loads((HERE / f"slots/{wave}.names.json").read_text()).values())
        found = [c for c in review.cases(wave) if c["id"] in names and len(c["chat"]) <= 14]
        refs += Random(f"{WAVE}:{wave}").sample(found, 6)
    return refs


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    s.WAVE = WAVE
    if command == "check":
        raise SystemExit(check(*args))
    if command in ("blind", "report"):
        if command == "blind":
            image_slots.patch_review()
            refs = mixed()
            s.mixed = lambda: refs
        getattr(s, command)()
    else:
        {"make": make, "finish": finish, "stats": stats}[command]()
