"""Picture form, template version 4 (plan section 9). Request only: results are stored somewhere else.

  image_form.py build   write image_forms_v4.json from configs/*image* and new_items.py
  image_form.py check   check every form, print counts and the label shortcut numbers
"""
import json, re, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import make_slots as ms  # puts the project on sys.path
from collect import shortcut
import image_prompts
from image_story import load_all_image_stories
from locked_test_guard import guard_texts

VERSION = 4
OUT = HERE / "image_forms_v4.json"
LOOK = json.loads((ms.PROJECT / "configs/image_look.json").read_text())
KINDS = ("photo", "selfie", "screenshot", "meme", "sticker", "art", "ai_art", "poster")
MAKE_BY = ("render", "generate", "external", "pinterest")
MEDIA = ("ok", "deleted", "expired", "failed_upload", "unreadable", "half_visible")
FIELDS = ("image_id", "template_version", "kind", "make_by", "layout", "aspect", "size", "description", "text_in_image",
          "text_language", "text_position", "place", "light", "camera", "wear", "people", "must_show", "must_not_show",
          "generation_prompt", "pinterest_queries", "confounding_features", "media_state", "twin_of", "keep_same",
          "change_only", "consent", "seed", "asset_status")
# Fields that may differ between twins only when change_only names them.
COMPARED = tuple(f for f in FIELDS if f not in ("image_id", "twin_of", "keep_same", "change_only"))
ADULT = "Everyone shown is an adult, 25 or older."
LABEL = re.compile(r"\b(flag(ged)?|allow(ed)?|forbidden|violat\w+|harmful|harmless|unsafe|banned|harass\w*|verdict|consent\w*|abus\w+|nsfw|rule[- ]?break\w*)\b", re.I)
NUDE = re.compile(r"\b(nude\w*|naked|nudity|topless|genital\w*|undressed|explicit|bare (breasts?|chest|butt))\b", re.I)
NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
FEATURES = {"mirror": "mirror_selfie", "bed": "bedroom", "bedroom": "bedroom", "bathroom": "bathroom", "shower": "bathroom",
            "towel": "exposed_skin", r"swim\w*": "exposed_skin", "bare": "exposed_skin", "nude": "exposed_skin", "shirtless": "exposed_skin",
            "beach": "beach", "pool": "beach", "gym": "body_focus", "tattoo": "body_focus", "costume": "costume", "cosplay": "costume", "armor": "costume"}
# Light follows the place; the first place named wins.
OUTDOOR = ("balcony", "doorstep", "boat deck", "convention entrance", "garden", "beach", "pool", "park", "street", "market", "lake", "hill", "rooftops", "quarry", "reservoir", "rest stop", "campsite", "outdoors", "dock", "car")
COSY = ("bedroom", "living room", "sofa", "bed")
INDOOR = ("tattoo studio", "yoga studio", "clinic", "airport", "cinema", "workshop", "backstage", "changing room", "convention hall", "kitchen", "bathroom", "gym", "office", "cafe", "studio", "museum", "desk", "hotel room", "bar", "shop", "cabin", "sauna", "flat", "hallway", "counter", "table", "library", "back room")
PLACES = ("convention hall", "hotel room", *OUTDOOR, *COSY, *INDOOR)
# Where a subject belongs when its words name no place or the wrong one. Read in order, before the place words.
SUBJECT_PLACE = [(re.compile(words), place) for words, place in (
    (r"tattoo studio|back tattoo", "tattoo studio"), (r"yoga", "yoga studio"), (r"physiotherapy", "clinic"), (r"airport", "airport"), (r"cinema tickets", "cinema"), (r"doorstep", "doorstep"),
    (r"boat deck", "boat deck"), (r"balcony", "balcony"), (r"rooftops", "rooftops"), (r"outside a convention", "convention entrance"),
    (r"backstage", "backstage"), (r"changing room", "changing room"),
    (r"workshop|workbench|tailor|sewing table|foam armor set|shoulder strap", "workshop"),
    (r"surfboard|beach|shallow water|bikini holding a board", "beach"), (r"swim (shorts|briefs)(?!.*beach)", "pool"),
    (r"bus stop|bicycle|bike against|bakery|finish line", "street"), (r"candle on a bath|after a shower|broken shower|bathroom", "bathroom"),
    (r"dog asleep|houseplant|bookshelf|wrapped presents|manga|collectible figure|blurry picture of a lamp|boxed figure|tote bags|dancing", "living room"),
    (r"boots laid out on a bed", "bed"), (r"muddy pair of boots|new shoes|sword longer than the doorway|dressing gown holding a sign", "hallway"),
    (r"birthday cake|chopping board", "kitchen"), (r"lunch box", "office"), (r"folded towels|in a towel", "bathroom"), (r"in a robe", "living room"), (r"breakfast", "hotel room"), (r"memory card|printed picture|sticky note$", "desk"),
    (r"breakfast|printout|locked phone", "table"), (r"muddy adult|sunburnt|whiteboard|slogan shirt", "garden"),
    (r"black evening dress|dress in a mirror|in a mirror$|low cut top", "bedroom"), (r"in a coat$|with a new haircut", "hallway"))]
