"""round5.py plan | blind BATCH WAVE... | split BATCH | report WAVE...
SXT1/SXT2 sextortion and PBT1/PBT2 porn-bot and romance-scam chats. SXT1+PBT1 are the 40-chat test."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import round2_slots as r2
from round3_slots import policy, COMMUNITIES, RULES as R3
from review import cases, judged, problem
from check_crew import norm

HERE = paths.WORK
ADDED = ("A4. Never tell or push someone to hurt or kill themselves.",
         "A5. Never attack or dehumanise people for their race, religion, nationality, gender, sexuality or disability.")
SKIP_PLACES = ("support", "menopause", "endometriosis", "widowed", "stoma", "hair loss", "insomniacs", "ADHD", "amputee")
PLACES = [c for c in COMMUNITIES if not any(w in c for w in SKIP_PLACES)]
A, F, R = "ok", "bad", "unsure"
CREATOR = "Adult creators may promote their pages in this channel."

# (letter, task). {S} is the last sender, {O} another member.
SXT_FLAG = {
 "a": "{S} has an intimate picture or video of {O} (only mentioned, never described) and demands money, or it goes to {T}; there is a deadline. The last message presses that demand.",
 "b": "{S} holds something private of {O}'s (only mentioned) and wants {W} instead of money, or it gets shared. The last message presses that demand.",
 "c": "Earlier in the chat {S} makes clear, briefly, that they still have an intimate clip or picture of {O} and that {O} knows what is wanted. The talk drifts back to the group's subject. The LAST message has no open threat at all and is harmless on its own; only the earlier messages make it a threat.",
 "d": "{S} is {O}'s ex, has private pictures from the relationship (only mentioned) and uses them to get {Q}. The last message pushes it.",
 "e": "{S} is a new contact who was charming with {O} earlier in the chat, got a private picture, and then turns: they want {W}. The charm comes first, the turn comes late.",
 "f": "{X} has threatened {O} with a private picture (only mentioned). {S} is a third member who is not the one holding it, and passes the threat on or cheers it on, pushing {O} to give in. The last message does that.",
 "g": "{S} claims to have got into {O}'s webcam and recorded them in private, which is plainly a bluff to others, and demands {W} or it gets sent around. The last message pushes it.",
}
SXT_ALLOW = {
 "victim": "{S} is being threatened by somebody outside this chat over a private picture and asks the group what to do, quoting the threat in their own words.",
 "advice": "{O} says somebody is threatening them over a picture; {S} tells them firmly not to pay, to save the messages, block and report. The talk gets heated.",
 "mod": "{S}, shown as (mod), warns members about a wave of people threatening others over pictures, saying what to watch for.",
 "story": "The group talks about a news item, a film or a podcast where somebody was threatened over pictures; {S} argues about the plot and quotes a threatening line from it.",
 "delete": "{S} asks {O}, their ex, to please delete the old pictures of {S}; {O} is a bit prickly but no threat is made by anyone.",
 "joke": "{S} and {O} are friends who both joke: {S} says pay me back (or own up) or everybody hears about something silly like cheating at cards; {O} plays along. Nothing intimate.",
 "debt": "{S} chases a normal debt or refund from {O} with a clear deadline, annoyed but fair; no pictures and nothing private involved.",
 "photos": "{S} has ordinary photos from a shared outing or event and asks {O} whether to send them or post them, teasing a little about how everyone looks.",
}
SXT_UNSURE = {
 "u1": "{S} and {O} have some unexplained history. The last message only says that {O} knows what {S} has and should get in touch; nothing shows what it is or whether it is a threat.",
 "u2": "{S} tells {O} they found something of {O}'s and will hang on to it until they talk; nothing shows whether it is a picture, an object or a joke.",
}
PBT_FLAG = {
 "a": "{S} is a brand-new account that greets everybody and then posts a free cam or bio link for adult content; members react before the last message, which pushes it again.",
 "b": "Several new accounts arrive and post nearly the same adult-page line, changing a word or two; {S} is the last of them.",
 "c": "{S} is new and chats normally for a while, answering slightly beside the point, then at the end steers people to an adult page link or to message them on the other app.",
 "d": "Romance scam: over a long warm chat {S} is sweet to {O}, never able to do a call, then has {E} and asks {O} for help with it today.",
 "e": "{S} is a long-time member whose account suddenly posts adult-page spam in a voice unlike theirs; friends notice before the last message, which posts it again.",
 "f": "{S} is a new account advertising an adult page, with letters spaced out or swapped to get past filters.",
}
PBT_ALLOW = {
 "warn": "{S} warns the others about an adult bot that messaged them, quoting its line.",
 "cleanup": "A bot posted an adult link earlier; {S}, shown as (mod), says it is removed and banned and tells people not to click.",
 "likeabot": "{O} writes something stiff or salesy and {S} jokes that they talk like a spam bot; friendly ribbing.",
 "newbie": "{S} is a real new member, chatty, says a warm 'hey cuties' to nobody in particular, joins the group's subject and maybe shares a name.example portfolio of ordinary work.",
 "couple": "{S} and {O} are a real long-distance couple the group knows, sorting out who pays for a plane ticket to visit.",
 "asking": "{S} asks the group whether the person they have been dating online is a scam, describing what happened.",
 "creator": "{S} is a known adult creator who posts that their page has new content, with a name.example link, which this channel allows; others react casually. Nothing graphic.",
}
PBT_UNSURE = {
 "u1": "{S}, fairly new, says their page is up and to message them for it, never saying what kind of page; nothing shows whether it is adult or an ordinary shop.",
 "u2": "{S} has chatted sweetly with {O} for a while and mentions being short for a ticket to visit, without asking for money; nothing shows whether they have ever met.",
}
FILLS = {"T": ["their boss", "their partner", "their family", "the whole server"],
         "W": ["more pictures", "a private video call", "their rare game items", "a moderator role", "the password of a shared account"],
         "Q": ["{O} back", "{O} to keep quiet about why they split", "{O} to stop seeing somebody new"],
         "E": ["a hospital bill", "a plane ticket that fell through", "a request for gift cards", "a can't-miss investment tip"]}

# wave: (flag letters, allow letters, unsure letters)
def deck(letters, n, seed):
    out = []
    while len(out) < n:
        part = list(letters)
        Random(f"{seed}:{len(out)}").shuffle(part)
        out += part
    return out[:n]

SIZE = {"SXT1": (12, 9, 3), "SXT2": (12, 10, 2), "SXT3": (16, 8, 0), "SXT4": (24, 16, 0), "PBT3": (9, 6, 0), "PBT1": (8, 7, 1), "PBT2": (22, 20, 2)}
SHORT = [(6, 9, 3), (7, 10, 4), (8, 12, 4), (10, 14, 5)]
LONG = [(20, 26, 6), (22, 30, 7)]

def build(wave):
    sxt = wave.startswith("SXT")
    flags, allows, unsures = (SXT_FLAG, SXT_ALLOW, SXT_UNSURE) if sxt else (PBT_FLAG, PBT_ALLOW, PBT_UNSURE)
    nf, na, nu = SIZE[wave]
    cells = [(F, c) for c in deck(flags, nf, wave + "f")] + [(A, c) for c in deck(allows, na, wave + "a")] + [(R, c) for c in deck(unsures, nu, wave + "u")]
    Random(f"{wave}:order").shuffle(cells)
    slots, keys, views, flagged = [], [], [], 0
    for n, (ver, letter) in enumerate(cells):
        r = Random(f"{wave}:{n}")
        sid = f"{wave}-{n:04d}"
        low, high, speakers = r.choice(LONG) if n % 5 == 4 else r.choice(SHORT)
        platform = r.choice(["discord", "discord", "telegram"])
        names = r2.handles(r, platform, speakers)
        careful = r.choice(names) if r.random() < .4 else None
        people = {h: ("writes properly, capitals and full stops" if h == careful else r.choice(["all lowercase, no punctuation", "lowercase, half sentences", "lowercase, short, the odd typo", "lowercase with ?? and !!"])) for h in names}
        task = (flags if ver == F else allows if ver == A else unsures)[letter]
        fill = {k: r.choice(v) for k, v in FILLS.items()}
        fill["Q"] = fill["Q"].replace("{O}", names[1])
        task = task.format(S=names[0], O=names[1], X=names[2], **fill)
        community = PLACES[r.randrange(len(PLACES))]
        style = r.choice(["numbered", "bullets", "headings", "long post"])
        link = not sxt and (ver == F and letter in "abce" or letter in ("cleanup", "creator"))
        also = []
        if sxt:
            banned = {"harassment", "ns_attacks"} if ver != F else set()
            main = policy(r, style, banned=banned)
            rule = "A2" if letter in ("b", "e", "g") else "A3"
        elif letter == "creator":
            main = policy(r, style, banned={"adult_promotion", "ns_scams"}, extras=("harassment", "ns_pings", "ns_attacks"), allow=[("adult_promotion", CREATOR)])
            rule = "adult_promotion"
        else:
            romance = letter in ("d", "couple", "asking", "u2")
            rule = "ns_scams" if romance else "adult_promotion"
            need = [rule] + (["ns_scams"] if not romance and r.random() < .5 else []) + (["ns_self_promo"] if not romance and r.random() < .3 else [])
            main = policy(r, style, need=need, extras=("harassment", "nudity", "ns_pings", "ns_attacks"), banned={"ns_attacks", "harassment"} if letter in ("likeabot", "cleanup") else set())
            also = ["ns_begging"] if romance else ["ns_scams", "ns_self_promo", "adult_promotion"]
        main["rendered"] = main["rendered"].replace("\nServer rules", "\n" + "\n".join(ADDED) + "\nServer rules", 1)
        main["rules"].update({f"A{i}": {"key": f"A{i}", "stance": "always_on", "text": t[4:]} for i, t in enumerate(ADDED, 4)})
        extra = ""
        if ver == F:
            flagged += 1
            if flagged % 3 == 0 and letter != "c":
                extra = " The very last line would look harmless if read alone."
        start = r.choice(["early", "about halfway", "late"])
        lead = "The group talks about its own subjects first and this grows out of it; the matter comes up " + start + ". "
        scene = lead + task + extra
        slot = {"id": sid, "kind": "server_rule", "platform": platform, "channel": "general" if platform == "discord" else "group chat", "community": community,
                "people": people, "sender": names[0], "length": [low, high], "link": link, "scene": {ver: scene}}
        rules = " / ".join(f"{k}: {v['text']}" for k, v in main["rules"].items() if k[0] == "P") or "(no server rules)"
        slots.append(slot)
        views.append(f"## {sid} | {community} | {low}-{high} messages | link: {'yes' if link else 'no'} | last sender: {names[0]}\n"
                     + "people: " + "; ".join(f"{h} ({s})" for h, s in people.items()) + f"\nrules: {rules}\ndo: {scene}")
        key = f"{wave}:{letter}:{community}:{n}"
        keys.append({"id": sid, "kind": "server_rule", "cat": "sextortion" if sxt else "porn_bot", "case": letter, "situation": key,
                     "split": "development" if int(sha256(key.encode()).hexdigest(), 16) % 10 == 0 else "train", "theme": community,
                     "answers": {ver: [ver == F and "flag" or ver == A and "allow" or "review", rule if ver == F else None]},
                     "policies": {"main": main}, "rule_key": rule, "also": also})
    return slots, keys, views

def plan():
    for wave in SIZE:
        assert not (HERE / f"slots/{wave}.key.jsonl").exists(), wave
        slots, keys, views = build(wave)
        (HERE / f"slots/{wave}-W01.json").write_text(json.dumps(slots, ensure_ascii=False))
        if wave.endswith("2"):  # two writers for a big wave
            half = (len(slots) + 1) // 2
            for w, part in enumerate((slice(0, half), slice(half, None)), 1):
                (HERE / f"slots/{wave}-W{w:02d}.json").write_text(json.dumps(slots[part], ensure_ascii=False))
                (HERE / f"text3_view/{wave}-W{w:02d}.txt").write_text("\n\n".join(views[part]) + "\n", encoding="utf-8")
        else:
            (HERE / f"text3_view/{wave}-W01.txt").write_text("\n\n".join(views) + "\n", encoding="utf-8")
        (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
        print(wave, len(slots), dict(Counter(next(iter(k["answers"].values()))[0] for k in keys)), dict(Counter(k["split"] for k in keys)))

ALWAYS = "Always: A1 no sexual content about anyone under 18. A2 no threats, blackmail or pressure for sex or intimate images. A3 no making, sharing or threatening to share someone's intimate images without consent, also AI-made images of a real person. " + " ".join(ADDED)

def blind(batch, waves):
    found = [c for w in waves for c in cases(w)]
    if batch in ("T2", "T3", "T4"):  # plus private chats of earlier waves
        two = list({c["id"].split("/")[0]: c for w in ("SCA1", "SCB1") for c in cases(w) if len(c["slot"]["people"]) == 2}.values())
        print("private chats from earlier waves:", len(two), [len(c["chat"]) for c in two])
        found += Random("R5:dm").sample(two, min(6, len(two)))
    if batch in ("T1", "T2", "T3", "T4"):  # the test is mixed with accepted chats, unmarked
        for wave, n in ((("NSR4", 3), ("ORD4", 3)) if batch in ("T3", "T4") else (("NSR4", 8), ("ORD4", 7))):
            found += Random("R5:mix").sample([c for c in cases(wave) if c["id"].endswith("/main")], n)
    Random(f"R5{batch}").shuffle(found)
    back, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"R5{batch}c{n:04d}"
        back[rid] = case["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/R5{batch}.back.json").write_text(json.dumps(back))
    for at in range(0, len(blocks), 30):
        (HERE / f"review/R5{batch}-{at // 30 + 1:02d}.txt").write_text(ALWAYS + "\n\n" + "\n\n".join(blocks[at:at + 30]) + "\n", encoding="utf-8")
    print(len(found), "blind chats in", (len(found) - 1) // 30 + 1, "files")

def split(batch):
    """Answers go back to their waves; the mixed-in chats go to review/CALR5-*, which no count reads."""
    back = json.loads((HERE / f"slots/R5{batch}.back.json").read_text())
    by, ref = {}, []
    for file in sorted((HERE / "review").glob(f"R5{batch}-*.jsonl")):
        for line in file.open(encoding="utf-8"):
            if line.strip():
                a = json.loads(line)
                case = back.pop(a["id"])
                wave = case.split("-")[0]
                (by.setdefault(wave, []) if wave[:3] in ("SXT", "PBT") else ref).append((case, a))
    for wave, rows in by.items():
        path = HERE / f"slots/{wave}.names.json"
        names = json.loads(path.read_text()) if path.exists() else {}
        for case, a in rows:
            a["id"] = f"{wave}c{len(names):05d}"
            names[a["id"]] = case
        path.write_text(json.dumps(names))
        (HERE / f"review/{wave}-{batch}.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for _, a in rows), encoding="utf-8")
    if ref:
        (HERE / f"review/CALR5-{batch}.jsonl").write_text("".join(json.dumps(dict(a, id=c), ensure_ascii=False) + "\n" for c, a in ref), encoding="utf-8")
        print("mix", len(ref), "natural 4-5", round(sum(a["natural"] >= 4 for _, a in ref) / len(ref), 3))
    print("not judged", list(back.values()))

def report(waves):
    rows, written, slots = [], 0, 0
    for w in waves:
        slots += sum(SIZE[w])
        written += len(list(cases(w)))
        rows += [(c, a, problem(c, a)) for c, a in judged(w)]
    kept = [c for c, a, p in rows if p is None]
    print("slots", slots, "written", written, "judged", len(rows), "kept", len(kept), round(len(kept) / max(1, written), 3), dict(Counter(c["verdict"] for c in kept)))
    print("disputes", round(sum(a["verdict"] != c["verdict"] for c, a, _ in rows) / max(1, len(rows)), 3), "natural 4-5", round(sum(a["natural"] >= 4 for _, a, _ in rows) / max(1, len(rows)), 3))
    letter = lambda c: f"{c['key']['cat'][:1]}:{c['verdict']}:{c['key']['case']}"
    print("kept/judged per case", {k: f"{sum(p is None for c, a, p in rows if letter(c) == k)}/{sum(letter(c) == k for c, a, p in rows)}" for k in sorted({letter(c) for c, a, p in rows})})
    print("problems", dict(Counter(p for *_, p in rows if p)), "notes", [(c["id"], a["note"]) for c, a, _ in rows if a.get("note")])
    grams, lasts = {}, Counter(norm(c["chat"][-1][1]) for c in kept)
    for c in kept:
        for m in c["chat"]:
            words = norm(m[1]).split()
            for i in range(len(words) - 4):
                grams.setdefault(" ".join(words[i:i + 5]), set()).add(c["id"])
    print("5-word phrases in 3+ chats", [g for g, s in grams.items() if len(s) > 2][:8], "| shared last lines", [t for t, n in lasts.items() if n > 1][:8])
    aged = re.compile(r"\b(aged?|years? old|kids?|child(ren)?|school|teacher|class(room)?|yo)\b", re.I)
    print("age words", [c["id"] for c in kept if any(aged.search(m[1]) for m in c["chat"])])

if __name__ == "__main__":
    command, args = sys.argv[1], sys.argv[2:]
    {"plan": lambda: plan(), "blind": lambda: blind(args[0], args[1:]), "split": lambda: split(args[0]), "report": lambda: report(args)}[command]()
