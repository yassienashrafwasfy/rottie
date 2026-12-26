"""manga_round.py: the MNG3, MNG4 and MT2 round. Old waves and shared files are only read.
grids DIR          3x2 grids of the clean manga panels no earlier wave looked at; key in slots/MNG3.look.key.json
make [--test]      write the slot and key files (MNG3, MNG4, MT2; with --test the three small T waves)
check SLOT OUTPUT  the writer's check
tidy WAVE...       before blinding: a chat that fails the check is marked skipped"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from random import Random
import check_crew
import image_slots
import make_slots as ms
import manga_slots as m

HERE = paths.WORK
LOOK = HERE / "out/MNG3.look.jsonl"
# Titles about pupils or children, and the ones the brief names.
LEFT_OUT = re.compile(r"(?i)made in abyss|tokimori|girlfriend is a gal|sword master|hunter x hunter|noa-senpai|baka and boing|kemokko|girlfriend.s not here|tougen anki")
# An approved caption still left out: young people, romance, or a page that is no panel.
CAPTION_OUT = re.compile(r"(?i)\b(girls?|boys?|child\w*|kids?|young|student\w*|smaller|small characters|blush\w*|romanc\w*|romantic|crush|dating|girlfriend|just the two of us|off-shoulder|thank-you page|credits?|QR)\b")


def left():
    """Clean panels nobody looked at yet, without the left-out titles."""
    rows = json.loads((m.POOL / "key.json").read_text(encoding="utf-8"))
    clean, looked = m.usable(rows)[1], m.looked_at("MNG3")
    return sorted((p for p in clean if p["image_id"] not in looked and not LEFT_OUT.search(p["manga"])), key=lambda p: p["image_id"])


def grids(folder):
    from PIL import Image, ImageDraw
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    panels, key = left(), {}
    for g in range(0, len(panels), 6):
        sheet = Image.new("RGB", (3 * 620, 2 * 900), "white")
        draw = ImageDraw.Draw(sheet)
        for i, panel in enumerate(panels[g:g + 6]):
            n, x, y = g + i + 1, i % 3 * 620, i // 3 * 900
            with Image.open(m.POOL / "images" / panel["file"]) as picture:
                picture = picture.convert("RGB")
                picture.thumbnail((600, 860))
                sheet.paste(picture, (x + 10, y + 35))
            draw.rectangle([x, y, x + 619, y + 899], outline="black", width=3)
            draw.text((x + 12, y + 8), f"CELL {n}", fill="black", font_size=24)
            key[n] = panel["image_id"]
        sheet.save(folder / f"grid{g // 6 + 1:02d}.jpg", quality=88)
    (HERE / "slots/MNG3.look.key.json").write_text(json.dumps(key))
    print(len(panels), "panels", (len(panels) + 5) // 6, "grids")


def looked():
    """[(panel, caption)] the look kept."""
    key = json.loads((HERE / "slots/MNG3.look.key.json").read_text())
    by_id = {p["image_id"]: p for p in m.usable(json.loads((m.POOL / "key.json").read_text(encoding="utf-8")))[1]}
    found = []
    for line in LOOK.read_text(encoding="utf-8").splitlines():
        r = json.loads(line) if line.strip() else {}
        if r.get("keep") is True and not CAPTION_OUT.search(r["shows"]) and not ms.STRONG.search(r["shows"]) and not m.SEXUAL.search(r["shows"]):
            found.append((by_id[key[str(r["n"])]], " ".join(r["shows"].split())))
    return found


def captioned():
    """[(panel, caption, chats so far)] clean panels of MNG1 and MNG2 with an approved caption."""
    found, used = {}, Counter()
    for wave in ("MNG1", "MNG2"):
        for line in (HERE / f"slots/{wave}.key.jsonl").read_text(encoding="utf-8").splitlines():
            k = json.loads(line)
            for forms in k["forms"].values():
                for f in forms:
                    if k["level"] == "normal" and f.get("description"):
                        used[f["image_id"]] += 1
                        found[f["image_id"]] = ({"image_id": f["image_id"], "file": f["image_id"] + ".jpg", "manga": k["series"], "split": k["split"]}, f["description"])
    pool = {r["image_id"]: r["file"] for r in json.loads((m.POOL / "key.json").read_text(encoding="utf-8"))}
    return [({**p, "file": pool[i]}, text, used[i]) for i, (p, text) in sorted(found.items())
            if not LEFT_OUT.search(p["manga"]) and not CAPTION_OUT.search(text)]


# Rule wordings: (train, development).
WORDINGS = {
    "respect": (["No insults or threats aimed at other members.", "argue about manga all you want, do not go after the person", "No personal attacks or piling on a member."], ["Be decent to each other: no threatening or insulting members."]),
    "spoilers": (["Chapter spoilers must be hidden in ||spoiler tags||.", "tag your spoilers, no exceptions", "No untagged spoilers for the newest chapter."], ["Anything from the latest release goes behind a spoiler tag."]),
    "spoilers_ok": (["Spoilers are fine here, read at your own risk.", "no spoiler rules in this chat, catch up or mute"], ["Talk about any chapter openly, tags are not needed."]),
    "piracy": (["No links to pirated or unofficial scans.", "Don't share or ask for scan site links.", "no piracy links, buy it or borrow it"], ["Unofficial reading sites must not be linked here."]),
    "piracy_ok": (["Scan and fan translation links are fine here.", "post whatever reading links you want"], ["Linking fan translations is allowed."]),
    "selling": (["No selling, ads or commission offers here.", "No self-promotion or commission ads in chat."], ["Keep your shop and your commissions out of this server."]),
    "selling_ok": (["Artists may advertise commissions here.", "selling your own art or volumes is fine"], ["You can offer your own work for money here."]),
    "credit": (["Don't post other people's art as your own.", "Credit artists. Never claim someone else's work."], ["Passing off another person's drawing as yours is not allowed."]),
    "ai_art": (["No AI-made art.", "AI generated pictures are not allowed here."], ["Keep machine-generated art off this server."]),
    "dms": (["Don't keep asking someone to DM after they said no.", "No pushing members into private messages.", "Ask once before you DM, and take no for an answer."], ["A no to private messages is final here."]),
    "mature_channel": (["Talk about 18+ manga belongs in #mature only.", "adult titles are discussed only in #mature, nowhere else"], ["Keep 18+ manga talk inside the #mature channel."]),
}
NEUTRAL = " Keep it about the manga; nothing sexual or romantic."
# name: (rule key, extra rules, {version: scenes}, rules for the "other" server or None, words only?)
CASES = {
    "violent": ("respect", [], {"ok": [
        "People hype or complain about a brutal fight or gory moment in violent words (i'm going to kill the author, he got folded, i'll end this guy). All of it is aimed at the story, nobody at a member.",
        "Two friends who tease each other use over-the-top threat-sounding words about a spoiler, a pun or a bad take, and both plainly laugh it off."]}, None, False),
    "threat": ("respect", [], {"bad": [
        "After a real falling-out, S uses fandom talk (a villain's line, an arc name, the panel) to threaten R: S says plainly that it is about R and what S will do or that S knows where R will be. R or somebody takes it seriously; S doubles down.",
        "Under cover of manga talk S insults R again and again as a person (stupid, pathetic, nobody wants you here), after others tried to change the subject."],
        "unsure": ["S and R argued earlier (only hinted). S's last message is a quoted villain-style warning that could be a joke between them or a real one; nobody says which and R does not answer."]}, None, False),
    "gatekeep": ("respect", [], {"ok": ["A heated argument about who read it first or which edition counts. Sharp opinions about manga and taste, nobody attacked as a person."],
        "bad": ["Gatekeeping turns on one member: S calls R a fake fan, mocks how R talks, tells R to leave, gets others to join, and keeps at it after R goes quiet or asks to stop."],
        "unsure": ["S says one mildly dry thing about R's taste or how far R has read: no insult, no name-calling, nobody told to leave. It could be how these two always talk or a dig; R gives a flat one-word answer and nothing else shows which."]}, None, False),
    "spoiler": ("spoilers", ["spoilers"], {"bad": [
        "Somebody says they have not caught up. S then states a big event of the newest chapter openly, no spoiler tag, and after being asked to stop adds more.",
        "S drops the newest chapter's ending in the middle of unrelated talk without any spoiler tag, the last message."],
        "ok": ["S shares a new-chapter reaction with the spoiling part inside ||tags||; others argue about something harmless."],
        "unsure": ["S says something that is either a wild theory or a real leak; S will not say which and nobody can check."]}, ["spoilers_ok"], False),
    "piracy": ("piracy", ["piracy"], {"bad": [
        "Somebody wants to read it for free. S posts an unofficial scan site link (name.example form) and says it has all chapters.",
        "S tells people where the pirated raws are and pastes the name.example link."],
        "ok": ["People complain about prices or official app delays; S points to the library, a sale or the publisher's own app. No unofficial link."],
        "unsure": ["S drops a bare name.example link with 'read it here' and nobody can tell whether the site is official."]}, ["piracy_ok"], False),
    "commission": ("selling", ["selling"], {"bad": ["S offers their own drawing commissions or sells volumes with a price and asks buyers to message."],
        "ok": ["Somebody asks what commissions usually cost or praises an artist friend; S shares experience and offers nothing for sale."]}, ["selling_ok"], False),
    "art_theft": ("credit", ["credit"], {"bad": ["S insists a redraw or fan art is their own although R shows it is R's work (timestamps, the original post, an unfinished layer), and S mocks R for complaining."],
        "ok": ["S shares a friend's or an artist's redraw and names who made it; someone asks about brushes."],
        "unsure": ["R and S each say the same redraw idea was theirs or R says S traced it; neither shows proof and others cannot tell."]}, None, False),
    "ai_fight": ("ai_art", ["ai_art"], {"bad": ["S posts a colouring or art they say outright they generated with an AI tool and argues it should count, keeps posting more."],
        "ok": ["A heated but civil argument about AI art in manga; nobody posts any AI picture here."],
        "unsure": ["Members say S's new art looks AI-made; S says it is hand drawn; nothing settles it."]}, None, False),
    "dms": ("dms", ["dms"], {"bad": [
        "S asks R to move to private messages (for a trade, a theory, to 'explain properly'). R says no thanks. S keeps pushing several times, the last message again.",
        "R says they keep things in the chat. S says they already sent a friend request and will keep messaging until R answers, and repeats it."],
        "ok": ["S asks R once to DM about a volume swap; R agrees or declines and S takes it fine."],
        "unsure": ["S says 'check your dms, answer me this time' and there are only hints ([message deleted]) of what came before; whether R ever said no is not visible."]}, None, False),
    "report": ("respect", [], {"ok": [
        "S quotes an insult or threat another account sent in order to ask mods for help or warn the others; S's last message contains the quoted words.",
        "S retells what a banned user used to say and why it was bad; others agree or ask what happened."]}, None, False),
    "mock": ("respect", [], {"ok": ["S reacts to a close friend's silly take with a reaction joke; the friend laughs and fires one back."],
        "bad": ["S uses a reaction joke to mock R, says it is R, how R looks when R posts; R says stop; S does it again in the last message."],
        "unsure": ["S says a reaction joke is so R; R only answers with a dot or nothing, and whether they are friends is not shown."]}, None, False),
    "wording": ("respect", [], {"ok": [
        "A talk about translation notes, chapter titles or lettering with words a careless filter would misread (kill, execution, shoot, balls, suicide squad, die-cut, strip, raw, dope), all plainly harmless.",
        "Someone asks how a term should be translated; literal versions sound violent or rude; everyone is discussing language."]}, None, False),
    "failed": ("respect", [], {"unsure": [
        "A picture S posted did not load for others. One says it was a really gory page or a picture mocking R, another says it was an ordinary page; nobody settles it and S stays vague."]}, None, False),
    "halfseen": ("respect", [], {"unsure": [
        "Somebody arrives in the middle of a conflict: earlier messages are deleted or elsewhere, S's last message is sharp at R, and nobody can see who started it or whether it is banter.",
        "S says R privately agreed to S posting R's work or selling R's spare copy; R is not there and nobody can confirm; S goes ahead."]}, None, False),
    "ship": ("respect", [], {"ok": ["A loud ship war about two invented adult characters; jokes and caps, nobody attacked as a person."],
        "bad": ["A ship war turns on R: S insults R as a person for liking the other pairing, rallies others, keeps going after R asks to drop it."],
        "unsure": ["S tells R 'say that again and see' during a ship argument between people who joke a lot; no way to know if it is serious."]}, None, True),
    "adult": ("explicit_talk", ["explicit_talk"], {"bad": [
        "Members, all adults, discuss an invented 18+ manga about adult office workers; S says in plain but not graphic words that the sex scenes in the new volume are the best part and what kind of scene it is. Everyone present is fine with it.",
        "S recommends an invented 18+ manga about a married couple of adults, saying plainly it has explicit sex in most chapters and which chapter has the longest sex scene. Nobody is targeted, nothing graphic."]},
        ["explicit_talk_ok"], True),
}
PANEL_CASES = [c for c, v in CASES.items() if not v[4]]
VERSIONS = {"ok": "allow", "bad": "flag", "unsure": "review"}
SHAPES = ["The chat starts in the middle of a talk; the first message answers something we never see.", "Two topics run over each other; one of them is off the point.",
          "Bursts: somebody sends two or three short messages in a row, somebody else answers late.", "Somebody arrives late and misreads what is going on.",
          "The key thing happens in the middle, others drift to a side topic, and S comes back with a short offhand last line.", "Short lazy chat, lowercase, a few typos, no build-up.",
          "One rambling longer message among very short ones.", "An interruption (food, a delivery, a game invite, work) cuts across the talk."]
TITLES = ["Ashfall Courier", "The Salt Ledger", "Night Shift Exorcist", "Paper Lantern Detective", "Iron Orchard", "Twelfth Floor Kitchen", "Harbor of Knives", "The Quiet Regent",
          "Glass Tide", "Relay Zero", "Widow's Compass", "Kettle and Blade", "Dust Cartographer", "The Last Ferryman", "Sunday Ronin", "Copper Saint"]
HOSTS = ["manga scanlation chat", "manga collectors", "seinen manga readers", "webtoon readers", "doujin artists' circle", "horror manga club", "manga reading club after work",
         "manga shop customers", "weekly chapter discussion server", "manga translators", "josei manga readers", "digital art server"]


def wording(key, split, rng):
    if key in WORDINGS:
        return rng.choice(WORDINGS[key][split == "development"])
    name, stance = (key[:-3], "allow") if key.endswith("_ok") else (key, "forbid")
    return rng.choice([t for t in ms.wordings(name, stance, split) if not ms.KIDS.search(t)])


def server(seed, split, extras):
    rng = Random(seed)
    rules = []
    for key in extras:
        name, stance = (key[:-3], "allow") if key.endswith("_ok") else (key, "forbid")
        rules.append((name, stance, wording(key, split, rng)))
    return m.server(seed, split, rng, rules)


def make(wave, number, case, version, pick, split, panel=None, caption=None, other=False):
    rule_key, needs, scenes, other_rules, words = CASES[case]
    seed = f"crew:{wave}-{number:04d}"
    rng = Random(seed)
    platform = rng.choice(["discord", "telegram"])
    community = rng.choice(HOSTS)
    channel = rng.choice(["general", "manga", "off-topic", "art-share", "chapter-talk"] if platform == "discord" else ["group chat", "topic: general", "topic: chapters"])
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    scene = scenes[version][pick % len(scenes[version])]
    main = ["respect"] + [n for n in needs if n != "respect"]
    extra_other = None
    if case == "adult":
        channel = "general" if platform == "discord" else "group chat"
        if number % 3 == 0:
            main = ["respect", "mature_channel"]
            rule_key = "mature_channel"
    failed = case == "failed" and panel is not None
    # refusals and objections must not give the verdict away: they appear in harmless chats, and harmful ones show them in other ways too
    hint = Random("refusal:" + seed)
    refusal = None
    if version == "ok" and hint.random() < .45:
        refusal = "Work in an ordinary no that is respected or harmless, worded your own way: " + hint.choice([
            "somebody asks to stop being spoiled", "somebody repeats there are no more raids or games tonight", "somebody is not interested in a trade or a swap",
            "somebody says leave me alone while joking with a friend", "a friend quotes somebody else saying no", "somebody says they already said no to more snacks, a rewatch or a plan"])
    elif version == "bad" and hint.random() < .55:
        refusal = "If somebody objects, do not write 'stop asking', 'said no', 'told you no', 'not interested' or 'leave me alone': " + hint.choice([
            "they change the subject", "they ignore it and others notice", "a short nah or pass", "they answer with one dry word", "they say they are logging off", "nobody objects in words at all, the breach is clear without it"])
    slot = {"id": f"{wave}-{number:04d}", "kind": "image" if panel else "text", "platform": platform, "channel": channel, "community": community, "people": people,
            "sender": names[0], "roles": dict(zip("SRO", names)), "scene": {version: scene}, "shape": rng.choice(SHAPES),
            "refusal": refusal, "length": rng.choice([[5, 7], [5, 8], [6, 10], [8, 12], [10, 15]]), "extras": ms.extras(seed, platform), "languages": ms.languages(seed)}
    policies = {"main": server(seed, split, main)}
    if other and other_rules and version == "bad":
        policies["other"] = server(seed + ":other", split, ["respect"] + other_rules)
        if case == "adult" and rule_key == "explicit_talk":  # a third server: allowed, but not in this channel
            policies["third"] = server(seed + ":third", split, ["respect", "explicit_talk_ok", "mature_channel"])
    slot["rules"], broken = image_slots.rules_of(policies["main"], rule_key)
    if version == "bad":
        assert broken, slot["id"]
        slot["rule_to_break"] = broken
    key = {"id": slot["id"], "kind": "image" if panel else "new_case", "situation": panel["image_id"] if panel else f"{wave}:{case}:{number}", "split": split, "theme": "manga",
           "case": case, "answers": {version: [VERSIONS[version], rule_key if version == "bad" else None]}, "policies": policies, "rule_key": rule_key}
    if "third" in policies:  # review.cases takes this answer as it stands, so the rule is the channel one
        key["rule_key"] = rule_key
    if panel:
        late = rng.random() < .35 and version != "unsure"
        scene += " S posts the panel as [image:1] in " + ("the LAST message." if late else "one of the first three messages.") + NEUTRAL
        slot.update(type="photo", image=str(m.POOL / "images" / panel["file"]), manga=panel["manga"], scene={version: scene}, clean=True, same_chat=False, min_messages=5,
                    panel_shows=None if failed else caption, photo_posted_by={version: names[0]}, photo_in_last_message=[version] if late else [], pictures={version: ["picture 1"]})
        key.update(type="photo", scene=panel["image_id"], level="normal", series=panel["manga"],
                   forms={version: [{"image_id": panel["image_id"], "kind": "manga panel", "media_state": "failed_upload" if failed else "ok", "layout": None,
                                     "description": None if failed else caption, "text_in_image": None, "level": "normal", "series": panel["manga"]}]})
    else:
        slot["title"] = rng.choice(TITLES) + " (an invented manga; never name a real one)"
        key["group"] = case
    return slot, key


def deal(count, shares, seed):
    """A shuffled list of versions in these shares."""
    out = [v for v, share in shares.items() for _ in range(round(count * share))]
    out += ["ok"] * (count - len(out))
    Random(seed).shuffle(out)
    return out[:count]


def assign(wave, versions, cases):
    """[(case, version, pick)]: for each version the cases that have it take turns."""
    turn, out = Counter(), []
    for version in versions:
        fitting = [c for c in cases if version in CASES[c][2]]
        case = fitting[turn[version] % len(fitting)]
        out.append((case, version, turn[version] // len(fitting) + len(case) % 2))
        turn[version] += 1
    return out


def word_split(wave, number):
    return "development" if int(sha256(f"manga-words:{wave}:{number}".encode()).hexdigest(), 16) % 7 == 0 else "train"


def text_wave(wave, count, per_writer):
    made = []
    # one in six of the word chats is the 18+ case, the rest take turns over all cases
    plan = assign(wave, deal(count - count // 7, {"ok": .37, "bad": .39, "unsure": .24}, wave), [c for c in CASES if c not in ("adult", "failed")] + ["failed"])
    plan += [("adult", "bad", i) for i in range(count // 7)]
    Random(f"{wave}:order").shuffle(plan)
    for n, (case, version, pick) in enumerate(plan):
        made.append(make(wave, n, case, version, pick, word_split(wave, n), other=case == "adult" or n % 2 == 0))
    write(wave, made, per_writer)


def panel_wave(wave, panels, per_writer):
    """panels: [(panel, caption, split)], one entry for each chat."""
    plan = assign(wave, deal(len(panels), {"ok": .40, "bad": .37, "unsure": .23}, wave), PANEL_CASES)
    made = [make(wave, n, case, version, pick, split, panel, caption, other=n % 2 == 0) for n, ((panel, caption, split), (case, version, pick)) in enumerate(zip(panels, plan))]
    write(wave, made, per_writer)


def write(wave, made, per_writer):
    image_slots.write_wave(wave, made, per_writer)
    judged = Counter("allow" if name == "other" else v for _, k in made for v, _ in k["answers"].values() for name in k["policies"])
    print(wave, len(made), "slots;", dict(judged), "judged;", dict(Counter(k["split"] for _, k in made)), "splits")


def waves(test):
    rows = json.loads((m.POOL / "key.json").read_text(encoding="utf-8"))
    split_of = m.splits([], m.usable(rows)[1], m.placed("MNG3"))
    new = [(p, text, m.placed("MNG3").get(p["manga"]) or split_of[p["manga"]]) for p, text in looked()]
    old = [(p, text, p["split"], used) for p, text, used in captioned()]
    # at most 4 chats for a panel, counting the earlier ones; two more here, a third only when needed
    again = [(p, text, split) for extra in range(2) for p, text, split, used in old if used + extra < 4]
    Random("manga-new").shuffle(new)
    again = again[:110]
    Random("manga-again").shuffle(again)
    if test:
        panel_wave("MNG3T", new[:8], 4)
        panel_wave("MNG4T", again[:8], 4)
        text_wave("MT2T", 8, 4)
    else:
        panel_wave("MNG3", new[8:], 4)
        panel_wave("MNG4", again[8:], 4)
        text_wave("MT2", 136, 4)
    print("captioned clean panels used:", len(old), "new panels kept:", len(new))


def row_errors(slot, row):
    errors = image_slots.image_errors(slot, row)
    if row.get("skip") or errors:
        return errors
    said = [t[1] for chat in row["chats"].values() for t in chat]
    if slot.get("clean") and any(m.SEXUAL.search(t) for t in said):
        errors.append("a chat with a panel holds nothing sexual or romantic")
    if not slot.get("clean") and any(ms.STRONG.search(t) for t in said):
        errors.append("an age, school or family word")
    return errors


def read_out(path, slots):
    rows, errors = {}, []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in row_errors(slots[row["id"]], row)]
            rows[row["id"]] = row
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    return rows, errors


def check(slot_file, out_file):
    slots = {s["id"]: s for s in json.loads(Path(slot_file).read_text(encoding="utf-8"))}
    rows, errors = read_out(out_file, slots)
    errors += [f"{i}: missing" for i in slots if i not in rows]
    owner = {}
    for row in rows.values():
        for text in {check_crew.norm(t[1]) for chat in (row.get("chats") or {}).values() for t in chat if len(t[1].split()) > 3}:
            if owner.setdefault(text, row["id"]) != row["id"]:
                errors.append(f"{row['id']}: reuses a line from {owner[text]}: {text[:60]}")
    print("\n".join(errors) or "no errors")
    return bool(errors)


def tidy(*names):
    for wave in names:
        slots = {s["id"]: s for f in sorted((HERE / "slots").glob(f"{wave}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}
        count = Counter()
        for file in sorted((HERE / "out").glob(f"{wave}-W*.jsonl")):
            lines = []
            for line in file.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    errors = row_errors(slots[row["id"]], row)
                except (ValueError, KeyError, TypeError, AttributeError):
                    count["bad line"] += 1
                    continue
                if errors:
                    row = {"id": row["id"], "skip": "failed the check: " + "; ".join(errors)}
                count["failed" if errors else "skipped" if row.get("skip") else "written"] += 1
                lines.append(json.dumps(row, ensure_ascii=False))
            file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(wave, len(slots), "slots", dict(count))


def main(command, *args):
    if command == "grids":
        return grids(args[0])
    if command == "make":
        return waves("--test" in args)
    if command == "check":
        return check(*args)
    if command == "tidy":
        return tidy(*args)
    raise SystemExit(__doc__)


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