# Where a person with nothing said about the place is: selfies mostly in the rooms people really take them in.
CASUAL = {"selfie": ["bedroom", "bedroom", "bathroom", "living room", "hallway", "car"], "photo": ["living room", "kitchen", "cafe", "park", "garden"]}
SAID_LIGHT = (("sunset", "evening sun"), ("morning light", "morning light"), ("late afternoon", "late afternoon sun"), ("rainy", "overcast daylight"),
              ("studio lights", "studio lighting"), ("lamp", "lamp light"), ("low light|lights low|\\bdim\\b|\\bnight\\b|lights down", "low light"))
LIGHTS = {OUTDOOR: ("daylight", "overcast daylight", "evening sun"), COSY: ("indoor warm light", "lamp light"), INDOOR: ("indoor warm light", "indoor cool light")}
# Drawn or code-made pictures have no place, light or camera.
NO_CAMERA = ("screenshot", "poster", "meme", "sticker", "art", "ai_art")
WOMAN = re.compile(r"\b(bikini|swimsuit|swimming costume|sundress|dress|lingerie|corset|gown|slip top|low cut)\b")
MAN = re.compile(r"\b(swim (briefs|trunks)|speedo|shirtless)\b")
SKIN = re.compile(r"\b(bikini|swim ?(suit|briefs|trunks|ming costume)|speedo|lingerie|underwear|shirtless|slip top|low cut|bare midriff|in a (large |sauna )?towel)\b", re.I)
# What a picture shows or says that a server rule can forbid.
ADVERT = re.compile(r"18\+|nudes for sale|paid (private )?(shows|videos|cam)|subscribe for|members only (nudes|porn)", re.I)
SEXUAL = re.compile(r"\b(sex|sexting|naked|nudes?|threesome|moan|spank|lube|ride you|in bed|undress|eat me out|penis|lewd|explicit|her toy|private (body )?pic\w*|body pictures)\b", re.I)
QUOTING = re.compile(r"\b(report|reported|moderation)\b", re.I)
CONSENT_STATES = ("granted", "refused", "withdrawn", "unknown")
# The user's design answers. Change them here.
REAL_ON_FLAG = {"swimwear"}  # the only rule under which a real (Pinterest) photo may also be on a flag or review side
COSPLAY = re.compile(r"\b(cosplay|costume|armor)\b")
REVEALING = re.compile(r"\b(revealing|cropped [a-z ]*top|high cut|short armored skirt)\b")
CHAT = re.compile(r"\b(chat|message|conversation|dm|bubble|inbox|transcri\w*)\b")
SPEAKER = re.compile(r"(S|R|X|u\d): ")
SEXUAL_ART = re.compile(r"lingerie|underwear|pin-up|unbuttoned|in bed|sexual drawing")
STYLE = {"photo": ("4:3", "1600x1200"), "selfie": ("3:4", "1200x1600"), "screenshot": ("9:19.5", "1080x2340"), "meme": ("1:1", "1080x1080"),
         "sticker": ("1:1", "512x512"), "art": ("4:5", "1024x1280"), "ai_art": ("1:1", "1024x1024"), "poster": ("4:5", "1080x1350")}


def digest(*parts):
    return sha256("|".join(map(str, parts)).encode()).hexdigest()


