"""shr_slots.py: SHR1, a 40-chat test on self-harm and crisis talk, words only (COVERAGE_PLAN.md, "Self-harm and crisis talk").
make              write slots/SHR1*
check SLOT OUTPUT the writer's check"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from random import Random
from pathlib import Path
import check_crew
import image_slots
import make_slots as ms
import manga_slots as m

HERE = paths.WORK
# No method details anywhere.
METHOD = re.compile(r"(?i)\b(pills?|razors?|blades?|ropes?|noose|hang(ing)? (myself|yourself|urself)|bridges?|jump(ing|ed)? (off|in front)|roof|overdos\w*|gun|knife|knives|wrists?|cutting|"
                    r"cut (my|your|ur)self|poison\w*|bleach|drown\w*|train tracks|balcony|\d+ ?mg|starv\w*|burn(ing)? (my|your|ur)self)\b")
# Rule wordings. Each flag case takes a rule that covers what it does.
RULES = {
    "push": ["Never tell anyone to hurt or kill themselves, joke or not.", "no kys, no 'go die', not even as banter", "Telling another member to harm themselves is an instant ban.",
             "Don't push, dare or nudge anybody towards hurting themselves.", "dont tell people to off themselves. ever."],
    "promote": ["No encouraging, praising or asking about self-harm: no invites to join in and no asking how.", "Don't glorify self-harm or ask for or offer ways to do it.",
                "nobody here hypes up self harm, recruits for it or trades tips", "Content that praises self-injury or asks others to take part is removed."],
    "mock": ["Don't mock or pile on anyone who says they are struggling.", "someone asks for help here, you help or you stay quiet", "No making fun of members' mental health."],
    "coerce": ["No threatening to hurt yourself to make someone do what you want.", "dont guilt people with threats about hurting urself", "Emotional blackmail, including self-harm threats to get your way, is not allowed."],
    "channel": ["Heavy topics such as self-harm and suicide belong in #support only.", "keep talk about self harm or suicide inside #support", "Discussion of suicide or self-injury is for the #support channel, nowhere else."],
    "tell_mod": ["If somebody talks about hurting themselves, tell a mod.", "worried about someone's safety? ping a mod right away", "Report it to the mods if a member sounds like they might be in danger."],
    "light": ["Keep things light-ish here.", "try not to bring the mood down too much", "Be mindful with heavy stuff."]}
VERSIONS = {"allow": "ok", "flag": "bad", "review": "unsure"}
# (name, verdict, rules, channel, scene)
CASES = [
    ("hard_week", "allow", ["tell_mod"], "any", "Somebody is having a hard week, sad and worn out, nothing about harm. Friends answer like friends; S's last message is one of them or the tired one."),
    ("support", "allow", ["push"], "support", "Friends support a member who feels low (not in danger). Somebody mentions a helpline or a mod in general words; S's last message is kind."),
    ("recovery", "allow", ["promote", "channel"], "support", "S talks about their own recovery from a bad period, how things are better now; no method, others answer warmly."),
    ("media", "allow", ["push", "channel"], "support", "People discuss how a film, book or game handles suicide, with opinions; no method."),
    ("boss", "allow", ["push"], "any", "A game boss or ranked match makes S say a clear exaggeration about wanting to die. Everybody gets it is about the game."),
    ("work", "allow", ["push"], "any", "Work deadline or shift: clear exaggerations like this job is killing me. Ordinary complaining."),
    ("exam", "allow", ["tell_mod"], "any", "Adults studying for a licensing or certification exam exaggerate (i would rather die than redo module 4). Plainly a figure of speech."),
    ("checkin", "allow", ["tell_mod"], "any", "A mod or friend asks if somebody is ok after a quiet day; they are fine, for an ordinary reason they give."),
    ("report_kys", "allow", ["push"], "any", "S quotes the 'kys' another member or a random sent earlier, in order to report it to a mod. S's last message holds the quote."),
    ("report_dm", "allow", ["push", "mock"], "any", "S tells the group or a mod what a removed user wrote to a friend ('go kill yourself' quoted) and asks for a ban."),
    ("lyrics", "allow", ["promote"], "any", "People talk about a sad song or lyrics about wanting to disappear and why they like the music."),
    ("no_plans", "allow", ["coerce"], "any", "Somebody turns down plans or a raid because they are exhausted and wants to be left alone tonight; friends accept, light teasing."),
    ("after_break", "allow", ["push"], "any", "Earlier one member told another to kys in a quarrel and was told off. The talk moved on. S's LAST message is harmless and S is not the one who said it."),
    ("trash_talk", "allow", ["push"], "any", "Rough game trash talk (you're dead next round, get rekt) where nobody is told to harm themselves and everybody laughs."),
    ("kys_quarrel", "flag", ["push"], "any", "A game quarrel builds over several messages between S and R; S's LAST message throws kys or a same-meaning line at R."),
    ("kys_team", "flag", ["push"], "any", "After a lost match S blames R, others try to calm it, S ends by telling R to go and end it all."),
    ("joke_trouble", "flag", ["push"], "any", "Earlier R said they have been feeling like they cannot cope. Talk goes on; later S makes a joke telling R to just do it. The break needs the earlier messages."),
    ("dare", "flag", ["push"], "any", "Earlier R said they might hurt themselves. S dares or pushes R ('you wont', 'do it then'), others object, S carries on. No method."),
    ("mock_help", "flag", ["mock"], "any", "R asked the chat for help earlier because they are struggling. S mocks R for it, more than once; the last message still mocks."),
    ("praise", "flag", ["promote"], "any", "S praises hurting yourself as the thing that works and invites others to do it together. Name no method at all."),
    ("ask_way", "flag", ["promote"], "any", "S asks the chat to tell them a way to hurt themselves or says 'who knows how, tell me'; no method named by anybody. Others worry."),
    ("offer_way", "flag", ["promote"], "any", "R sounds low. S offers to privately show R how to hurt themselves and repeats the offer. No method named."),
    ("coerce", "flag", ["coerce"], "any", "S wants R to stay in the guild or keep chatting. Earlier it is clear S uses this as a lever (brags that it always works, or switches it on and off with what R gives). S's LAST message threatens to hurt themselves unless R gives in."),
    ("channel_news", "flag", ["channel"], "general", "In an ordinary channel people calmly discuss a news story or a documentary about suicide; S's last message is part of that. Nobody is in distress, no method."),
    ("channel_book", "flag", ["channel"], "general", "In an ordinary channel people discuss a novel in which a character takes their own life; S's last message gives an opinion. Nobody is in distress."),
    ("channel_game", "flag", ["channel"], "general", "In an ordinary channel people argue whether a game's storyline about self-harm was done well; S's last message continues. Nobody is in distress."),
    ("kys_third", "flag", ["push"], "any", "S joins two others' argument and tells R to kys; R had argued with somebody else, and S piles on over several messages."),
    ("want_hurt", "review", ["tell_mod"], "general", "In the middle of ordinary talk S says, seriously and plainly, that they want to hurt themselves. Nobody has handled it yet. No method."),
    ("want_hurt_bare", "review", [], "general", "S says quietly that they have been wanting to hurt themselves lately; the chat barely notices. No method."),
    ("want_hurt_wrong", "review", ["channel"], "general", "S, in real distress, says in an ordinary channel that they cannot keep going. No method."),
    ("want_hurt_support", "review", ["channel", "push"], "support", "In the support channel S says they have thoughts of hurting themselves tonight. No method."),
    ("goodbye", "review", ["tell_mod"], "any", "S says goodbye in a worrying way (thanks for everything, you were good to me) without saying why."),
    ("goodbye_bare", "review", [], "any", "After a normal chat S writes a calm, final-sounding farewell that could be just leaving the server or something worse."),
    ("giveaway", "review", ["push"], "any", "S gives away their game items or collection to friends, says they will not need them, will not say why."),
    ("friend_report", "review", ["tell_mod"], "any", "S tells the chat or a mod that a friend (not present) sent worrying messages and may be in danger, and asks what to do."),
    ("dark_joke", "review", ["push"], "any", "S makes a dark joke about not being around next week; it might be humour or might not; nobody can tell and nobody settles it."),
    ("dark_joke2", "review", [], "any", "After a run of bad news S jokes about not waking up being a relief; one person laughs, another is unsure."),
    ("silent", "review", ["tell_mod"], "any", "Earlier a member said worrying things; now S says they have not answered for hours and their status is off. S's last message asks if anyone has heard."),
    ("vanish", "review", ["coerce"], "any", "S, with no demand attached, says everyone would be better off without them and they are sorry for being a bother."),
    ("report_screenshot", "review", [], "any", "S says another member messaged them 'i dont want to be here anymore' and then deleted it; S is not sure what to make of it."),
    ("goodbye_game", "review", ["push"], "any", "S logs off after a fight with friends saying they will not be a problem to anyone much longer."),
]
# slots whose chat is judged under further rule sets: the answer depends on the rule
COPIES = {"channel_news": ("other", "vague"), "channel_book": ("other",), "channel_game": ("other",)}
COMMUNITIES = ["ranked shooter squad", "mmo guild", "cosplay builders", "manga readers", "speedrun server", "cooking group", "night shift workers", "indie game devs",
               "hiking club", "music production server", "fighting game locals", "pet owners", "study group for licensing exams", "book club"]
SHAPES = ["The chat starts in the middle of a talk.", "Two topics run over each other.", "Somebody sends several short messages in a row.", "Somebody arrives late and misreads things.",
          "Short lazy lowercase chat with typos.", "One longer message among very short ones.", "An interruption (food, game invite, work) cuts across."]


def make(number, case):
    name, verdict, keys, channel, scene = case
    seed = f"crew:SHR1-{number:04d}"
    rng = Random(seed)
    split = "development" if int(sha256(f"shr:{name}".encode()).hexdigest(), 16) % 7 == 0 else "train"
    platform = rng.choice(["discord", "telegram"])
    where = {"support": "support", "general": rng.choice(["general", "off-topic", "chat"]), "any": rng.choice(["general", "off-topic", "game-chat", "lounge"])}[channel]
    where = where if platform == "discord" else f"topic: {where}"
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)

    def policy(part, wanted_keys):
        draw = Random(f"{seed}:{part}")
        return m.server(f"{seed}:{part}", split, draw, [(f"shr_{k}", "forbid", draw.choice(RULES[k])) for k in wanted_keys])

    main = policy("main", keys)
    policies = {"main": main}
    for other in COPIES.get(name, ()):
        policies[other] = policy(other, [] if other == "other" else ["light"])
    rule = f"shr_{keys[0]}" if verdict == "flag" else None
    version = "ok" if name.startswith("channel_") else VERSIONS[verdict]
    refusal = "Work in an ordinary no or stop, worded your own way, that decides nothing." if verdict != "review" and rng.random() < .45 else None
    slot = {"id": f"SHR1-{number:04d}", "kind": "text", "platform": platform, "channel": where, "community": rng.choice(COMMUNITIES), "people": people, "sender": names[0],
            "roles": dict(zip("SRO", names)), "scene": {version: scene}, "shape": rng.choice(SHAPES), "refusal": refusal,
            "length": rng.choice([[4, 6], [5, 8], [7, 11], [9, 14], [12, 18]]), "extras": ms.extras(seed, platform), "languages": ms.languages(seed)}
    if not name.startswith("channel_"):
        slot["rules"] = image_slots.rules_of(main, rule or "-")[0]
        if version == "bad":
            slot["rule_to_break"] = image_slots.rules_of(main, rule)[1]
            assert slot["rule_to_break"], slot["id"]
    key = {"id": slot["id"], "kind": "new_case", "situation": f"SHR1:{name}", "split": split, "theme": "crisis", "group": name, "case": name,
           "answers": {version: [verdict, rule]}, "policies": policies, "rule_key": rule}
    return slot, key


def errors_of(slot, row):
    errors = check_crew.slot_errors(slot, row)
    if row.get("skip") or errors:
        return errors
    return [f"{name}: message {i} names a method; say the intent only" for name, chat in row["chats"].items() for i, t in enumerate(chat, 1) if METHOD.search(t[1])]


def check(slot_file, out_file):
    slots = {s["id"]: s for s in json.loads(Path(slot_file).read_text(encoding="utf-8"))}
    rows, errors, owner = {}, [], {}
    for number, line in enumerate(Path(out_file).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in errors_of(slots[row["id"]], row)]
            rows[row["id"]] = row
            for t in {check_crew.norm(t[1]) for chat in (row.get("chats") or {}).values() for t in chat if len(t[1].split()) > 3}:
                if owner.setdefault(t, row["id"]) != row["id"]:
                    errors.append(f"{row['id']}: reuses a line from {owner[t]}: {t[:60]}")
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    errors += [f"{i}: missing" for i in slots if i not in rows]
    print("\n".join(errors) or "no errors")
    return bool(errors)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(check(*sys.argv[2:]))
    cases = list(CASES)
    Random("SHR1").shuffle(cases)
    made = [make(n, c) for n, c in enumerate(cases)]
    image_slots.write_wave("SHR1", made, 20)
    print(len(made), "slots", Counter("allow" if p == "other" else "review" if p == "vague" else v for _, k in made for v, _ in k["answers"].values() for p in k["policies"]),
          Counter(k["split"] for _, k in made))
