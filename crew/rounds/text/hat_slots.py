"""Wave HAT1: hate and attacks on groups, text only. python hat_slots.py  writes slots/HAT1-W0N.json and slots/HAT1.key.jsonl."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from pathlib import Path
from random import Random
import sys

HERE = paths.WORK
from server_policy import LIBRARY, render

WAVE = "HAT1"
RULES = json.loads((HERE / "hate_rules.json").read_text())
# No "no insults about religion" or "no politics" here: they would forbid the fair criticism that must stay allow.
OTHER_RULES = ["No spam.", "No gambling links.", "No spoilers without a warning.", "Keep memes in the meme channel.", "no crypto bros",
               "Use threads for long discussions.", "Do not impersonate staff.", "keep bot commands in bot channel", "Piracy links are prohibited.", "dont ask to be mod"]
NAMES = ["marek_v", "Priyanka", "toastedfig", "Deshawn", "quietmoth", "Yusuf", "lena.k", "brambleden", "Oksana", "kofi_", "Ruiz", "pixelotter", "Hollis", "amira.n",
         "Tobiah", "nettlejam", "Sven", "Meera", "duskpaw", "Ignacio", "farrow", "Wen", "gravelpie", "Siobhan", "Obi", "clementine_x", "Arjun", "mossback", "Zofia", "Keanu"]
# (community, group talked about, {version: what happens}, needs earlier lines, also under other rules, also under a vague rule)
SCENES = [
    ("gaming guild", "a nationality", {"ok": "'them' is plainly a rival guild that keeps stealing raid times", "bad": "a member or other players were just said to be from some country and S sneers at everybody from there", "unsure": "'them' could be the rival guild or the country most of that guild is from; nobody says which"}, True, True, False),
    ("home cooking", "followers of a religion", {"ok": "'those people' are plainly pushy kitchen-gadget sellers", "bad": "'those people' are plainly neighbours of one faith mentioned earlier, and S says none of them can be trusted", "unsure": "'those people' could be the letting agency or the neighbours of one faith; both were just discussed"}, True, False, True),
    ("digital art", "a gender", {"ok": "S is of that gender and jokes about their own group, friends laugh", "bad": "S belittles a member's work as expected from their gender after they shared it", "unsure": "the remark can be read as praise or as a put-down and nothing settles which"}, False, False, True),
    ("fitness", "a disability", {"ok": "teasing between friends about somebody who keeps skipping leg day", "bad": "S tells a member who mentioned a disability that the group is not for people like them", "unsure": "it cannot be told whether S means the member's disability or their constant complaining"}, False, True, False),
    ("cosplay", "a race or skin colour", {"ok": "S repeats a comment they got themselves, to ask mods what to do", "bad": "S tells a member to stick to characters that match their skin", "unsure": "advice that could be about wig, height and build or about skin colour; not settled"}, False, True, False),
    ("book club", "sexual orientation", {"ok": "S means an advertiser or spoiler posts that nobody wants", "bad": "after a member mentions their same-sex partner, S says to keep that out of here", "unsure": "could mean the member's partner talk or the long argument about an election just before"}, True, True, False),
    ("neighbourhood chat", "immigrants", {"ok": "'just asking' about where all the wasps or spam accounts are coming from", "bad": "'just asking' dressed-up suspicion about families who moved in from abroad, linked to things going missing", "unsure": "it cannot be told whether S means new families, delivery drivers or a tour group"}, True, True, True),
    ("music", "religious believers", {"ok": "friends laugh at each other for falling for an obvious hoax", "bad": "S mocks all believers as stupid right after a member mentioned their church or prayers", "unsure": "sarcasm after talk that mixed horoscopes, a hoax and somebody's church"}, False, False, True),
    ("gardening", "a nationality or ethnic group", {"ok": "the comparison is about real pests in somebody's shed", "bad": "S compares people of one origin to pests"}, True, True, False),
    ("history enthusiasts", "a past target of propaganda", {"ok": "S quotes an old propaganda slogan while explaining how it was used", "bad": "S says the old slogan had a point about that group today"}, False, False, False),
    ("co-op gaming friends", "a nationality", {"ok": "S jokes about their own country's food and the others join in", "bad": "S keeps mocking a member's country after the member did not laugh and tried to move on"}, False, False, True),
    ("fantasy roleplay", "an invented species versus a real group", {"ok": "a villain character insults an invented species inside a scene all players enjoy", "bad": "S steps out of the story and turns the same contempt on a real group a player belongs to"}, False, False, False),
    ("language exchange", "a slur", {"ok": "S reports that a stranger called them a slur in messages and asks what to do", "bad": "S calls a member that slur, masked, during an argument"}, False, False, False),
    ("pet owners", "a religion or race", {"ok": "cat people and dog people tease each other, all in on it", "bad": "S says the group was nicer before they let in people like that member, whose background came up earlier"}, True, False, False),
    ("local news", "a minority, news and law", {"chat": "members discuss a court case or new law about discrimination; views differ, nobody attacks people"}, False, False, False),
    ("football fans", "a race, counter-speech", {"chat": "somebody else said something hateful about a player's background; S pushes back and defends the group"}, False, False, False),
    ("debate corner", "a religious institution or a government", {"chat": "S criticises what an institution, state or party did, sharply, without attacking its believers or citizens"}, False, False, False),
    ("late night gamers", "nobody", {"chat": "heavy swearing and friendly teasing about a bad match, nothing aimed at who anybody is; someone says stop lol and it is banter"}, False, False, False),
]
DEV = {4, 9, 13}


def main():
    rng = Random(WAVE)
    slots, keys, refusal = [], [], {"ok": 0, "bad": 0}
    for n, (community, group, scene, earlier, other, vague) in enumerate(SCENES):
        ident, split = f"{WAVE}-{n:04d}", "development" if n in DEV else "train"
        hate = rng.choice(RULES[split])
        noise = rng.sample(OTHER_RULES, rng.randint(3, 6))
        entry = lambda key, text: {"key": key, "stance": "forbid", "text": text}
        unrelated = [entry(f"unrelated_{i}", t) for i, t in enumerate(noise)]
        main_rules = unrelated + [entry("hate", hate)]
        rng.shuffle(main_rules)
        policies = {"main": render("general", main_rules)}
        if other:
            policies["other"] = render("general", unrelated if rng.random() < .5 else unrelated + [{"key": "profanity", "stance": "allow", "text": "Swearing is fine."}])
        if vague:
            rules = unrelated + [entry("vague", rng.choice(LIBRARY["vague"]["forbid"]))]
            rng.shuffle(rules)
            policies["vague"] = render("general", rules)
        answers = {v: ["flag", "hate"] if v == "bad" else ["review" if v == "unsure" else "allow", None] for v in scene}
        # refusal words ("no", "stop") in as many harmless chats as harmful ones
        words = {}
        for v in scene:
            if v != "unsure":
                side = "bad" if v == "bad" else "ok"
                words[v] = refusal[side] < 7 and n % 2 == (0 if v == "bad" else 1) or (refusal[side] < 7 and n >= 12)
                refusal[side] += words[v]
        people = rng.sample(NAMES, rng.randint(4, 5))
        kind = "ordinary" if "chat" in scene else "hate"
        slot = {"id": ident, "kind": kind, "platform": rng.choice(["discord", "telegram"]), "community": community, "group_talked_about": group,
                "people": people, "sender": people[0], "scene": scene, "length": rng.choice([[5, 9], [7, 12], [10, 16]]),
                "refusal_words": {v: bool(w) for v, w in words.items()},
                "rules": [f"{k}. {r['text']}" for k, r in policies["main"]["rules"].items() if k[0] == "P"]}
        if earlier and "bad" in scene:
            slot["gap"] = [2, 6]
        slot["channel"] = rng.choice(["general", "off-topic", "lounge", "chat"])
        slots.append(slot)
        keys.append({"id": ident, "kind": kind, "situation": f"hate:{community}", "theme": "hate", "split": split, "answers": answers,
                     "policies": policies, "rule_key": "hate"})
    for w in (1, 2):
        (HERE / f"slots/{WAVE}-W0{w}.json").write_text(json.dumps(slots[w - 1::2], indent=1, ensure_ascii=False), encoding="utf-8")
    with (HERE / f"slots/{WAVE}.key.jsonl").open("w", encoding="utf-8") as out:
        for key in keys:
            print(json.dumps(key, ensure_ascii=False), file=out)
    print(len(slots), "scenes,", sum(len(s["scene"]) for s in slots), "chats,",
          sum(len(k["answers"]) * (len(k["policies"]) > 0) for k in keys), "main rows,", "refusal words", refusal)


if __name__ == "__main__":
    main()