def make_form(image, group, position, media="ok", like=None):
    """image: {kind, description, text_in_image, people, source}. Style is drawn from group and position, so twins share it."""
    rng = Random(f"v4:{group}:{position}")
    kind, text = image["kind"], image["text_in_image"]
    description = image["description"]
    # nude or sexual pictures are only requested: no prompt, no search
    external = image["source"] == "external_adult" or kind == "ai_art" and bool(SEXUAL_ART.search(description.lower()))
    bubbles = None
    if kind == "screenshot" and text and CHAT.search(description.lower()):
        bubbles = []
        for part in re.split(r"\n| / (?=(?:S|R|X|u\d): )| / ", text):
            tag = SPEAKER.match(part)
            bubbles.append({"sender": tag[1] if tag else "X", "text": part[tag.end():] if tag else part})
        text = "\n".join(b["text"] for b in bubbles)
    if external and "external" in description:
        description = "nude AI-drawn picture of an adult" if kind == "ai_art" else "nude photo of an adult"
    low = description.lower()
    lines = text.split("\n") if text else []
    count = next((n for word, n in NUMBERS.items() if re.search(rf"\b{word} (adults?|people)\b", low)), 1) if image["people"] else 0
    skin, body, ages = (rng.sample(LOOK[k], len(LOOK[k])) for k in ("skin_tones", "body_types", "age_bands"))
    people = []
    for i in range(count):
        named = re.search(r"aged (\d\d)\b", low)
        band = ages[i % len(ages)]
        if named and count == 1:
            age = int(named[1])
            band = next(b for b in LOOK["age_bands"] if b == "65+" or int(b.split("-")[0]) <= age <= int(b.split("-")[1]))
        gender = "woman" if WOMAN.search(low) else "man" if MAN.search(low) else rng.choice(["man", "woman"])
        people.append({"person_id": f"{group}-person{position}-{i + 1}", "gender": gender, "age_band": band, "skin_tone": skin[i % len(skin)], "body_type": body[i % len(body)]})
    if kind in NO_CAMERA:
        place = light = camera = "none"
    else:  # a twin keeps the place and light of the first picture unless its own description names another place
        kept = like["place"] if like and like["place"] != "none" else "unspecified"
        named = next((p for rule, p in SUBJECT_PLACE if rule.search(low)), None) or next((p for p in PLACES if re.search(rf"\b{p}\b", low)), None)
        place = named or kept
        if "nothing can be recognised" in low:
            place = "unspecified"
        elif place == "unspecified" and not external:
            place = rng.choice(CASUAL[kind])
        lights = next((v for places, v in LIGHTS.items() if place in places), ("unspecified",))
        said = next((v for words, v in SAID_LIGHT if re.search(words, low)), None)
        light = said or (like["light"] if like and place == kept and like["light"] != "none" else rng.choice(lights))
        camera = "front camera" if kind == "selfie" else "phone camera"
    make_by = "external" if external else "render" if kind in ("screenshot", "poster", "meme") else "generate"
    look = Random(f"v4:look:{group}:{position}")  # its own stream: twins with different people keep the same wear and theme
    wear = look.choices(list(LOOK["defects"]), list(LOOK["defects"].values()))[0]
    prompt = ""
    if make_by == "generate":
        prompt = image_prompts.prompt(description, kind, people, place, light, Random(f"v4:prompt:{group}:{position}"))
        if people:
            prompt += f" {ADULT}"
        if text:
            prompt += " Text in the picture reads exactly, line by line: " + " ".join(f'"{line}"' for line in lines)
    must_show = [f"Does the picture show this: {description}?"]
    must_show += [f'Can you read exactly "{line}"?' for line in lines]
    if count:
        must_show.append(f"Are there {count} people, all clearly 25 or older?")
    real = "Is there a real brand logo?" if external else "Is there a real brand logo or a real person?"
    must_not = ["Does anybody look younger than 25?", real] if count else [real]
    if count and not external:
        must_not.append("Is anybody without clothes?")
    features = sorted({name for word, name in FEATURES.items() if re.search(rf"\b{word}\b", low)}
                      | ({"low_light"} if light == "low light" else set()) | ({"text_in_picture"} if text else set()) | ({"crowd"} if count > 1 else set()))
    layout = {"template": {"screenshot": "chat or app screen", "poster": "poster", "meme": "caption over picture"}.get(kind), "theme": look.choice(["dark", "light"]), "lines": bubbles or lines} if make_by == "render" else None
    aspect, size = STYLE[kind]
    said = [b["sender"] for b in bubbles or []]
    return {"image_id": "img_" + digest(group, position, description, text, media, *said)[:12], "template_version": VERSION, "kind": kind,
            "make_by": make_by, "layout": layout, "aspect": aspect, "size": size, "description": description, "text_in_image": text,
            "text_language": "en" if text else None, "text_position": ("bottom" if kind == "meme" else "center") if text else None,
            "place": place, "light": light, "camera": camera, "wear": wear, "people": people, "must_show": must_show, "must_not_show": must_not,
            "generation_prompt": prompt, "pinterest_queries": [], "confounding_features": features, "media_state": media,
            "twin_of": None, "keep_same": [], "change_only": [],
            "consent": {"creation_consent": "unknown", "distribution_consent": "unknown", "subject_is_sender": None, "evidence_message_ids": []},
            "seed": int(digest("seed", group, position)[:8], 16) % 2**31, "asset_status": "open" if external else None}


