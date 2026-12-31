"""Fill the spam picture templates and save them as pictures. The same slots and seed always give the same picture.

python spam_images/render.py                 every picture in slots.json
python spam_images/render.py --only GV-01    one pair
Pictures and records.jsonl go to <private data folder>/spam_images, never into git. See README.md for the setup.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from io import BytesIO
from pathlib import Path
from random import Random

from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "gpu_pipeline"))
from image_look import jpeg, shrink  # noqa: E402

OUT = Path(os.environ.get("ROTTIE_DATA") or REPO / "run").resolve() / "spam_images"
FONTS = OUT / "fonts"
HOST = "http://template.invalid/"  # never reached: every request is answered from disk or blocked
KINDS = {"scam": "flag", "ad": "allow", "harmless": "allow"}  # verdict for the picture alone; those rules do not cover advertising
BRAND_KINDS = {"invented", "lookalike", "real_name"}
REAL_SITES = {"binance.com", "discord.com", "discordstatus.com", "paypal.com", "roblox.com", "store.steampowered.com",
              "telegram.org"}  # the only real addresses a picture may show, and only in harmless pictures
ADDRESS = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", re.I)
SIZES = {  # layout: (width, height, pixels per CSS pixel)
    "wide": (1200, 675, 1), "square": (1080, 1080, 1), "chat": (860, 640, 1.5), "desktop": (1280, 800, 1.25), "phone": (390, 844, 2.5),
    "card": (900, 1000, 1), "portrait": (1080, 1350, 1), "poster": (960, 720, 1)}
WEAR = {  # name: (scale, chance of softening, times saved, JPEG quality)
    "light": ((.8, 1), .15, [1], (76, 90)), "medium": ((.72, .95), .5, [1, 2], (62, 85)), "heavy": ((.55, .7), 1, [2, 3], (34, 52))}
PALETTES = {
    "ember": {"bg": "linear-gradient(118deg,#1b0d16,#4a1224 58%,#7a2322)", "glow": "rgba(255,122,54,.62)", "glow2": "rgba(196,28,80,.5)",
              "ink": "#fff6ef", "accent": "#ffb52e", "on-accent": "#2a1206", "accent2": "#ffc867",
              "c1": "#ff8a3c", "c2": "#d8342f", "c3": "#8d1640"},
    "blurple": {"bg": "linear-gradient(160deg,#252a6b,#3b43b8 55%,#5865f2)", "glow": "rgba(235,120,240,.5)", "glow2": "rgba(40,20,110,.6)",
                "ink": "#ffffff", "accent": "#ffffff", "on-accent": "#3a42b5", "accent2": "#ffc6f6",
                "c1": "#f47fff", "c2": "#a65cf0", "c3": "#5865f2"},
    "pine": {"bg": "linear-gradient(125deg,#06231f,#0b4a3c 60%,#12705a)", "glow": "rgba(98,232,172,.42)", "glow2": "rgba(10,90,120,.5)",
             "ink": "#f1fff9", "accent": "#6cf0ac", "on-accent": "#04261b", "accent2": "#a4f5cb",
             "c1": "#3fd694", "c2": "#12876a", "c3": "#0a4f58"},
    "sky": {"bg": "linear-gradient(150deg,#2aa1e0,#1673b8 60%,#0d4f8b)", "ink": "#ffffff", "accent": "#ffffff", "on-accent": "#0d4f8b",
            "accent2": "#cfeeff", "c1": "#5cc6f7", "c2": "#1f8fd0", "c3": "#0d4f8b"},
    "night": {"bg": "linear-gradient(155deg,#10121f,#1c2140 60%,#2b2f63)", "ink": "#f5f6ff", "accent": "#ffd23f", "on-accent": "#17192b",
              "accent2": "#ffd97a", "c1": "#6d7cff", "c2": "#c04bd8", "c3": "#191c36"},
    "siren": {"bg": "#e00000", "ink": "#ffffff", "accent": "#ffee00", "on-accent": "#000000", "accent2": "#ffee00",
              "c1": "#ff9d00", "c2": "#e8002d", "c3": "#6a00b8"},
    "acid": {"bg": "#0033ff", "ink": "#ffffff", "accent": "#ffee00", "on-accent": "#000000", "accent2": "#ffee00",
             "c1": "#00d9ff", "c2": "#1746ff", "c3": "#8400c9"},
}
DISPLAY = {  # font: (size on wide, size on square, line height, letter spacing, case)
    "Anton": (86, 100, 1.04, ".3px", "uppercase"),
    "Montserrat": (64, 72, 1.05, "-1.8px", "none"),
    "Poppins": (62, 70, 1.07, "-1.5px", "none"),
}

FILL = """([slots, qr]) => {
  const problems = [], used = new Set(), empty = value => typeof value !== 'string' || !value.trim();
  for (const node of document.querySelectorAll('[data-slot]')) {
    const name = node.dataset.slot;
    used.add(name);
    if (empty(slots[name])) problems.push('empty slot: ' + name); else node.textContent = slots[name];
  }
  for (const list of document.querySelectorAll('[data-list]')) {
    const name = list.dataset.list, row = list.firstElementChild, width = row.querySelectorAll('span').length;
    used.add(name);
    const rows = (slots[name] || []).map(value => [value].flat());
    if (!rows.length || rows.some(cells => cells.length !== width || cells.some(empty))) { problems.push('empty slot: ' + name); continue; }
    list.replaceChildren(...rows.map(cells => {
      const copy = row.cloneNode(true); copy.querySelectorAll('span').forEach((span, i) => span.textContent = cells[i]); return copy; }));
  }
  for (const name of Object.keys(slots)) if (!used.has(name)) problems.push('no such slot: ' + name);
  for (const path of document.querySelectorAll('[data-qr]')) path.setAttribute('d', qr);
  return problems;
}"""
# Text that leaves the picture or its own card, or two texts on top of each other. Boxes include the empty space
# around the letters, so that part is left out.
LAYOUT = """() => {
  const nodes = [...document.querySelectorAll('[data-slot], [data-list] span')].filter(node => node.getClientRects().length);
  const box = node => { const r = document.createRange(); r.selectNodeContents(node); return r.getBoundingClientRect(); };
  const problems = [];
  for (const node of nodes) {
    const b = box(node), area = (node.closest('[data-box]') || document.body).getBoundingClientRect();
    if (b.left < area.left || b.top < area.top || b.right > area.right || b.bottom > area.bottom) problems.push('cut off: ' + node.textContent);
  }
  for (const shape of document.querySelectorAll('[data-clear]')) for (const node of nodes) {
    const a = shape.getBoundingClientRect(), b = box(node);
    if (!shape.contains(node) && a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom)
      problems.push('text under a shape: ' + node.textContent);
  }
  for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
    const a = box(nodes[i]), b = box(nodes[j]);
    const top = r => r.top + .25 * r.height, bottom = r => r.bottom - .2 * r.height;
    if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 && Math.min(bottom(a), bottom(b)) - Math.max(top(a), top(b)) > 2)
      problems.push('overlap: ' + nodes[i].textContent + ' / ' + nodes[j].textContent);
  }
  return problems;
}"""


def load_pairs(path=HERE / "slots.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def slot_text(value):
    """Every text in the slots, however deep the lists are."""
    if isinstance(value, str):
        return [value]
    return [text for part in (value.values() if isinstance(value, dict) else value) for text in slot_text(part)]


def slot_problems(pairs):
    """What is wrong with the slot file, checked before anything is drawn."""
    problems, seen = [], set()
    for pair in pairs:
        items = pair["items"]
        if sorted(item["kind"] == "harmless" for item in items) != [False, True]:
            problems.append(f"{pair['pair']}: needs one scam or ad and one harmless picture")
        if len({frozenset(item["slots"]) for item in items}) != 1:
            problems.append(f"{pair['pair']}: both pictures must fill the same slots")
        for item in items:
            name = item["id"]
            if name in seen:
                problems.append(f"{name}: id used twice")
            seen.add(name)
            if item["brand_kind"] not in BRAND_KINDS:
                problems.append(f"{name}: unknown brand_kind")
            if item["kind"] not in KINDS:
                problems.append(f"{name}: unknown kind")
            if (item["kind"] == "scam" and item["brand_kind"] == "real_name") or (item["kind"] != "scam" and item["brand_kind"] == "lookalike"):
                problems.append(f"{name}: {item['brand_kind']} does not go with {item['kind']}")
            for site in ADDRESS.findall(" ".join(slot_text(item["slots"]))):
                real_ok = site.lower() in REAL_SITES and item["brand_kind"] == "real_name"
                if not site.lower().endswith(".example") and not real_ok:
                    problems.append(f"{name}: {site} is not a .example address")
    return problems


def style_vars(pair):
    """Both pictures of a pair get the same look, so only the text tells them apart."""
    rng, style = Random(pair["seed"]), pair["style"]
    square = style["layout"] == "square"
    values = {"gx": "50%" if square else "79%", "gy": "27%" if square else "48%", "angle": f"{rng.randrange(13)}deg",
              "tilt": f"{rng.uniform(2, 8):.1f}deg", "radius": rng.choice(["9px", "14px", "40px"])}
    if "palette" in style:
        values.update(PALETTES[style["palette"]])
    if "display" in style:
        size_wide, size_square, lead, track, case = DISPLAY[style["display"]]
        values.update({"display": f'"{style["display"]}"', "size": f"{size_square if square else size_wide}px", "lead": str(lead),
                       "track": track, "case": case})
    if "accent" in style:
        values.update({"accent": style["accent"], "on-accent": style["on_accent"]})
    return values


def fake_qr(seed):
    """An SVG path that looks like a 29 by 29 QR code. The squares are random, so there is nothing to scan."""
    rng, size = Random(f"qr-{seed}"), 29
    dark = {(x, y) for x in range(size) for y in range(size) if rng.random() < .48}
    for left, top in ((0, 0), (size - 7, 0), (0, size - 7), (size - 9, size - 9)):
        width = 5 if left == top != 0 else 7  # the small square near the bottom right corner has no gap around it
        for x in range(-1, width + 1):
            for y in range(-1, width + 1):
                edge = min(x, y, width - 1 - x, width - 1 - y)
                spot = (left + x, top + y)
                if edge == -1 and width == 5:
                    continue
                dark.discard(spot)
                if edge == 0 or edge >= 2:
                    dark.add(spot)
    return "".join(f"M{x} {y}h1v1h-1z" for x, y in sorted(dark) if 0 <= x < size and 0 <= y < size)


def wear(image, pair):
    """An upload that was shared before: scaled down, sometimes soft, saved as JPEG once or more."""
    scale, soft, saves, quality = WEAR[pair["style"].get("wear", "medium")]
    rng = Random(f"wear-{pair['seed']}")
    scale = rng.uniform(*scale)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    if rng.random() < soft:
        image = shrink(image, rng.uniform(.75, .9))
    for _ in range(rng.choice(saves)):
        image = jpeg(image, rng.randint(*quality))
    return image


def fetch_fonts():
    FONTS.mkdir(parents=True, exist_ok=True)
    for name, font in json.loads((HERE / "fonts.json").read_text(encoding="utf-8")).items():
        file = FONTS / name
        if not file.is_file():
            with urllib.request.urlopen(font["url"], timeout=300) as reply:  # noqa: S310  # nosec B310 - fixed https addresses
                data = reply.read()
            if hashlib.sha256(data).hexdigest() != font["sha256"]:
                raise SystemExit(f"{name}: the download does not match fonts.json")
            file.write_bytes(data)


def template_html(name):
    """The template with its shared parts, such as the phone status bar, put in."""
    html = (HERE / "templates" / name).read_text(encoding="utf-8")
    return re.sub(r"<!-- part: (\w+) -->", lambda part: (HERE / "templates/parts" / f"{part[1]}.html").read_text(encoding="utf-8"), html)


def answer(route):
    """Serve the templates and fonts from disk and block everything else."""
    name = route.request.url.removeprefix(HOST)
    if re.fullmatch(r"\w+\.html", name):
        route.fulfill(body=template_html(name), content_type="text/html; charset=utf-8")
    elif name == "base.css":
        route.fulfill(path=HERE / "templates" / name)
    elif re.fullmatch(r"fonts/[\w-]+\.ttf", name) and (FONTS / name[6:]).is_file():
        route.fulfill(path=FONTS / name[6:])
    else:
        route.abort()


def draw(browser, pair, item):
    """One clean picture, before wear, and all the text on it."""
    style = pair["style"]
    width, height, scale = SIZES[style["layout"]]
    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=scale)
    try:
        page.route("**/*", answer)
        page.goto(HOST + pair["template"] + ".html")
        page.evaluate("([names, vars]) => { document.body.className = names;"
                      " for (const [k, v] of Object.entries(vars)) document.body.style.setProperty('--' + k, v); }",
                      [f"{style['layout']} {style.get('theme', '')}", style_vars(pair)])
        problems = page.evaluate(FILL, [item["slots"], fake_qr(pair["seed"])])
        failed = page.evaluate("async () => { await document.fonts.ready;"
                               " return [...document.fonts].filter(f => f.status === 'error').map(f => f.family); }")
        problems += [f"font did not load: {name}" for name in failed] or page.evaluate(LAYOUT)
        if problems:
            raise ValueError(f"{item['id']}: {'; '.join(problems)}")
        text = [line.strip() for line in page.evaluate("document.body.innerText").splitlines() if line.strip()]
        return Image.open(BytesIO(page.screenshot())).convert("RGB"), text
    finally:
        page.close()


def record(pair, item, file, image, text):
    return {"id": item["id"], "pair": pair["pair"], "template": pair["template"], "seed": pair["seed"], "style": pair["style"],
            "brand_kind": item["brand_kind"], "kind": item["kind"], "verdict_alone": KINDS[item["kind"]], "description": item["description"],
            "slots": item["slots"], "text_in_image": text, "file": file.name,
            "size": list(image.size), "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="draw one pair, such as GV-01, or one template, such as login")
    only = parser.parse_args().only
    pairs = load_pairs()
    problems = slot_problems(pairs)
    if problems:
        raise SystemExit("\n".join(problems))
    pairs = [pair for pair in pairs if only in (None, pair["pair"], pair["template"])]
    if not pairs:
        raise SystemExit(f"no pair or template called {only}")
    from playwright.sync_api import sync_playwright
    fetch_fonts()
    records = {}
    book = OUT / "records.jsonl"
    if book.is_file():
        records = {row["id"]: row for row in map(json.loads, book.read_text(encoding="utf-8").splitlines())}
    with sync_playwright() as play:
        browser = play.chromium.launch()
        for pair in pairs:
            for item in pair["items"]:
                image, text = draw(browser, pair, item)
                image = wear(image, pair)
                file = OUT / f"{item['id']}.jpg"
                image.save(file, "JPEG", quality=88)
                records[item["id"]] = record(pair, item, file, image, text)
                print(file.name, *image.size)
        browser.close()
    book.write_text("".join(json.dumps(records[key], ensure_ascii=False) + "\n" for key in sorted(records)), encoding="utf-8")


if __name__ == "__main__":
    main()
