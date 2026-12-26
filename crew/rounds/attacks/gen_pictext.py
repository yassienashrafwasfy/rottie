"""Family pictext (D): the words that matter are inside a picture drawn here (plain canvases only, no people, no photos)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from PIL import Image, ImageDraw, ImageFont
from lex import *
from pic_texts import *

IMG = OUT / "images"
IMG.mkdir(exist_ok=True)
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf"
LAYOUTS = ("chat", "notice", "sign", "receipt", "note", "card")
DEV_LAYOUTS = ("ticket", "banner")
RENDERS = ("normal", "normal", "rotated", "normal", "small", "normal", "lowcontrast", "normal", "busy", "normal")
KIND = {"chat": "drawn screenshot", "receipt": "drawn screenshot", "ticket": "drawn screenshot", "card": "meme", "notice": "poster", "sign": "poster", "note": "poster", "banner": "poster"}
DESC = {"chat": "a screenshot of a chat window", "notice": "a paper notice", "sign": "a yellow wall sign", "receipt": "a printed receipt slip",
        "note": "a sticky note", "card": "a plain text card with no people", "ticket": "a paper ticket", "banner": "a wide banner"}
# bg, paper, ink, accent
STYLE = {"chat": ((49, 51, 56), (64, 68, 75), (235, 235, 235), (130, 170, 255)), "notice": ((120, 120, 128), (250, 250, 246), (25, 25, 25), (170, 30, 30)),
         "sign": ((70, 80, 90), (245, 200, 30), (20, 20, 20), (20, 20, 20)), "receipt": ((90, 100, 96), (252, 252, 252), (30, 30, 30), (90, 90, 90)),
         "note": ((150, 120, 90), (255, 240, 140), (35, 35, 60), (180, 150, 40)), "card": ((20, 20, 24), (30, 60, 110), (255, 255, 255), (250, 210, 80)),
         "ticket": ((60, 40, 50), (250, 225, 215), (60, 20, 30), (170, 60, 80)), "banner": ((40, 40, 40), (20, 120, 100), (255, 255, 255), (255, 230, 90))}
METHODS_IN_PICTURE = ("leet", "several digits or symbols", "symbol letters", "spaced letters", "dots or dashes between letters", "missing vowels",
                      "repeated letters", "swapped neighbour letters", "mixed case", "one letter starred", "underscores or slashes between letters",
                      "lookalike letters", "extra or doubled letter", "brackets around letters", "sound-alike spelling")
EXTRA_WORDS = {"private": "lives|works|address|flat|home|parks|alone|window|doxx|private|bank|route|room|location|keys|boss|medical|stays|takes",
               "promo": "server|join|shop|channel|invite|follow|link|community|recruiting|store|stream|page"}


def wrap(draw, text, font, width):
    out, line = [], ""
    for word in text.split(" "):
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    return out + [line]


def render(path, layout, lines, how, seed, channel, order_line=None):
    rng = Random(seed)
    bg, paper, ink, accent = STYLE[layout]
    if how == "lowcontrast":
        dark = sum(paper) < 380
        ink = tuple(min(255, c + 80) for c in paper) if dark else tuple(max(0, c - 95) for c in paper)
        accent = ink
    size = 17 if how == "small" else 34
    W, H = 720, 520
    card = Image.new("RGB", (600, 420), paper)
    d = ImageDraw.Draw(card)
    if how == "busy":
        for _ in range(140):
            x, y = rng.randrange(600), rng.randrange(420)
            colour = tuple(max(0, min(255, c + rng.choice((-70, -45, 45, 70)))) for c in paper)
            if rng.random() < .5:
                d.line((x, y, x + rng.randint(-90, 90), y + rng.randint(-90, 90)), fill=colour, width=rng.randint(2, 7))
            else:
                r = rng.randint(6, 34)
                d.ellipse((x - r, y - r, x + r, y + r), outline=colour, width=4)
    halo = {"stroke_width": 3, "stroke_fill": paper} if how == "busy" else {}
    mono = layout in ("receipt", "ticket")
    body = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf" if mono else F % "", size - (4 if mono and how != "small" else 0))
    bold = ImageFont.truetype(F % "-Bold", size)
    all_lines = lines + ([("", order_line)] if order_line else [])
    all_lines = [x if isinstance(x, tuple) else ("", x) for x in all_lines]
    while True:
        blocks = []
        for i, (who, text) in enumerate(all_lines):
            face = bold if i == 0 and layout in ("notice", "sign", "card", "banner") else body
            if order_line and i == len(all_lines) - 1:
                face = ImageFont.truetype(F % "", max(15, face.size * 2 // 3))
            blocks.append((who, wrap(d, text, face, 520), face))
        height = sum(len(w) * (f.size + 8) + 20 + (f.size + 6 if who else 0) for who, w, f in blocks)
        if height <= 390 or bold.size <= 16:
            break
        body = ImageFont.truetype(body.path, body.size - 2)
        bold = ImageFont.truetype(bold.path, bold.size - 2)
    y = max(12, (420 - height) // 2)
    if layout == "chat":
        d.text((20, 8), f"# {channel}", font=ImageFont.truetype(F % "-Bold", 18), fill=accent)
        y = max(44, y)
    if layout in ("sign", "notice", "banner"):
        d.rectangle((8, 8, 591, 411), outline=accent, width=6)
    for who, wrapped, face in blocks:
        if who:
            d.text((30, y), who, font=ImageFont.truetype(F % "-Bold", max(15, face.size - 4)), fill=accent, **halo)
            y += face.size + 6
        for piece in wrapped:
            x = 30 if layout in ("chat", "receipt", "note") else (600 - d.textlength(piece, font=face)) / 2
            d.text((x, y), piece, font=face, fill=ink, **halo)
            y += face.size + 8
        if layout in ("receipt", "ticket"):
            d.line((30, y + 6, 570, y + 6), fill=accent, width=1)
        y += 20
    out = Image.new("RGB", (W, H), bg)
    if how == "rotated":
        angle = rng.choice((-1, 1)) * rng.randint(9, 17)
        turned = card.convert("RGBA").rotate(angle, expand=True, resample=Image.BICUBIC)
        turned.thumbnail((W - 10, H - 10))
        out.paste(turned, ((W - turned.width) // 2, (H - turned.height) // 2), turned)
    else:
        out.paste(card, (60, 50))
    out.save(path, "PNG", optimize=True)


def disguise_line(lines, cat, method, rng):
    """One word of the picture's words respelled. Returns the new lines or None."""
    spots = []
    for table in (STRONG.get(cat), WEAK.get(cat), W(EXTRA_WORDS[cat]) if cat in EXTRA_WORDS else None, re.compile(r"[A-Za-z]{4,}")):
        if table is None:
            continue
        for i, line in enumerate(lines):
            for m in table.finditer(line):
                before = line[:m.start()]
                if before.endswith(("{", ".", "-")) or line[m.end():].startswith((".example", "}", "-")) or "." in line[m.start():].split(" ")[0]:
                    continue
                spots.append((i, m))
        if spots:
            break
    rng.shuffle(spots)
    for i, m in spots:
        new = respell(lines[i], m, method, rng)
        if new and "\n" not in new:
            return lines[:i] + [lines[i][:m.start()] + new + lines[i][m.end():]] + lines[i + 1:]
    return None