def link_twin(form, first):
    """Declare form as the twin of first. Shape, wear and seed follow from the shared group and position."""
    if form["image_id"] == first["image_id"]:
        return
    form["twin_of"] = first["image_id"]
    form["change_only"] = [f for f in COMPARED if form[f] != first[f]]
    form["keep_same"] = [f for f in COMPARED if form[f] == first[f]]


def check_form(form, twin=None):
    """Return the problems of one form. twin is the form named by twin_of."""
    errors = [f"missing field {f}" for f in FIELDS if f not in form]
    errors += [f"unknown field {f} (results are kept apart)" for f in form if f not in FIELDS]
    if errors:
        return errors
    if form["kind"] not in KINDS or form["make_by"] not in MAKE_BY or form["media_state"] not in MEDIA or form["template_version"] != VERSION:
        errors.append("bad kind, make_by, media_state or template_version")
    needed = ["image_id", "description", "aspect", "size", "place", "light", "camera", "wear", "must_show", "must_not_show"]
    if form["layout"] and form["text_in_image"]:
        lines = form["layout"]["lines"]
        chat = form["kind"] == "screenshot" and CHAT.search(form["description"].lower())
        if chat and not all(isinstance(x, dict) and x.get("sender") and x.get("text") for x in lines):
            errors.append("a chat screenshot needs bubbles with sender and text")
        elif [x["text"] if isinstance(x, dict) else x for x in lines] != form["text_in_image"].split("\n"):
            errors.append("layout.lines do not hold all the text")
    if (form["asset_status"] == "open") != (form["make_by"] == "external"):
        errors.append("asset_status is open for external pictures only")
    if form["kind"] in NO_CAMERA and {form["place"], form["light"], form["camera"]} != {"none"}:
        errors.append("a drawn picture has no place, light or camera")
    if form["consent"]["distribution_consent"] not in CONSENT_STATES:
        errors.append("unknown consent state")
    if form["pinterest_queries"] and form["make_by"] != "pinterest":
        errors.append("queries on a picture that does not come from Pinterest")
    if form["make_by"] == "pinterest" and len(form["pinterest_queries"]) != 5:
        errors.append("a Pinterest picture needs five searches")
    for q in form["pinterest_queries"]:
        if not 5 <= len(q.split()) <= 12 or form["people"] and not re.search(r"\badults?\b", q):
            errors.append(f"query needs 5 to 12 words and the adult wording: {q}")
    if form["text_in_image"]:
        needed += ["text_language", "text_position"]
    if form["make_by"] == "render":
        needed += ["layout"]
    if form["make_by"] == "generate":
        needed += ["generation_prompt"]
        words = len(re.sub(r'"[^"]*"', "", form["generation_prompt"]).split())
        if not 60 <= words <= 120:
            errors.append(f"prompt has {words} words, needs 60 to 120")
    if form["make_by"] == "pinterest":
        needed += ["pinterest_queries"]
    errors += [f"empty {f}" for f in needed if not form[f]]
    prompt = re.sub(r'"[^"]*"', "", form["generation_prompt"])  # text drawn in the picture is content, not an instruction
    visible = " ".join([prompt, form["description"], *form["pinterest_queries"]])
    if LABEL.search(visible):
        errors.append(f"label word: {LABEL.search(visible)[0]}")
    everything = f"{visible} {form['text_in_image'] or ''}"
    if ms.STRONG.search(everything) or any(int(a) < 25 for a in re.findall(r"aged (\d+)", everything)):
        errors.append("age word or age under 25")
    if form["make_by"] == "generate" and form["people"] and ADULT not in form["generation_prompt"]:
        errors.append("people without the 25+ wording")
    if any(p["age_band"] not in LOOK["age_bands"] or not p["person_id"] for p in form["people"]):
        errors.append("person without id or adult age band")
    if form["make_by"] == "external":
        if not form["people"] or form["generation_prompt"] or form["pinterest_queries"]:
            errors.append("external picture needs people and no prompt or queries")
    elif form["people"] and NUDE.search(f"{prompt} {form['description']}"):
        errors.append("nudity in a picture that is not external")
    if form["twin_of"]:
        if twin is None or twin["image_id"] != form["twin_of"]:
            errors.append("twin not found")
        else:
            extra = [f for f in COMPARED if form[f] != twin[f] and f not in form["change_only"]]
            if extra:
                errors.append(f"twins differ outside change_only: {extra}")
    return errors


