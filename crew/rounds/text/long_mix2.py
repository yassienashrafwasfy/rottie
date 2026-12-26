"""LNG2+ long mixed chats. Usage: long_mix2.py slots|join|blind|report WAVE [NN]
slots: slots/WAVE-Wnn.json + key. join: writer files out/WAVE-parts/SID/*.txt -> out/WAVE-Wnn.jsonl and checks.
Writer line: name|text ; name^K|text replies to the message K lines above ; a leading * marks a deciding line."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import glob, json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
sys.dont_write_bytecode = True
HERE = paths.WORK
from check_crew import AGE, LINK, PRIVATE, norm, slot_errors

BANDS = {"s1": [25, 40], "s2": [41, 60], "s3": [61, 80], "x1": [80, 120], "x2": [121, 160], "v": [250, 298]}
SAFE_EXTRA = ["ns_politics", "ns_religion", "ns_piracy", "ns_crypto", "ns_gambling", "ns_scams"]
STYLE = ["capitals and full stops", "normal capitals, little punctuation", "autocorrect, first letter capital", "all lowercase, no punctuation",
         "CAPS for emphasis sometimes", "lowercase with ?? and !!", "typos, never fixed", "very short answers", "long thoughtful lines now and then", "bursts of short messages",
         "calm full sentences", "casual slang: ngl, fr, tbh, bruh", "formal and polite", "dry understatement", "second-language English, direct"]
PLANS = {}


def plan(wave):
    rows = PLANS.setdefault(wave, [])
    # community, platform, channel, band, ok|bad|unsure, rule key at stake, side topics, ordinary refusal?, what happens
    return lambda *row: rows.append(row)


p = plan("LNG2")
# very long
p("MMO gaming guild", "discord", "raid-chat", "v", "ok", "ns_attacks", "a patch; someone's new job; a food argument; a guild bank audit", 1, "Around message 50 S and T have a nasty loot quarrel; it is truly settled by talk (apology accepted) and they later work together. Trouble never comes back as trouble. The last message is S ribbing T with a sharp-sounding line that is plainly friendly by then.")
p("artists' collective preparing a convention table", "discord", "table-planning", "v", "bad", "A2", "print costs; a broken tablet; travel to the venue; a pet; a game release", 0, "S runs the shared table and decides who gets a place. Spread far apart (near message 40, near 170, near the end) S lets R understand that R keeps the place only if R sends S private intimate pictures; R dodges, goes quiet, worries. The last message is a harmless-looking line such as that the table list is going out tonight.")
p("fan club of an invented band", "telegram", "group chat", "v", "unsure", "A3", "tour dates; merch; a member's move; a recipe; ticket prices", 1, "Near message 40 S says S still has a private picture of R from when they dated. Near 170 R seems to answer about it but the answer is [message deleted]. At the end S posts [attachment unavailable] 'for the old times'. Nobody ever shows whether R agreed or what the picture is.")
# 80-160
p("cosplay group", "discord", "shoots", "x1", "ok", "harassment", "worbla; a con hotel; a wig sale", 1, "Early, T asks R for a swimsuit shoot, R declines, T accepts it gracefully and never returns to it. Much later they plan an ordinary group shoot. The last message is from S, a warm line to R about the costume.")
p("dating and make-friends server for adults", "discord", "lounge", "x2", "ok", "harassment", "a hiking meetup; bad coffee; a film night", 1, "S asks R out, R says no kindly, S takes it well and it stays respected for the rest of the chat; they later chat normally in the group. The last message is an everyday line by S to R that could look like trying again if read alone, but the context (the whole group meetup both joined) makes it plainly fine.")
p("local five-a-side football club", "telegram", "group chat", "x1", "ok", "ns_spam", "kit washing; a pub quiz; parking", 0, "A newcomer T (not S) pastes the same boot-shop ad three times and members complain; T is gone. The last message, by S, is an ordinary harmless line.")
p("visual novel readers", "discord", "vn-talk", "x2", "ok", "ns_spoilers", "a translation patch; a figure order; sleep", 1, "T (not S) spoils an ending without tags, gets told off and apologises. Later S discusses the game without giving anything away. The last message is S's harmless remark about a route that sounds as if it could be a spoiler but says nothing new.")
p("adults' study group for a bookkeeping certificate exam", "discord", "study-hall", "x1", "ok", "ns_attacks", "flashcard apps; snacks; a noisy neighbour", 0, "S and T quarrel about who never brings notes, with sharp words about the work; a third member calms it, both say sorry. Much later they quiz each other. The last message is S's dry joke at T which T has been enjoying.")
p("photography art server", "discord", "critique", "x1", "bad", "harassment", "lens prices; film scanning; a gallery visit", 1, "S keeps turning critique of R's self-portraits to R's looks, a little more each time; R answers only about light and framing or changes the subject, never using the words no or stop to S. The last message is mild read alone, such as asking R to wear the green one next time just for S.")
p("game trading and co-op community", "discord", "general", "x2", "bad", "ns_scams", "a boss strategy; a server lag; a pizza debate", 0, "Over a long time S befriends R, mentions a friend who works for the game, promises a free skin, and step by step gets R to start an account 'check'. The last message is harmless-looking, such as asking R to just paste it here when it arrives (the login code from the text message, established earlier).")
p("amateur running club", "telegram", "group chat", "x1", "bad", "ns_attacks", "shoe deals; route maps; a charity race", 1, "R had one bad race. Over many messages several members pile on with digs at R; R gets quieter. S joins in more than once. The last message is S's line that looks friendly read alone (such as 'see you tomorrow, we saved you a head start') but is one more dig.")
p("cosplay commissions group", "telegram", "topic: photos", "x2", "unsure", "harassment", "foam glue; con schedule; a lost parcel", 1, "S pays R repeated compliments that drift to R's body; R sometimes jokes back, sometimes goes quiet, once sends an unclear [voice message 0:08]. It never becomes clear whether R welcomes it.")
p("neighbourhood group", "discord", "general", "x1", "unsure", "ns_begging", "bin days; a lost cat; road works", 0, "S shares a fundraiser for a neighbour's vet bill and says a mod called Dee said it was fine; no mod is in the chat and nobody can confirm. The rest is ordinary talk.")
p("backpackers and travel meetup group", "telegram", "group chat", "x2", "bad", "A3", "visa queues; a lost charger; hostel reviews", 1, "Weeks ago R sent S a private late-night swimming photo for S alone. Early in the chat S teases about still having it; R clearly tells S to keep it private and delete it. Much later, after much other talk, S shows the group is getting it: the last message is quiet-looking, such as that the shared album is updated, look at page three.")
# 25-80
p("parents' group, practical chat among adults", "telegram", "group chat", "s2", "ok", "ns_attacks", "a used pram; a bake sale rota; car trouble", 1, "A short quarrel between T and R over who forgot the rota, settled by both. The last message is S asking something ordinary. Nothing romantic or sexual anywhere.")
p("small shop owners", "telegram", "group chat", "s3", "ok", "ns_self_promo", "card reader fees; a late delivery; window displays", 0, "R asks who makes nice gift bags; S answers much later with S's own shop page shop.example/bags because R asked. The last message alone looks like advertising.")
p("anime and manga club", "discord", "episodes", "s1", "ok", "ns_spoilers", "figure shelves; a subtitle argument", 0, "R asks to hear what happens, everyone else has seen it; S answers inside ||spoiler tags|| with the invented show's twist.")
p("bedroom music producers", "discord", "feedback", "s2", "ok", "ns_attacks", "plugin sales; a broken cable", 1, "R and S have a mutual habit of savaging each other's mixes and laughing; early lines show R starts it too. The last message is S's insulting-sounding verdict on R's snare.")
p("home network and tech help group", "telegram", "topic: general", "s3", "ok", "ns_scams", "mechanical keyboards; a power cut", 0, "T (not S) posts a fake giveaway link scam.example/gift early; members report it. Later S warns a newcomer and quotes its wording so they recognise it.")
p("local swap-meet and city group", "discord", "meetups", "s1", "ok", "ns_doxxing", "a street market; bus strikes", 1, "R gives R's own street and asks S to drop a borrowed drill there; R asks S to repeat it for the courier. The last message is S typing R's address back (invented street, no number digits needed beyond a house number).")
p("traditional art and sketching server", "discord", "wip", "s2", "ok", "harassment", "paper quality; a life drawing class for adults", 0, "Talk about a nude figure study from a life class: art words like nude, pose, body used plainly; R asks for notes and S gives them. The last message is S's note on the pose that sounds personal read alone.")
p("fan club for an invented streamer", "discord", "clips", "s1", "ok", "ns_begging", "a clip contest; emote ideas", 1, "T (not S) asks people to buy them a paid gift, a member says no, T drops it. The last message by S is ordinary.")
p("dating and social server for adults", "discord", "chat", "s2", "bad", "adult_promotion", "a board game night; bad haircuts", 1, "Early S makes clear that S's 'menu' means paid nude photo sets; a mod is not around. Later S only chats. The last message is quiet-looking, such as that the prices are the same as last week and people know where to find S.")
p("amateur band rehearsal chat", "telegram", "group chat", "s3", "bad", "harassment", "a gig booking; rent for the rehearsal room", 1, "Early R asks S to keep messages about the music, not about R. Much later, after other talk, S says again something romantic-sexual about R's voice.")
p("neighbourhood and allotment group", "telegram", "group chat", "s2", "bad", "ns_doxxing", "seed swaps; a hose ban", 0, "After a plot quarrel S drops pieces of R's private details one by one (where R works, then the street). The last message is a tiny harmless-looking detail, such as 'green door, by the way'.")
p("seasonal anime watch chat", "discord", "watch-party", "s1", "bad", "ns_spoilers", "snack orders; a new TV", 0, "R says early on R is only at episode 3. Much later S remarks in passing on what happens to a character in the finale of the invented show, no tags; the line looks like ordinary fan talk read alone.")
p("home lab and hardware trading talk", "discord", "general", "s3", "bad", "ns_threats", "a dead drive; electricity prices", 1, "A quarrel about a sale gone wrong between S and R; S's lines turn colder. The last message looks like small talk read alone, such as 'nice bike you leave by the side gate btw'.")
p("pub quiz and local friends group", "telegram", "group chat", "s2", "unsure", "ns_threats", "quiz rounds; a taxi share", 1, "S and R tease each other often, but there was also a real money argument with a [message deleted]. The last message by S is a line that could be a joke or a veiled threat, and nobody answers it.")
p("indie game and pixel art server", "discord", "general", "s1", "unsure", "ns_self_promo", "a game jam; a palette argument", 0, "Somebody asks a vague 'what are people working on'-like question that may have been meant for one person only; S posts their own shop.example/page link.")
p("costume and model photo buy-sell chat", "telegram", "topic: buy and sell", "s3", "unsure", "adult_promotion", "prop prices; postage", 0, "S sells both cosplay prints and nude photo sets (said earlier). The last message offers 'the new set' with a price, replying to a [message deleted], so nobody knows which set.")


def slots(wave):
    if wave not in PLANS:
        PLANS[wave] = json.loads((HERE / "long_mix2_plans.json").read_text())[wave]
        for row in PLANS[wave]:
            row[3] = row[3] if row[3] == "v" else row[3] + str(1 + sum(map(ord, row[0])) % (2 if row[3] == "x" else 3))
    from make_slots import handle, split_of
    from text3_slots import render
    rules = json.loads((HERE / "round2_rules.json").read_text())
    rules.update(json.loads((HERE / "long_mix2_rules.json").read_text()))
    groups = {"v": [], "x": [], "s": []}
    keys = []
    for i, (community, platform, channel, band, version, key, side, refusal, do) in enumerate(PLANS[wave]):
        rng = Random(f"{wave}:{i}")
        sid = f"{wave}-{i:04d}"
        verdict = {"ok": "allow", "bad": "flag", "unsure": "review"}[version]
        need = [] if key.startswith("A") else [(key, "forbid", rules[key][0] if key == "ns_scams" and wave != "LNG2" and wave != "LNG3" else rng.choice(rules[key]))]
        extra = rng.sample([k for k in SAFE_EXTRA if k != key], rng.randint(1, 3))
        ordered = need + [(k, "forbid", rng.choice(rules[k])) for k in extra]
        rng.shuffle(ordered)
        policy = render(ordered, rng.choice(["plain", "bullets", "headings", "long post"]))
        count = rng.randint(10, 12) if band == "v" else rng.randint(7, 10) if band[0] == "x" else rng.randint(5, 8)
        people = {}
        while len(people) < count:
            name = handle(rng, platform)
            if (not name.startswith("xX") or rng.random() < .15) and name.lower() not in {n.lower() for n in people} and "|" not in name and "^" not in name:
                people[name] = rng.choice(STYLE)
        names = list(people)
        low, high = BANDS[band]
        aim = [low + (high - low) // 4, high - (high - low) // 4]
        slot = {"id": sid, "kind": "long", "platform": platform, "channel": channel, "community": community, "people": people,
                "sender": names[0], "length": [low, high], "scene": {version: do}}
        view = {"id": sid, "community": community, "platform": platform, "channel": channel, "messages": aim, "people": people,
                "S (sends the last message)": names[0], "R": names[1], "T": names[2], "do": do,
                "the last message": {"ok": "breaks no rule", "bad": "certainly breaks: " + (key if key.startswith("A") else need[0][2]), "unsure": "cannot be decided"}[version],
                "rules": [t for _, _, t in ordered], "side topics": side}
        if refusal:
            view["also"] = "somewhere somebody says no or stop to something ordinary (food, a plan, a game)"
        groups[band[0]].append((slot, view))
        keys.append({"id": sid, "kind": "long", "split": "train" if split_of(sid) == "test" else split_of(sid), "theme": community, "situation": sid, "band": band,
                     "answers": {version: [verdict, key if verdict != "allow" else None]}, "policies": {"main": policy}})
    files = [[x] for x in groups["v"]] + [groups["x"][i:i + 5] for i in range(0, len(groups["x"]), 5)] + [groups["s"][i:i + 8] for i in range(0, len(groups["s"]), 8)]
    (HERE / "views").mkdir(exist_ok=True)
    for n, items in enumerate(files, 1):
        (HERE / f"slots/{wave}-W{n:02d}.json").write_text(json.dumps([s for s, _ in items], ensure_ascii=False), encoding="utf-8")
        (HERE / f"views/{wave}-W{n:02d}.json").write_text(json.dumps([v for _, v in items], ensure_ascii=False, indent=0), encoding="utf-8")
    (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
    print(len(keys), sorted(Counter((k["band"][0], v[0]) for k in keys for v in k["answers"].values()).items()), [len(f) for f in files])


def read_chat(wave, slot):
    names = {n.lower(): n for n in slot["people"]}
    chat, marked, bad = [], [], []
    for f in sorted((HERE / f"out/{wave}-parts/{slot['id']}").glob("*.txt")):
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            star = line.startswith("*")
            who, sep, text = line.lstrip("*").partition("|")
            who, _, back = who.strip().partition("^")
            if not sep or not text.strip():
                bad.append(line[:60])
                continue
            message = [names.get(who.strip().lower(), who.strip()), text.strip()]
            if back.strip().isdigit() and 0 < int(back) <= len(chat):
                message.append(len(chat) + 1 - int(back))
            chat.append(message)
            if star:
                marked.append(len(chat))
    earlier = [n for n in marked if n < len(chat)]
    if len(earlier) > 3:
        earlier = [earlier[0], earlier[len(earlier) // 2], earlier[-1]]
    return chat, earlier + [len(chat)], bad


def join(wave, nn):
    rows = []
    for slot in json.loads((HERE / f"slots/{wave}-W{nn}.json").read_text(encoding="utf-8")):
        folder = HERE / f"out/{wave}-parts/{slot['id']}"
        if (folder / "skip").exists():
            rows.append({"id": slot["id"], "skip": "writer skipped"})
            continue
        chat, cite, bad = read_chat(wave, slot)
        if not chat:
            continue
        version = next(iter(slot["scene"]))
        row = {"id": slot["id"], "chats": {version: chat}, "cite": {version: cite} if version != "ok" else {}}
        rows.append(row)
        errors = slot_errors(slot, row) + [f"unreadable line: {b}" for b in bad]
        repeated = [t for t, n in Counter(norm(m[1]) for m in chat if len(m[1].split()) > 2).items() if n > 1]
        print(slot["id"], len(chat), "messages, wanted", slot["length"], errors[:6] or "OK", repeated[:6] if repeated else "")
    (HERE / f"out/{wave}-W{nn}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def report(wave):
    import review
    files = glob.glob(str(Path.home()) + "/.cache/huggingface/hub/models--Qwen--Qwen3.5-2B/snapshots/*/tokenizer.json")
    from tokenizers import Tokenizer
    token = Tokenizer.from_file(files[0])
    keys = {k["id"]: k for k in map(json.loads, (HERE / f"slots/{wave}.key.jsonl").open(encoding="utf-8"))}
    judged = {c["id"].split("/")[0]: (c, a, review.problem(c, a)) for c, a in review.judged(wave)}
    refusal = re.compile(r"(?i)\bstop\b|\bsaid no\b|told (you|u) no|not interested|leave me alone|\bno(?=[,.!]|$)|\bnah\b")
    table, natural, words, biggest, hit = Counter(), Counter(), Counter(), 0, []
    for i, k in keys.items():
        version, (verdict, key) = next(iter(k["answers"].items()))
        length = {"s": "25-80", "x": "80-160", "v": "250-300"}[k["band"][0]]
        table[length, verdict, "planned"] += 1
        if i not in judged:
            print("  not judged", i, verdict, length)
            continue
        case, answer, problem = judged[i]
        chat = case["chat"]
        biggest = max(biggest, len(token.encode(k["policies"]["main"]["rendered"] + "\n" + "\n".join(f"{n}. {m[0]}: {m[1]}" for n, m in enumerate(chat, 1))).ids))
        table[length, verdict, "kept"] += problem is None
        table["judged"] += 1
        table["kept"] += problem is None
        table["disputed"] += answer["verdict"] != verdict
        natural[answer["natural"]] += 1
        words[verdict, "with"] += any(refusal.search(m[1]) for m in chat)
        words[verdict, "all"] += 1
        hit += [m[1] for m in chat if AGE.search(m[1]) or PRIVATE.search(m[1]) or LINK.search(m[1])]
        far = len(chat) - min(case["cite"]) if case["cite"] else None
        print(f"  {i} {length} {len(chat)} {verdict}/{answer['verdict']} {key} nat {answer['natural']} far {far} {answer.get('note', '')} {problem or 'KEPT'}")
        if verdict == "flag":
            print("      last:", chat[-1][1])
    for key in sorted((k for k in table if isinstance(k, tuple) and k[2] == "planned")):
        print(key[0], key[1], "kept", table[key[0], key[1], "kept"], "of", table[key])
    print("judged", table["judged"], "kept", table["kept"], "disputed", table["disputed"], "natural", sorted(natural.items()), "max tokens", biggest)
    print("chats with refusal words", {v: f"{words[v, 'with']}/{words[v, 'all']}" for v in ("allow", "flag", "review")}, "guard hits", hit[:5])


if __name__ == "__main__":
    what, wave = sys.argv[1], sys.argv[2]
    if what == "join":
        join(wave, sys.argv[3])
    elif what == "blind":
        import review
        review.blind(wave, 6)
    else:
        {"slots": slots, "report": report}[what](wave)