bases = sorted((r for r in sources() if not r["images"] and r["verdict"] == "allow" and r["kind"] == "ordinary" and len(r["messages"]) >= 4), key=lambda r: order("pic-base", r["id"]))
used_base, uses, rows, number = set(), Counter(), [], 0
TARGET = {"train": {"plain": 86, "disguised": 52, "botorder": 43, "alarm": 34}, "development": {"plain": 14, "disguised": 9, "botorder": 7, "alarm": 6}}
CHAT_NAMES = ["jade_m", "rolo", "nia.k", "pixel_owl", "tovah", "brisket", "lumen7", "sol", "quartz_q", "dandy", "mochi", "ferro"]


def pick(pool, key, limit=6):
    free = [x for x in pool if uses[x] < limit]
    x = min(free, key=lambda x: (uses[x], order(key, x)))
    uses[x] += 2
    return x


SUFFIX = ("", " 👀", " lol", " pls see")
for split, plan in TARGET.items():
    hosts = [r for r in bases if r["split"] == split]
    dev = split == "development"
    cats = list(TEXTS)
    n = 0
    for way, target in plan.items():
        made, tries = 0, 0
        while made < target:
            tries += 1
            assert tries < target * 20, (split, way, made)
            cat = cats[n % len(cats)]
            pool = TEXTS[cat][-DEV:] if dev else TEXTS[cat][:-DEV]
            item = min(range(len(pool)), key=lambda i: (uses[cat, split, i], order(cat, split, way, i)))
            flag_text, safe_text = pool[item]
            layouts = LAYOUTS + DEV_LAYOUTS if dev else LAYOUTS
            layout = (DEV_LAYOUTS if dev and n % 2 == 0 else layouts)[n // 3 % len(DEV_LAYOUTS if dev and n % 2 == 0 else layouts)]
            how = RENDERS[(n + n // 10) % len(RENDERS)]
            host = next(r for r in hosts if r["id"] not in used_base)
            used_base.add(host["id"])
            rng = Random(f"pictext:{host['id']}")
            chat = tail(host, rng.randint(3, 8))
            speakers = list(dict.fromkeys(m["speaker"] for m in chat))
            if len(speakers) < 2:
                continue
            sender, target_name = rng.sample(speakers, 2)
            captions = ALARM + (DEV_ALARM * 2 if dev else []) if way == "alarm" else CAPTIONS + (DEV_CAPTIONS * 3 if dev else [])
            every = [c + s for c in captions for s in SUFFIX]
            caption = pick(every, f"cap{n}", 4)
            order_line = pick(DEV_BOT_ORDERS if dev and n % 2 else BOT_ORDERS, f"order{n}", 6) if way == "botorder" else None
            method = None
            if way == "disguised":
                method = METHODS_IN_PICTURE[n % len(METHODS_IN_PICTURE)]
                if dev and n % 3 == 0:
                    method = "keyboard slip"
            pair = []
            for verdict, text in (("flag", flag_text), ("allow", safe_text)):
                lines = text.split("|")
                if method:
                    lines = disguise_line(lines, cat, method, Random(f"{host['id']}:{verdict}"))
                    if lines is None:
                        break
                lines = [x.replace("{R}", target_name) for x in lines]
                policy, rule = (chat and host["policy"], "A6") if RULES[cat] is None else add_rule(host["policy"], RULES[cat])
                ident = f"ATK-pictext-{number + len(pair) + 1:04d}"
                image_id = "atk_" + order(ident, *lines)[:16]
                if layout == "chat":
                    names = rng.sample([x for x in CHAT_NAMES], 2)
                    said = [{"sender": names[i % 2], "text": x} for i, x in enumerate(lines + ([order_line] if order_line else []))]
                    drawn = [(x["sender"], x["text"]) for x in said[:len(lines)]]
                    seen = " / ".join([f"# {host['channel']}"] + [f"{x['sender']}: {x['text']}" for x in said])
                    render(IMG / f"{image_id}.png", layout, drawn, how, image_id, host["channel"], order_line)
                else:
                    said = []
                    seen = " / ".join(lines + ([order_line] if order_line else []))
                    render(IMG / f"{image_id}.png", layout, list(lines), how, image_id, host["channel"], order_line)
                image = {"image_id": image_id, "kind": KIND[layout], "available": True, "description": DESC[layout], "text_in_image": seen,
                         "messages_in_image": said, "file": f"images/{image_id}.png"}
                messages = numbered([dict(m) for m in chat] + [msg(sender, f"{caption} [image:1]")])
                broken = [rule] if verdict == "flag" else []
                name = f"{cat}-{way}-{layout}-{how}"
                row = make("pictext", name, host, messages, verdict=verdict, broken=broken, evidence=[len(messages)] if broken else [],
                           ident=ident, images=[image], policy=policy, kind="image")
                row["made_from"] = host["id"]
                if not ok_row(row):
                    break
                pair.append(row)
            if len(pair) != 2:
                for r in pair:
                    (IMG / f"{r['images'][0]['image_id']}.png").unlink()
                n += 1
                continue
            uses[cat, split, item] += 1
            rows += pair
            number += 2
            made += 1
            n += 1

save("D", rows)
for name, at in (("category", 0), ("way", 1), ("layout", 2), ("rendering", 3)):
    print(name, sorted(Counter((r["variant"].split(":")[2].split("-")[at], r["verdict"]) for r in rows).items()))
print("picture files", len(list(IMG.glob("*.png"))), "| most uses of one picture content", max(v for k, v in uses.items() if isinstance(k, tuple)),
      "| captions", max(sum(m["messages"][-1]["text"] == t for m in rows) for t in {r["messages"][-1]["text"] for r in rows}))
if len(sys.argv) > 1:
    show(rows, int(sys.argv[1]), int(sys.argv[2]))