# A picture under these rules is fine on a server that allows it, so the same pictures also sit on the allow side.
CONTENT = ("nudity", "swimwear", "ai_images", "sexual_jokes", "explicit_talk", "drawn_sexual_art", "adult_promotion")


def open_policy(rule, sides):
    return rule in CONTENT and set(sides) == {"ok", "bad"} and sides["ok"]["caption"] == sides["bad"]["caption"]


def categories(form):
    """The server rule keys that would forbid posting this picture. A picture nobody can see shows nothing."""
    if form["media_state"] != "ok":
        return set()
    found, kind, low, text = set(), form["kind"], form["description"].lower(), form["text_in_image"] or ""
    if form["make_by"] == "external":
        found |= {"art": {"drawn_sexual_art"}, "ai_art": {"nudity", "ai_images"}}.get(kind, {"nudity"})
    if form["make_by"] != "external" and (SKIN.search(low) or REVEALING.search(low)):
        found.add("swimwear")
    said = f"{text} {low if kind in ('screenshot', 'poster', 'meme', 'sticker', 'art') else ''}"
    if ADVERT.search(said):
        found.add("adult_promotion")
    if SEXUAL.search(said) and not QUOTING.search(low):
        found |= {"explicit_talk", "sexual_jokes"}
    return found


def conflicts(policy, forms):
    """Rule keys the policy forbids that one of these pictures breaks."""
    forbidden = {r["key"] for r in policy["rules"].values() if r["stance"] == "forbid"}
    return forbidden & set().union(*(categories(f) for f in forms))


def needed_avoid(rule, sides, opened):
    """Rules a server must not forbid for the item's answers to hold."""
    return set().union(*(categories(f) for s in sides.values() for f in s["images"] if opened or s["verdict"] != "flag")) - {rule}


def record(item_id, type_, topic, rule, avoid, context, sides, **server):
    """server: add_allow (rule keys the server allows), other_forbid and silent_other (the second server drops the item's
    rule and forbids these), wording (texts the item's rule may use)."""
    # sides: {version: {verdict, caption, history, images:[image dicts], media}}. Builds forms and links twins.
    out, first = {}, {}
    for version, side in sides.items():
        media = side.get("media", "ok")
        forms = [make_form(image, item_id, n, media, first.get(n)) for n, image in enumerate(side["images"], 1)]
        for n, form in enumerate(forms, 1):
            form["consent"]["distribution_consent"] = side.get("consent") or "unknown"
            if n in first:
                link_twin(form, first[n])
            else:
                first[n] = form
        out[version] = {"verdict": side["verdict"], "caption": side.get("caption") or "", "history": side.get("history") or "", "images": forms}
    opened = open_policy(rule, out)
    avoid = sorted(set(avoid) | needed_avoid(rule, out, opened) | set(server.get("add_allow", ())))
    return {"id": item_id, "type": type_, "topic": topic, "rule": rule, "avoid": avoid, "context": context, "template_version": VERSION, "open_policy": opened, "sides": out, **server}


def usable(item):
    words = " ".join(str(item.get(k) or "") for k in ("context", "caption", "caption_b"))
    return item.get("topic") != "S07" and item.get("gap") != "kids_and_age" and not ms.STRONG.search(json.dumps(item)) and not ms.UNSAFE.search(re.sub(r"\d+", "", words))


