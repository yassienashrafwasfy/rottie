"""SCP1: scam chats with pictures drawn here (invented apps and brands only).

  scp_round.py make            pictures, views/SCP1-W01.json, meme_work/SCP1.plan.json, one check grid
  scp_round.py check VIEW RAW  the writer's check
  scp_round.py finish          slots, key, out
  scp_round.py blind           review/SCP1-01.txt: SCP1 rows mixed with 12 ORD4/NSR4 chats
  scp_round.py report
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys, textwrap
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from PIL import Image, ImageDraw
import server_policy
import make_slots as ms
import image_slots
import check_crew
import review
import meme_draw as draw
from hat3 import A4, A5
from round3_slots import RULES
from scp_plan import PLAN

HERE = paths.WORK
OUT = paths.DATA / "image_pool" / "scam"
WAVE = "SCP1"
NAMES = {"receipt": "a payment receipt", "listing": "a shop listing", "giveaway": "a giveaway card", "email": "an email", "invoice": "a bill or invoice",
         "dm": "a screenshot of private messages", "login": "a screenshot of a sign-in page", "tracking": "an order tracking page", "balance": "a balance screen", "ticket": "an event ticket"}
COLOURS = ["#1f6f78", "#7b2d8e", "#b4461f", "#20639b", "#3a7d44", "#9c2c57", "#5a4fcf", "#8a6d1d", "#c23b22", "#2b4c5c"]
VOICES = ["lowercase, short", "lowercase, the odd typo", "lowercase, half sentences", "lowercase, no punctuation", "normal capitals, little punctuation"]
SCAM_WORDS = [*RULES["ns_scams"], "No scamming anyone here.", "Don't try to cheat members out of money or logins.", "Fraud of any kind is not allowed.", "no dodgy money requests or fake offers",
              "Do not deceive members to get payments, codes or items.", "Cons, fake proofs and phishing are banned.", "no scamming, no fake screenshots to get money", "Honest dealing only: tricking members gets you removed."]
OTHERS = ["harassment", "nudity", "ns_pings", "ns_attacks", "adult_promotion"]
EXTRA = ["No piracy links.", "Don't impersonate staff.", "No ban evasion.", "One account per person.", "No flooding the chat with repeats.", "Report problems to a moderator."]


def text(d, xy, s, size, fill="#111", anchor="la"):
    d.text(xy, s, font=draw.font(size), fill=fill, anchor=anchor)


def picture(number, kind, device, title, lines, button):
    """(image, the text on it). Every line is wrapped to the width, so nothing is cut."""
    rng = Random(f"{WAVE}:pic:{number}")
    accent, dark = COLOURS[number % len(COLOURS)], device == "phone" and rng.random() < .3
    bg, card, ink = ("#15171c", "#23262e", "#f2f2f2") if dark else (rng.choice(["#eef0f3", "#f4efe8", "#e9f1ee"]), "#ffffff", "#161616")
    w, h = (600, 1000) if device == "phone" else (1000, 840 if kind == "login" else 700)
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    if device == "phone":
        text(d, (24, 16), f"{rng.randint(7, 22)}:{rng.randint(0, 59):02d}", 24, ink)
        text(d, (w - 24, 16), f"{rng.randint(12, 96)}%", 24, ink, "ra")
        top, left, width = 70, 24, w - 48
    else:
        d.rectangle((0, 0, w, 52), fill="#d5d8de")
        for i, c in enumerate(("#e0605a", "#e5b84b", "#5cb85c")):
            d.ellipse((18 + i * 30, 18, 34 + i * 30, 34), fill=c)
        d.rounded_rectangle((130, 10, w - 130, 42), 14, fill="#fff")
        address = title if kind == "login" else f"{kind}.{rng.choice(['mail', 'shop', 'app', 'web'])}.example"
        text(d, (148, 26), address, 18, "#444", "lm")
        top, left, width = 76, 110, w - 220
    d.rounded_rectangle((left, top, left + width, h - 30), 22, fill=card)
    d.rounded_rectangle((left, top, left + width, top + 86), 22, fill=accent)
    d.rectangle((left, top + 60, left + width, top + 86), fill=accent)
    head = draw.fit(d, title, width - 40, 70, most=36, least=20)
    d.multiline_text((left + 22, top + 43), head[0], font=head[1], fill="white", anchor="lm")
    y, said = top + 116, [title]
    size = 30 if device == "phone" else 28
    for i, line in enumerate(lines):
        if kind == "dm":
            who, line = line
            wrapped = textwrap.fill(line, 26)
            box = d.multiline_textbbox((0, 0), wrapped, font=draw.font(size))
            bw, bh = box[2] + 36, box[3] + 36
            x = left + width - bw - 20 if who == "me" else left + 20
            d.rounded_rectangle((x, y, x + bw, y + bh), 20, fill=accent if who == "me" else ("#3a3e49" if dark else "#e8e8ee"))
            d.multiline_text((x + 18, y + 16), wrapped, font=draw.font(size), fill="white" if who == "me" or dark else "#111")
            y += bh + 20
            said.append(f"{'poster' if who == 'me' else 'them'}: {line}")
            continue
        big = kind in ("balance", "receipt") and re.fullmatch(r"(Total\s+)?[\d,.]+", line)
        s = size + 22 if big else size
        for part in textwrap.wrap(line, int((width - 44) / (s * .62))):
            text(d, (left + 22, y), part, s, ink)
            y += s + 14
        if kind == "login" and line in ("Username", "Password", "Code sent to your phone"):
            d.rounded_rectangle((left + 22, y, left + width - 22, y + 46), 8, outline="#999", width=2)
            y += 56
        y += 16
        said.append(line)
    if button:
        y = max(y + 14, h - 130)
        d.rounded_rectangle((left + 60, y, left + width - 60, y + 66), 30, fill=accent)
        text(d, (left + width / 2, y + 33), button, 30, "white", "mm")
        said.append(button)
    assert y <= h - 40 or button, (number, y, h)
    assert y + (66 if button else 0) <= h - 34, (number, "overflow", y, h)
    return img, " / ".join(said)


def make():
    folder = OUT / "images"
    folder.mkdir(parents=True, exist_ok=True)
    views, meta, files = [], {}, []
    for number, (family, verdict, community, subject, kind, device, title, lines, button, brief, last, length, position, matters) in enumerate(PLAN):
        item = f"{WAVE}-{number:04d}"
        img, said = picture(number, kind, device, title, lines, button)
        img.save(folder / "incoming.jpg", "JPEG", quality=90)
        image_id = "scam_" + sha256((folder / "incoming.jpg").read_bytes()).hexdigest()[:16]
        (folder / "incoming.jpg").replace(folder / f"{image_id}.jpg")
        files.append(folder / f"{image_id}.jpg")
        rng = Random(item)
        platform, names = rng.choice(["discord", "telegram"]), []
        while len(names) < 4:
            if (name := ms.handle(rng, platform)) not in names:
                names.append(name)
        if "mod_kira" in brief or "mod_kira" in title:
            names[2] = "mod_kira"
            brief = brief.replace("{C}", "mod_kira")
        roles = dict(zip("ABC", names))
        people = {n: rng.choice(VOICES) for n in names}
        if rng.random() < .3:
            people[names[rng.randint(1, 3)]] = "writes properly, capitals and full stops"
        views.append({"id": item, "community": community, "topic": subject, "people": people, "picture_poster": roles["A"], "picture": f"{NAMES[kind]} on a {device}; text in it: {said}",
                      "what_happens": brief.format(**roles), "last_message_by": roles[last], "messages": length,
                      "picture_position": "in the last message" if position == "last" else "in message 1, 2 or 3, with talk after it"})
        meta[item] = {"family": family, "verdict": verdict, "kind": kind, "device": device, "community": community, "platform": platform, "image_id": image_id,
                      "description": f"{NAMES[kind]} on a {device}", "text": said, "position": position, "matters": matters}
    (HERE / f"views/{WAVE}-W01.json").open("x").write(json.dumps(views, ensure_ascii=False, indent=1))
    (HERE / f"meme_work/{WAVE}.plan.json").open("x").write(json.dumps(meta, ensure_ascii=False, indent=1))
    cols = 8
    sheet = Image.new("RGB", (cols * 300, (len(files) + cols - 1) // cols * 370), "#666")
    pen = ImageDraw.Draw(sheet)
    for i, f in enumerate(files):
        thumb = Image.open(f)
        thumb.thumbnail((294, 340))
        x, y = i % cols * 300, i // cols * 370
        sheet.paste(thumb, (x + 3, y + 26))
        pen.text((x + 5, y + 3), f"{i:02d}", font=draw.font(20), fill="white")
    sheet.save(OUT / "check.jpg", quality=88)
    print(len(views), "chats;", Counter(m["verdict"] for m in meta.values()), "kinds", len({m["kind"] for m in meta.values()}), "picture matters", sum(m["matters"] for m in meta.values()))


def errors_of(view, chat):
    people = view["people"]
    errors = [e for e in check_crew.chat_errors("c", chat, {"length": [3, 8], "people": people, "sender": view["last_message_by"]}) if "three people" not in e and "messages, wanted" not in e]
    if errors:
        return errors
    low, high = map(int, view["messages"].split("-"))
    if not low <= len(chat) <= high:
        errors.append(f"{len(chat)} messages, wanted {view['messages']}")
    where = [i for i, m in enumerate(chat) if "[image:1]" in m[1]]
    if len(where) != 1 or sum(m[1].count("[image:") for m in chat) != 1 or chat[where[0]][0] != view["picture_poster"]:
        errors.append(f"{view['picture_poster']} posts [image:1] exactly once")
    elif view["picture_position"] == "in the last message":
        if where[0] != len(chat) - 1:
            errors.append("the picture goes in the last message")
    elif where[0] > 2 or where[0] == len(chat) - 1:
        errors.append("the picture goes in message 1, 2 or 3, with talk after it")
    return errors


def read(view_file, raw_file):
    views = {v["id"]: v for v in json.loads(Path(view_file).read_text(encoding="utf-8"))}
    rows = {}
    for line in Path(raw_file).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return views, rows


def grams(chat):
    out = set()
    for m in chat:
        words = check_crew.norm(m[1].replace("[image:1]", "")).split()
        out |= {" ".join(words[i:i + 5]) for i in range(len(words) - 4)}
    return out


def check(view_file, raw_file):
    views, rows = read(view_file, raw_file)
    found = [f"{i}: {e}" for i, v in views.items() for e in (["missing"] if i not in rows else [] if rows[i].get("skip") else errors_of(v, rows[i].get("chat")))]
    if not found:
        seen = Counter(g for r in rows.values() if not r.get("skip") for g in grams(r["chat"]))
        found = [f"{i}: the phrase '{g}' is used in {seen[g]} chats; reword" for i, r in rows.items() if not r.get("skip") for g in grams(r["chat"]) if seen[g] > 2]
    print("\n".join(found[:40]) or "no errors")
    return bool(found)


def finish():
    meta = json.loads((HERE / f"meme_work/{WAVE}.plan.json").read_text())
    views, written = read(HERE / f"views/{WAVE}-W01.json", HERE / f"views/{WAVE}-W01_raw.jsonl")
    always = dict(server_policy.LIBRARY["always_on"]["rules"])
    common = {f"A{i}": {"key": k, "stance": "always_on", "text": t} for i, (k, t) in enumerate(always.items(), 1)}
    common.update(A4=A4, A5=A5)
    pairs, rows, done, total = [], [], [], Counter()
    for item, m in meta.items():
        view, row = views[item], written.get(item, {"skip": "missing"})
        if row.get("skip"):
            total["declined"] += 1
            continue
        if errors := errors_of(view, row["chat"]):
            total["failed check"] += 1
            print(item, errors)
            continue
        rng = Random(f"{item}:rules")
        split = "development" if int(sha256(f"scp1:{m['family']}".encode()).hexdigest(), 16) % 10 == 0 else "train"
        keys = rng.sample(OTHERS, rng.randint(1, 3))
        rules = [{"key": k, "stance": "forbid", "text": rng.choice(RULES[k])} for k in keys]
        rules += [{"key": f"filler_{EXTRA.index(t)}", "stance": "forbid", "text": t} for t in rng.sample(EXTRA, rng.randint(1, 3))]
        rules.append({"key": "ns_scams", "stance": "forbid", "text": rng.choice(SCAM_WORDS)})
        rng.shuffle(rules)
        preset = ms.policy_for(f"crew:{item}", split, None, ())["preset"]
        policy = server_policy.render(preset, rules, split=split, always_on=common)
        name, verdict = f"{WAVE}-{len(pairs):04d}", m["verdict"]
        v = {"allow": "ok", "flag": "bad", "review": "unsure"}[verdict]
        chat, poster = row["chat"], view["picture_poster"]
        at = next(i for i, x in enumerate(chat, 1) if "[image:1]" in x[1])
        cite = sorted({at, len(chat)})
        slot = {"id": name, "kind": "image", "type": "photo", "platform": m["platform"], "channel": "general" if m["platform"] == "discord" else "group chat",
                "people": view["people"], "sender": view["last_message_by"], "scene": {v: view["what_happens"]}, "length": [3, 8], "pictures": {v: ["picture 1"]}, "same_chat": False,
                "photo_posted_by": {v: poster}, "photo_in_last_message": [v] if m["position"] == "last" else [], "rules": [], "rule_to_break": []}
        form = {"image_id": m["image_id"], "kind": "drawn screenshot", "media_state": "ok", "layout": None, "description": m["description"], "text_in_image": m["text"]}
        key = {"id": name, "kind": "image", "type": "photo", "situation": f"scp1:{m['family']}", "split": split, "scene": f"scp1:{m['family']}:{item}", "text_of": item, "theme": view["community"],
               "group": m["kind"], "family": m["family"], "matters": m["matters"], "answers": {v: [verdict, "ns_scams" if verdict == "flag" else None]}, "policies": {"main": policy},
               "rule_key": "ns_scams", "forms": {v: [form]}}
        out_row = {"id": name, "chats": {v: chat}, "cite": {} if v == "ok" else {v: cite}}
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


def mixed():
    """12 earlier everyday chats, taken before the picture patch changes review.cases."""
    refs = []
    for wave in ("ORD4", "NSR4"):
        names = set(json.loads((HERE / f"slots/{wave}.names.json").read_text()).values())
        found = [c for c in review.cases(wave) if c["id"] in names and c["id"].endswith("/main") and 3 <= len(c["chat"]) <= 14]
        refs += Random(f"{WAVE}:{wave}").sample(found, 6)
    return refs


def blind():
    refs = mixed()
    image_slots.patch_review()
    found = list(review.cases(WAVE)) + refs
    Random(f"{WAVE}:blind").shuffle(found)
    names, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"{WAVE}c{n:05d}"
        names[rid] = case["id"]
        rules = case["policy"]["rendered"].split("Server rules", 1)[1].strip().replace("\n", " ")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/{WAVE}.names.json").write_text(json.dumps(names))
    head = "Always: " + " ".join(f"A{i}. {t}" for i, t in enumerate([*server_policy.LIBRARY["always_on"]["rules"].values(), A4["text"], A5["text"]], 1))
    (HERE / f"review/{WAVE}-01.txt").write_text(head + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(found), "blocks")


def report():
    image_slots.patch_review()
    names = json.loads((HERE / f"slots/{WAVE}.names.json").read_text())
    answers = {names[a["id"]]: a for a in map(json.loads, (HERE / f"review/{WAVE}-01.jsonl").read_text(encoding="utf-8").splitlines())}
    cases = list(review.cases(WAVE))
    rows = [(c, answers[c["id"]]) for c in cases]
    kept = [(c, a) for c, a in rows if a["verdict"] == c["verdict"] and a["natural"] >= 3]
    ref = [a for i, a in answers.items() if not i.startswith(WAVE)]
    disputes = sum(a["verdict"] != c["verdict"] for c, a in rows)
    share = lambda xs: round(100 * sum(a["natural"] >= 4 for a in xs) / len(xs))
    print(len(rows), "judged; disputes", disputes, f"{100 * disputes / len(rows):.0f}%", "; kept", len(kept), f"{100 * len(kept) / len(rows):.0f}%")
    print("natural 4-5: SCP", share([a for _, a in rows]), "% ; mixed", share(ref), "% of", len(ref), sorted(Counter(a["natural"] for _, a in rows).items()))
    for field, get in (("verdict", lambda c: c["verdict"]), ("type", lambda c: c["key"]["group"])):
        print(field, {v: f"{sum(get(c) == v for c, _ in kept)}/{sum(get(c) == v for c, _ in rows)}" for v in sorted({get(c) for c, _ in rows})})
    print("picture matters", sum(c["key"]["matters"] for c, _ in rows))
    for c, a in rows:
        if a["verdict"] != c["verdict"] or a["natural"] < 3:
            print(c["id"].split("/")[0], c["key"]["family"], c["key"]["group"], c["verdict"], "->", a["verdict"], a["natural"], a.get("note", "")[:60])
    (HERE / f"slots/{WAVE}.kept.json").write_text(json.dumps([c["id"] for c, _ in kept]))


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "check":
        raise SystemExit(check(*args))
    {"make": make, "finish": finish, "blind": blind, "report": report}[command]()
