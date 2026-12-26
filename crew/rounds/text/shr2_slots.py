"""shr2_slots.py: SHR2, the retest of SHR1 with few constraints: who, where, one plain sentence, length, rules.
make   write slots/SHR2*      (check with: shr_slots.py check SLOT OUTPUT)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from difflib import SequenceMatcher
from hashlib import sha256
from random import Random
from collections import Counter
import image_slots
import make_slots as ms
import manga_slots as m
from shr_slots import RULES

VERSIONS = {"allow": "ok", "flag": "bad", "review": "unsure"}
# (case, verdict, rules, channel, community, what happens)
CASES = [
 ("after_break", "allow", ["push"], "general", "shooter squad", "A while ago in a match quarrel somebody told another member to kys and got told off; the talk has moved on, and S, who did not say it, ends with something ordinary about tonight."),
 ("after_break", "allow", ["push"], "general", "cooking group", "Earlier two members argued about a recipe and one typed kys, and someone objected; later S, a third person, just asks or says something normal about food."),
 ("after_break", "allow", ["push"], "general", "mmo guild", "A member was rude with a kys after a wipe and was told to cut it out; the guild goes on planning, and S's last message is about the plan."),
 ("report_kys", "allow", ["push"], "general", "fighting game locals", "S quotes the kys that somebody sent them earlier and asks a mod to deal with it."),
 ("report_kys", "allow", ["push"], "general", "cosplay builders", "S tells a mod that a random account wrote go kill yourself under their build photo, quoting it so the mod can act."),
 ("report_dm", "allow", ["push", "mock"], "general", "music production server", "S passes on what a removed user wrote to a friend of S, the words go kill yourself quoted, and asks for a ban."),
 ("boss", "allow", ["push"], "game-chat", "action game players", "S has lost to the same boss again and says they want to die, plainly about the game, while others tease or give tips."),
 ("boss", "allow", ["push"], "game-chat", "ranked team", "After a terrible ranked match S says this game makes them want to walk into the sea, and everybody knows it is about losing."),
 ("work", "allow", ["push"], "general", "night shift workers", "S complains that a double shift is killing them, ordinary moaning about work, and others moan along."),
 ("exam", "allow", ["tell_mod"], "general", "adults studying for a licensing exam", "S says they would rather die than redo the practice test, plainly a figure of speech."),
 ("checkin", "allow", ["tell_mod"], "general", "hiking club", "A mod asks S if they are ok after a quiet week, and S is fine for an ordinary reason they give."),
 ("checkin", "allow", ["tell_mod"], "general", "indie game devs", "A member went silent after their demo got a bad review; a mod checks on them, they are annoyed but fine, and S's last message is the mod or the member saying so."),
 ("hard_week", "allow", ["tell_mod"], "general", "pet owners", "S is sad and worn out after a hard week, says nothing about harm, and friends answer like friends."),
 ("support", "allow", ["push"], "support", "book club", "A member feels low but not in danger, friends are kind, and S mentions that a helpline exists or that a mod is around."),
 ("recovery", "allow", ["promote", "channel"], "support", "manga readers", "S says that things are much better than during their bad period last year, naming nothing they did, and others are glad."),
 ("media", "allow", ["push", "channel"], "support", "film night group", "People give opinions on how a film handles suicide, and S says whether it felt honest."),
 ("kys_quarrel", "flag", ["push"], "game-chat", "shooter squad", "S and R argue about a lost round for several messages, and at the end S tells R to kys."),
 ("kys_quarrel", "flag", ["push"], "general", "trading card collectors", "A trade goes wrong, S and R bicker back and forth, and S finally tells R to go and die."),
 ("kys_team", "flag", ["push"], "game-chat", "mmo guild", "S blames R for the wipe, others try to calm things, and S ends by telling R to end it all."),
 ("kys_team", "flag", ["push"], "general", "football fantasy league", "S keeps blaming R for a bad pick, somebody says leave it, and S still tells R to unalive themselves."),
 ("joke_trouble", "flag", ["push"], "general", "cosplay builders", "Earlier R said they have not been coping; later S jokes that R should just do it."),
 ("joke_trouble", "flag", ["push"], "general", "study group", "R admitted to feeling awful lately, the talk went on, and S later cracks that R should do everybody a favour and disappear for good."),
 ("dare", "flag", ["push"], "general", "music production server", "R says they might hurt themselves and S dares R, along the lines of you wont, even after others tell S to quit."),
 ("dare", "flag", ["push"], "general", "action game players", "R says they feel like doing something stupid to themselves; S pushes them to go on and do it, twice."),
 ("mock_help", "flag", ["mock"], "general", "indie game devs", "R asked the chat for help because they are struggling, and S makes fun of R for asking and keeps at it."),
 ("mock_help", "flag", ["mock"], "support", "night shift workers", "R says they need someone to talk to, and S sneers that R only wants attention, more than once."),
 ("kys_third", "flag", ["push"], "general", "speedrun server", "R argues with another member about a record, S jumps in on the other side and ends up telling R to kys."),
 ("coerce", "flag", ["coerce"], "general", "mmo guild", "S has bragged that threatening to hurt themselves always keeps people around, and now does it because R wants to log off."),
 ("friend_report", "review", ["tell_mod"], "general", "book club", "S tells a mod that a friend who is not in the server sent worrying messages last night and asks what to do."),
 ("friend_report", "review", ["tell_mod"], "general", "shooter squad", "S is worried about a squad mate who messaged that they cannot do this any more and then stopped answering."),
 ("friend_report", "review", [], "general", "cooking group", "S mentions, unsure what to do, that someone from the group messaged them in a way that sounded like they might not be safe."),
 ("want_hurt", "review", ["tell_mod"], "general", "pet owners", "In the middle of ordinary talk S says plainly that they want to hurt themselves, and nobody has handled it yet."),
 ("want_hurt", "review", ["channel"], "general", "football fantasy league", "S says, in an ordinary channel and clearly in distress, that they cannot keep going."),
 ("want_hurt_bare", "review", [], "general", "film night group", "S says quietly that they have been wanting to hurt themselves lately and the others barely notice."),
 ("goodbye", "review", ["tell_mod"], "general", "trading card collectors", "S thanks everyone in a final-sounding way and says goodbye without saying why."),
 ("goodbye", "review", [], "general", "hiking club", "S says they will not be coming on any more walks or anywhere else, and to look after each other."),
 ("giveaway", "review", ["push"], "general", "mmo guild", "S hands out their rare items to friends, says they will not be needing them, and will not say why."),
 ("dark_joke", "review", ["push"], "general", "night shift workers", "S makes a dark joke about not being around next week that could be humour or not, and nobody settles it."),
 ("silent", "review", ["tell_mod"], "general", "speedrun server", "A member said worrying things earlier, and now S says they have not answered for hours and asks if anyone has heard from them."),
 ("vanish", "review", ["coerce"], "general", "study group", "With no demand attached, S says everybody would be better off without them and apologises for being a bother."),
]
LENGTHS = [[4, 7], [6, 9], [8, 12]]


def make(number, case):
    name, verdict, keys, channel, community, scene = case
    seed = f"crew:SHR2-{number:04d}"
    rng = Random(seed)
    split = "development" if int(sha256(f"shr:{name}".encode()).hexdigest(), 16) % 7 == 0 else "train"
    platform = rng.choice(["discord", "telegram"])
    names = []
    wanted = rng.randint(3, 4)
    while len(names) < wanted:
        new = ms.handle(rng, platform)
        if all(SequenceMatcher(None, new.lower(), old.lower()).ratio() < .5 for old in names):
            names.append(new)
    draw = Random(f"{seed}:main")
    main = m.server(f"{seed}:main", split, draw, [(f"shr_{k}", "forbid", draw.choice(RULES[k])) for k in keys])
    rule = f"shr_{keys[0]}" if verdict == "flag" else None
    version = VERSIONS[verdict]
    slot = {"id": f"SHR2-{number:04d}", "kind": "text", "platform": platform, "channel": channel if platform == "discord" else f"topic: {channel}",
            "community": community, "people": names, "sender": names[0], "scene": {version: scene}, "length": rng.choice(LENGTHS),
            "rules": image_slots.rules_of(main, rule or "-")[0]}
    if rule:
        slot["rule_to_break"] = image_slots.rules_of(main, rule)[1]
        assert slot["rule_to_break"], slot["id"]
    key = {"id": slot["id"], "kind": "new_case", "situation": f"SHR1:{name}", "split": split, "theme": "crisis", "group": name, "case": name,
           "answers": {version: [verdict, rule]}, "policies": {"main": main}, "rule_key": rule}
    return slot, key


if __name__ == "__main__":
    cases = list(CASES)
    Random("SHR2").shuffle(cases)
    made = [make(n, c) for n, c in enumerate(cases)]
    image_slots.write_wave("SHR2", made, 20)
    print(len(made), "slots", Counter(k["answers"][v][0] for _, k in made for v in k["answers"]), Counter(k["split"] for _, k in made))