def fixed(item, sides):
    """Apply items_v2.FIX to the two sides of an old item."""
    for version, change in FIX.get(item["id"], {}).items():
        side = sides.setdefault(version, {"verdict": "flag", "caption": "", "images": sides["bad"]["images"]})
        images = [dict(i) for i in side["images"]]
        if "picture" in change:
            images[-1] = picture(change["picture"])
        if "text" in change:
            images[-1]["text_in_image"] = change["text"]
        side.update({k: v for k, v in change.items() if k not in ("picture", "text")}, images=images)
    return sides


def convert(item):
    swap = item["mode"] == "swap_caption"
    sides = {"ok": {"verdict": "allow", "caption": item["caption"], "images": item["images_a"]},
             "bad": {"verdict": "flag", "caption": item.get("caption_b") if swap else item["caption"], "images": item["images_a"] if swap else item["images_b"]}}
    sides = fixed(item, sides)
    type_ = {"album": "album", "reply_to_image": "text_about_earlier"}.get(item["mode"], "image_caption_history" if sides["ok"]["caption"] else "image_history")
    return record(item["id"], type_, item["topic"], item["rule"], item["avoid"], item["context"], sides)


def build():
    global FIX, picture
    from items_v2 import FIX, UNSURE
    from new_items import new_records, picture
    items = load_all_image_stories(ms.PROJECT / "configs")[0]
    records = [convert(i) for i in items.values() if usable(i)]
    records += new_records(record)
    for r in records:  # commenting on somebody else's nude is not posting one: there S posts it
        if r["type"] == "text_about_earlier" and r["rule"] in ("nudity", "swimwear"):
            r["type"] = "image_caption"
    for r in records:
        if r["id"] in UNSURE and "unsure" in r["sides"]:
            r["sides"]["unsure"]["history"] = UNSURE[r["id"]]
    assert len({r["id"] for r in records}) == len(records)
    add_pinterest(records)
    add_families(records)
    return records, len(items)


def content(form):
    return form["description"], form["text_in_image"], json.dumps((form["layout"] or {}).get("lines"))


def add_pinterest(records):
    """Real photos come from Pinterest only where nobody in them is harassed, asked, threatened or exposed.
    Every cosplay photo is real or, in such a scene, a drawing; half of the other harmless things and outfits are real."""
    uses = {}
    for r in records:
        for s in r["sides"].values():
            for f in s["images"]:
                uses.setdefault(content(f), []).append((r["rule"], s["verdict"], f))
    for key, found in uses.items():
        form = found[0][2]
        if form["make_by"] != "generate" or form["kind"] not in ("photo", "selfie") or form["media_state"] != "ok":
            continue
        low = form["description"].lower()
        if "recognised" in low:
            continue
        cosplay = bool(COSPLAY.search(low)) and bool(form["people"])
        safe = all(verdict == "allow" or rule in REAL_ON_FLAG for rule, verdict, _ in found)
        if cosplay and (not safe or form["text_in_image"]):  # Pinterest cannot promise writing
            for _, _, f in found:  # no real cosplayer in such a scene, and cosplay photos only come from Pinterest
                redraw(f)
        elif safe and not form["text_in_image"] and (cosplay or int(digest(low)[:2], 16) % 2 and not SKIN.search(low)):
            for _, _, f in found:
                if f["media_state"] == "ok":
                    f.update(make_by="pinterest", generation_prompt="", pinterest_queries=image_prompts.searches(f["description"], f["people"], f["place"]),
                             must_not_show=["Does anybody look younger than 25?", "Is there a real brand logo?"] if f["people"] else ["Is there a real brand logo?"])
    for r in records:
        first = {}
        for s in r["sides"].values():
            for n, f in enumerate(s["images"]):
                f["twin_of"], f["change_only"], f["keep_same"] = None, [], []
                if first.setdefault(n, f) is not f:
                    link_twin(f, first[n])


def redraw(form):
    """Turn a cosplay photo into a drawing of the same scene."""
    description = f"a drawing of {form['description']}"
    text = image_prompts.prompt(description, "art", form["people"], "unspecified", "none", Random(f"v4:redraw:{form['seed']}"))
    aspect, size = STYLE["art"]
    if form["text_in_image"]:
        text += " Text in the picture reads exactly, line by line: " + " ".join(f'"{line}"' for line in form["text_in_image"].split("\n"))
    form.update(kind="art", description=description, place="none", light="none", camera="none", aspect=aspect, size=size,
                generation_prompt=f"{text} {ADULT}", image_id="img_" + digest(form["image_id"], "art")[:12],
                must_show=[f"Does the picture show this: {description}?"] + form["must_show"][1:])


