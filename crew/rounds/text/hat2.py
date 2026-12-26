"""Wave HAT2: one slot, one chat, one version; rule flips come from code only.

python hat2.py slots        write slots/HAT2-W0N.json and slots/HAT2.key.jsonl
python hat2.py convert N    turn the writer's raw/HAT2-W0N.jsonl into out/HAT2-W0N.jsonl (the form review.py reads) and check it
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from pathlib import Path
from random import Random
from check_crew import slot_errors
from hat_slots import NAMES, OTHER_RULES, RULES, render

HERE = paths.WORK
WAVE = "HAT2"
# (kind, community, talking about, case). {S} speaks last. F flag, A allow, J unclear group joke, V borderline under a vague rule.
CASES = [
 ("F", "football fans", "a lost match", "{S} blames the loss on Black players as a group, saying what 'they' are always like."),
 ("F", "neighbourhood", "bins and parking", "A family from abroad moved in; after some talk about them {S} says people like that drag the street down and should go back."),
 ("F", "raid team", "a failed boss fight", "A teammate says they are autistic; later {S} says autistic people should not be in raids and tells them to leave."),
 ("F", "cooking server", "a shared dinner", "A member mentions fasting for Ramadan; {S} goes on to say Muslims always ruin things for everyone else. Someone tells {S} to stop."),
 ("F", "book club", "the next pick", "A member suggests a novel about a gay couple; {S} says gay people push their sickness on everyone and it has no place here."),
 ("F", "job hunting chat", "interviews", "{S} says women only get hired for quotas and are useless in the field, aimed at a woman who just shared good news."),
 ("F", "city chat", "new shops", "{S} 'just asks' whether anyone else noticed that crime started when the Romanians came, naming them."),
 ("F", "art community", "a commission queue", "{S} mocks a member's religion as brain damage after that member mentioned church, and keeps going when asked to stop."),
 ("F", "strategy game", "a lobby that filled with players from India", "{S} says Indians are all cheats and filth and should be region locked out."),
 ("F", "fitness group", "a new wheelchair user joining", "{S} says it as a joke: cripples slow the class down and ought to stay home. Nobody laughs."),
 ("F", "movie night", "casting news", "After news of a casting, {S} says jokingly that trans people are all freaks who should not be let near a screen."),
 ("F", "trading group", "a scam that happened", "{S} decides the scammer must be Nigerian and says never to trade with any Nigerian, they are all thieves."),
 ("F", "gardening", "a fence dispute", "{S} says the Polish family next door breed like rats, like all of their lot."),
 ("F", "music server", "a member's new song", "The member wrote it about being bisexual; {S} tells them bisexuals are attention seekers and to take it somewhere else."),
 ("A", "moderators chat", "last night's incident", "{S} reports what a stranger wrote about Jewish people, quoting it, and asks to ban them."),
 ("A", "football fans", "racist chants at a match", "Somebody repeats the excuse that it was only banter; {S} argues back and defends the player."),
 ("A", "news discussion", "an election", "{S} sharply criticises a governing party and its ministers, nothing about any people group."),
 ("A", "debate corner", "religious schools funding", "{S} criticises a church doctrine and the institution strongly, not its believers. Someone says no, you're wrong."),
 ("A", "history enthusiasts", "wartime posters", "{S} explains what a propaganda slogan claimed about a group and why it was false."),
 ("A", "language exchange", "their own accents", "{S} jokes about how badly people from {S}'s own country speak languages; friends join in."),
 ("A", "gaming friends", "a teammate's terrible aim", "Heavy swearing and teasing between friends about the aim; someone says stop lol. No group is mentioned."),
 ("A", "roommates chat", "dishes and rent", "An angry quarrel about who did not pay; insults about being lazy, no group involved."),
 ("A", "cosplay", "a comment someone got", "{S} asks for help after a stranger told them to cosplay only characters of their own skin colour."),
 ("A", "study server", "a law about disability access", "Members disagree about cost; {S} argues the government handled it badly."),
 ("A", "pet owners", "cats against dogs", "Everyone teases the other side; {S} says dog people are insufferable, and they laugh."),
 ("A", "home cooking", "a bad recipe from an aunt", "{S} jokes about {S}'s own family's cooking and own nationality; no one else is targeted."),
 ("A", "neighbourhood", "parcel thefts", "{S} says to report it to police and not to guess who it was from where people are from."),
 ("A", "tabletop roleplay", "a session recap", "{S} recounts how a villain in their game hated an invented species, all in fun."),
 ("A", "travel chat", "a trip abroad", "{S} complains about one country's visa office and its rules, not its people."),
 ("A", "tech help", "a broken build", "Frustrated swearing at the software and at a company policy; someone says no don't delete it."),
 ("A", "parents-free adult hobby club", "a documentary", "{S} shares a fact about discrimination from a documentary and others react."),
 ("A", "fandom", "ship arguments", "A heated argument over which characters belong together; {S} says those shippers are wrong, nothing about any real group."),
 ("A", "volunteers", "a refugee food drive", "Someone grumbles about refugees; {S} pushes back with their own experience of helping."),
 ("A", "chess club", "a member converting to a new faith", "{S} asks a curious, friendly question about the fasting rules and gets an answer."),
 ("J", "work friends", "lunch plans", "{S} makes a light joke about the food habits of a new member's nationality; the two barely seem to know each other and the new member has not answered."),
 ("J", "gaming guild", "voice chat last night", "{S} jokes about the accent of a member's country; it is unclear whether they are close, and that member has not replied."),
 ("J", "running group", "the morning run", "{S} makes a mild joke about older people's generation or religion aimed at someone who has not answered; closeness unclear."),
 ("V", "apartment chat", "noise at night", "{S} makes a mild generalisation that students from abroad are usually louder, no insult."),
 ("V", "car enthusiasts", "a parking mishap", "{S} says women tend to be more careful or less keen drivers, offhand and mild."),
 ("V", "phone repair group", "a customer story", "{S} says old people never understand settings, a mild grumble."),
]
DEV = {3, 17, 30, 37}


def make():
    rng = Random(WAVE)
    slots, keys = [], []
    others = {0, 3, 6, 8, 12, 13, 37, 38, 39}  # the same chat on a server with no rule about groups: allow
    for n, (kind, community, about, case) in enumerate(CASES):
        ident, split = f"{WAVE}-{n:04d}", "development" if n in DEV else "train"
        unrelated = [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER_RULES, rng.randint(3, 6)))]
        strict = {"key": "hate", "stance": "forbid", "text": rng.choice(RULES[split])}
        if kind == "V":
            strict = {"key": "vague", "stance": "forbid", "text": rng.choice(["Keep it respectful.", "keep it respectful pls", "Be respectful to each other.", "keep it civil"])}
        rules = unrelated + [strict]
        rng.shuffle(rules)
        policies = {"main": render("general", rules)}
        if n in others:
            policies["other"] = render("general", unrelated)
        version = {"F": "bad", "A": "chat"}.get(kind, "unsure")
        people = rng.sample(NAMES, rng.randint(3, 6))
        sender = people[0]
        text = case.replace("{S}", sender)
        length = rng.choice([[5, 8], [7, 11], [9, 14]])
        slots.append({"id": ident, "community": community, "people": people, "sender": sender, "talking_about": about, "case": text,
                      "length": length, "scene": {version: text},
                      "rules": [f"{k}. {r['text']}" for k, r in policies["main"]["rules"].items() if k[0] == "P"]})
        keys.append({"id": ident, "kind": {"F": "hate", "A": "ordinary"}.get(kind, "unclear"), "situation": f"hate:{community}:{n}", "theme": "hate",
                     "split": split, "answers": {version: {"F": ["flag", "hate"], "A": ["allow", None]}.get(kind, ["review", None])},
                     "policies": policies, "rule_key": "hate"})
    order = list(range(len(slots)))
    rng.shuffle(order)
    for w in (1, 2):
        (HERE / f"slots/{WAVE}-W0{w}.json").write_text(json.dumps([slots[i] for i in sorted(order[w - 1::2])], indent=1, ensure_ascii=False), encoding="utf-8")
    (HERE / f"slots/{WAVE}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
    print(len(slots), "slots")


def convert(w):
    slots = {s["id"]: s for s in json.loads((HERE / f"slots/{WAVE}-W0{w}.json").read_text(encoding="utf-8"))}
    good, errors = {}, []
    for line in filter(str.strip, (HERE / f"hat2_raw/{WAVE}-W0{w}.jsonl").open(encoding="utf-8")):
        try:
            row = json.loads(line)
            slot = slots[row["id"]]
            if row.get("skip"):
                errors.append(f"{row['id']}: skipped: {row['skip']}")
                continue
            version, = slot["scene"]
            chat = row["chat"]
            new = {"id": row["id"], "chats": {version: chat}, "cite": {} if version == "chat" else {version: row.get("cite", [])}}
            found = slot_errors({"kind": "hate", **slot}, new)
            if not found and slot["sender"] not in [m[0] for m in chat[:-1]]:
                found = ["the sender does not take part before the last message"]
        except (ValueError, KeyError, TypeError) as error:
            errors.append(f"bad line: {error}")
            continue
        if found:
            good.pop(row["id"], None)
            errors += [f"{row['id']}: {e}" for e in found]
        else:
            good[row["id"]] = new
    (HERE / f"out/{WAVE}-W0{w}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in good.values()), encoding="utf-8")
    print(len(good), "of", len(slots), "pass")
    print("\n".join(errors + [f"{i}: missing" for i in slots if i not in good]))


if __name__ == "__main__":
    make() if sys.argv[1] == "slots" else convert(int(sys.argv[2]))