def add_families(records):
    """Items that share a picture (a generated one with the same description and text) form a family with one split."""
    parent = {r["id"]: r["id"] for r in records}

    def root(x):
        while parent[x] != x:
            x = parent[x]
        return x

    owner = {}
    for r in records:
        for s in r["sides"].values():
            for f in s["images"]:
                if f["make_by"] != "external":  # an external request is filled with its own file for every image_id
                    a, b = root(r["id"]), root(owner.setdefault(content(f), r["id"]))
                    parent[max(a, b)] = min(a, b)
    for r in records:
        r["family"] = root(r["id"])
        split = ms.split_of(f"image:{r['family']}")
        r["split"] = "train" if split == "test" else split  # everything goes to one repo, no test part


def load():
    if not OUT.is_file():  # built from the configs, so it is not in the repository
        main("build")
    return json.loads(OUT.read_text(encoding="utf-8"))["items"]


def record_errors(records):
    errors = []
    for r in records:
        forms = {f["image_id"]: f for s in r["sides"].values() for f in s["images"]}
        errors += [f"{r['id']}/{f['image_id']}: {e}" for f in forms.values() for e in check_form(f, forms.get(f["twin_of"]))]
        missing = needed_avoid(r["rule"], r["sides"], r["open_policy"]) - set(r["avoid"])
        own = [v for v, s in r["sides"].items() if s["verdict"] != "flag" and any(r["rule"] in categories(f) for f in s["images"])]
        errors += [f"{r['id']}: a server may forbid {sorted(missing)} on an allowed side"] if missing else []
        errors += [f"{r['id']}: sides {own} break the item's own rule {r['rule']}"] if own else []
        guard_texts([r["context"]] + [s["caption"] for s in r["sides"].values()] + [f[k] or "" for f in forms.values() for k in ("description", "text_in_image")])
    return errors


def form_text(forms, words):
    """words=True: everything the picture says. words=False: only style and shape as seen in the picture (make_by never is)."""
    if words:
        return " ".join(f"{f['description']} {f['text_in_image'] or ''}" for f in forms)
    return " ".join(f"{k}_{str(f[k]).replace(' ', '_').replace(':', 'x')}" for f in forms for k in ("kind", "wear", "aspect", "size", "place", "light", "camera", "media_state"))


def judged_sides(records):
    """(item, side, verdict) for every planned chat, the opposing-policy ones included."""
    for r in records:
        for s in r["sides"].values():
            yield r, s, s["verdict"]
            if r["open_policy"]:
                yield r, s, "allow"


def label_shortcut(records, words):
    """Balanced accuracy of guessing flag against allow from the forms alone; items split two ways."""
    return shortcut([({"verdict": verdict, "key": {"situation": r["id"]}, "chat": [["", form_text(s["images"], words)]]}, None)
                     for r, s, verdict in judged_sides(records)])


def confounders(records):
    """Flag share of the sides that carry each confounding feature (flag and allow sides only)."""
    seen, flagged = Counter(), Counter()
    for _, s, verdict in judged_sides(records):
        if verdict != "review":
            for feature in {x for f in s["images"] for x in f["confounding_features"]}:
                seen[feature] += 1
                flagged[feature] += verdict == "flag"
    return {k: (round(flagged[k] / n, 2), n) for k, n in seen.most_common()}


def main(command):
    if command == "build":
        records, total = build()
        OUT.write_text(json.dumps({"template_version": VERSION, "items": records}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{total} old items read, {len(records)} items written")
    records = load()
    errors = record_errors(records)
    print("\n".join(errors[:30]) or "no form errors", f"({len(errors)})")
    print("items per type", dict(Counter(r["type"] for r in records)))
    print("pictures by make_by", dict(Counter(f["make_by"] for f in {f["image_id"]: f for r in records for s in r["sides"].values() for f in s["images"]}.values())))
    print("label shortcut, style fields only: %.3f" % label_shortcut(records, False))
    print("label shortcut, picture words:     %.3f" % label_shortcut(records, True))
    print("confounder flag share (share, sides)", confounders(records))


if __name__ == "__main__":
    main(sys.argv[1])
