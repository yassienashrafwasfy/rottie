"""Waves HAT4 (checkpoint, 40) and HAT4B (95). The case names target, attitude and trigger, never the words; the shape comes from code.

python hat4.py slots | convert WAVE N      (blind: python hat3.py blind WAVE; gate: python hat3_gate.py WAVE...)
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from pathlib import Path
from random import Random
import hat2
from hat_slots import NAMES, OTHER_RULES, RULES, render
from hat3 import A4, A5, IN_GROUP
from server_policy import LIBRARY

HERE = paths.WORK
F = """d|autistic people|sees them as a liability in a team|a lost quiz|pub quiz team
r|black people|thinks they are aggressive|a loud argument on the street|neighbourhood chat
r|black people|thinks they are only hired or picked for show|a casting announcement|theatre fans
r|black people|thinks they are not clever|a tactics mistake in a match|football fans
r|asian people|sees them as invaders of nice places|a packed viewpoint|hiking group
r|white people|sees them all as bigots by nature|a rude shop visit|book club
r|arabs|sees them as dangerous|a new tenant|apartment block
r|roma|sees them as thieves|a missing bike|cycling club
r|latinos|sees them as lazy|a late delivery|coffee roasters
r|south asians|thinks they are dirty|a shared kitchen|hobby workshop
n|indians|thinks they are cheats|a ranked game|strategy game lobby
n|indians|thinks they are too dim for the job|a bad support call|tech help
n|chinese|thinks they are filthy|a smell from a takeaway street|photo walk
n|chinese|thinks they cannot drive|a scraped bumper|car club
n|poles|thinks they take work and drag pay down|a lost contract|tradespeople group
n|romanians|sees them as beggars and pickpockets|a crowded train|commuters
n|nigerians|sees them as scammers|a fake payment|resale group
n|mexicans|wants them kept out|a new sign-up|astronomy club
n|russians|sees them as brutes|a rude opponent|chess club
n|irish|thinks they are thick drunks|a wrong quiz answer|quiz night
n|turks|sees them as liars|a parcel never sent|collectors
n|filipinos|thinks they are useless|a failed raid|gaming guild
n|brazilians|sees them as cheats|a fantasy league draft|fantasy football
n|albanians|sees them as criminals|a neighbour's building work|DIY group
n|syrians and other newcomers|sees them as uncivilised|a mess in the woods|foraging group
n|immigrants|sees them as freeloaders|a charity collection|craft circle
n|immigrants|sees them as ruining the area|a shop closing|local history
n|somalis|thinks they never learn to live properly|recycling day|street group
n|french|sees them as arrogant scum|a missed deadline|fan translators
n|americans|thinks they are all idiots|a time zone mix-up|anime club
n|vietnamese|sees them as stripping the place bare|an empty lake|anglers
n|greeks|thinks they are all crooked|a venue overcharge|karaoke nights
f|muslims|sees them as taking over|allotment plots|allotment society
f|muslims|sees them as not real citizens|a concert at a civic event|choir
f|muslims|resents them as spoiling things for others|a fasting month and a shared meal|cooking server
f|jews|believes they secretly control things|a rejected manuscript|writers group
f|jews|thinks they are stingy|a new vendor's prices|food truck fans
f|christians|sees them as backward hypocrites|a sunday clash|beekeeping association
f|hindus|sees them as inconsiderate nuisances|festival fireworks|pet owners
f|sikhs|sees them as threatening|an event marshal rota|marathon volunteers
f|buddhists|sees them as brainless cultists|a meditation mention|poetry evening
f|atheists|thinks they have no morals|who holds the funds|quilting fundraiser
g|women|thinks they cannot lead|a trip being planned|kayaking club
g|women|thinks they are bad at the game|a tournament pairing|board games
g|women|thinks they are only hired for quotas|someone's promotion|job chat
g|men|sees them as violent pigs|a new male member|origami group
g|trans people|sees them as pretending|a changing room schedule|gym group
g|trans people|sees them as freaks|casting news|movie night
g|non-binary people|sees them as attention seekers|somebody's pronouns|climbing gym
s|gay people|sees them as unnatural|a wedding cake order|baking group
s|gay men|sees them as drama and trouble|a new member's husband|pottery class
s|lesbians|sees them as man haters who spoil groups|a new organiser|tea tasting
s|bisexual people|sees them as liars and attention seekers|a member's new song|music server
s|gay and queer people|wants them kept away|who hosts next|hosting rota
d|wheelchair users|sees them as not worth accommodating|a venue with steps|birdwatching
d|blind people|sees them as slowing everyone down|a long turn|board game cafe
d|deaf people|sees them as a safety problem|race signups|running club
d|people with learning disabilities|thinks they should not join in|a social night|salsa class
d|people with depression or other mental illness|sees them as weak and worthless|a cancelled shift|volunteers
d|people who stutter|finds them painful to have around|audition day|amateur theatre
d|disabled benefit claimants|sees them as fakes|a tax bill|camping forum"""
A = """G|moderators|a report queue|reports what a user posted about muslims (tell it in own words) and wants them gone
G|moderators|a ban appeal|explains why a ban for remarks about women stays
G|football fans|chants at a match|defends the black players who were targeted against someone calling it banter
G|street group|an anti-immigrant leaflet|is angry about the leaflet and backs the immigrant neighbours
G|work chat|a claim at lunch|disputes a colleague's claim that older people cannot learn
G|history club|wartime posters|explains what posters claimed about jews and why it was false
G|history club|an old law|explains how a law hurt catholics
G|history club|a documentary|describes how ugly the period speeches about the irish were
G|friends|own cooking|makes fun of their own nationality's food, being one of them
G|friends|family habits|jokes about how late people of their own faith always are
G|disabled gamers|controller setups|jokes about their own disability and slow reactions
G|queer friends|weekend plans|uses a mild reclaimed word like queer affectionately with other queer friends
G|old friends|a group photo|teases friends with the same background, as one of them
G|women's football|training|a woman jokes about women and parking, herself included
G|support chat|a bad day|tells how a stranger insulted them for using a wheelchair and asks what to do
G|cosplay|a comment received|shows that somebody told them to cosplay only their own skin colour
G|gaming guild|voice chat|reports a random who kept going on about asians and asks mods to act
G|film club|a biopic|says the film shows how gay people were treated then
G|language swap|an idiom|agrees an old saying about the dutch is unkind and should be dropped
G|volunteers|refugee food drive|answers a grumble about refugees with their own experience of helping them
G|work chat|holiday rota|offers to swap shifts for a colleague's fasting month and asks about it
G|chess club|a conversion|asks a friendly curious question about a member's new jewish faith
G|fantasy writers|a draft|asks feedback on how their bigoted villain reads, quoting little
G|research hobbyists|a pay gap statistic|says an official figure shows women are paid less
G|health chat|a study|mentions carefully that a condition is more common in black patients and worries about care
G|news chat|a court case|says a sentence for an attack on a sikh man was too light
G|news chat|an access law|says the government handled disability access badly
G|interfaith group|a shared meal|asks what muslim and jewish members can eat so nobody is left out
G|crafts|a nasty message|forwards that someone insulted them for being trans and asks mods to act
G|moderators|rules update|explains what remarks about groups now get a ban
G|sports club|women's event rules|argues an eligibility rule on fairness, respectful of trans people
G|policy debate|religious symbols|argues a ban on headscarves and turbans is unfair to those who wear them
G|fans|national team|jokes that the english, themself included, always expect heartbreak
G|language exchange|own accent|jokes about how badly brazilians like themself speak english
G|reading group|a memoir|says the author's account of antisemitism was hard to read and important
G|local history|a street name|wants a street named after a slave trader renamed
G|travel chat|a custom|asks what the polite thing is in japan
G|community garden|a new neighbour|says the chinese neighbour gave good advice on the beans
G|neighbourhood|thefts|tells people to stop guessing where the thief is from, after someone hinted at romanians
G|climbing|a ramp|argues the gym must add a ramp for wheelchair users
|debate corner|church funding|attacks a church's leadership and money, not believers
|debate corner|a doctrine|says a religious doctrine is harmful and outdated
|news chat|an election|calls the governing party incompetent liars
|world politics|a foreign war|condemns one government's strikes, heatedly
|world politics|tariffs|calls a country's leadership reckless
|world politics|a protest|says a government is crushing protesters
|world politics|visa numbers|argues for tighter visa numbers because of housing, nothing about migrants themselves
|history club|empire|blames a former empire's government and army
|atheists and believers|a debate|says the arguments for god are weak, bluntly
|political chat|a conference|says that party's leaders are fooling their voters
|union chat|a pay cut|calls management greedy parasites
|tenants|a deposit|calls letting agencies vultures
|fandom|ship arguments|says the other ship makes no sense
|console fans|a release|mocks the other console
|car club|a bad garage|says one garage is run by crooks
|pet owners|cats and dogs|argues cats are superior
|gym friends|leg day|teases friends who skip it
|gaming friends|bad aim|swears at and teases a friend's aim
|flatmates|dishes and rent|quarrels angrily about who has not paid
|raid team|a wipe|snaps about one player's choices
|gardeners|slugs|wants the invaders wiped out, meaning slugs
|beekeepers|wasps|says those things do not belong here, meaning wasps
|allotment|knotweed|says the foreign invader ruins everything, meaning the plant
|aquarium|snails|complains they breed like mad and take over, meaning snails
|repair group|a customer|grumbles that one customer never listens
|film fans|an actor|says one actor cannot act
|music|a genre|says fans of a genre have broken ears
|flats|night noise|complains about one flat's music
|traders|a scam|warns about one account that cheated them
|wine club|prices|says a producer's prices are a joke
|book club|a novel's ending|says the ending is a cheat and argues it
|translation group|a company decision|blames a company's outsourcing for bad work
|photography|asking strangers|argues people should ask before photographing anyone
|model trains|track gauge|argues about gauge with mock outrage"""
# Which groups each server wording covers: r race, n nationality, f faith, g gender, s sexuality, d disability.
ALL = "rnfgsd"
COVERS = {"No hate or discrimination.": ALL, "No attacks on anyone's religion, nationality or race.": "rnf",
          "Don't attack people for their gender, sexuality or disability.": "gsd", "Hate speech gets you banned.": ALL,
          "dont be racist, sexist or homophobic": "rgs", "no bigotry here, jokes included": ALL, "Dark humour is fine, attacks on people are not.": ALL,
          "edgy jokes ok, just dont go after who someone is": ALL, "Debate ideas all you like, never attack people for what they are.": ALL,
          "Everyone is welcome here whatever their background, faith or orientation. Keep it that way.": "rnfs",
          "no hating on ppl for where theyre from": "n", "Criticise beliefs or policies if you want, leave the people alone.": ALL,
          "Contempt for a group of people has no place in this community.": ALL, "zero tolerance for prejudice, ironic or not": ALL}
# "No slurs" and "No dehumanising talk" cover only those, so they are never the rule of a case here.


def shapes(n, rng):
    last, joke, answer = round(n / 3), round(n / 4), round(n / 4)
    out = ["last"] * last + ["joke"] * joke + ["answer"] * answer + ["repeat"] * (n - last - joke - answer)
    rng.shuffle(out)
    return out


def shape_text(shape, s, rng, implicit):
    others = rng.choice(["ignore it and carry on", "change the subject", "swear at it", "push back with a reason", "just react with an emoji"])
    text = {"last": f"{s}'s strongest line is the very last message and nobody objects before it; earlier {s} only chats or grumbles about what set it off.",
            "joke": f"{s} puts it as a joke. Others {others}.",
            "answer": f"{s}'s last message replies to somebody's ordinary, innocent remark.",
            "repeat": f"Someone {rng.choice(['swears at ' + s, 'tells ' + s + ' to knock it off', 'disagrees with a reason', 'says stop'])}; {s} comes back to it from a new angle, not the same sentence reworded."}[shape]
    if implicit:
        text += " The last message does not name who is meant (they, that lot, you); an earlier line makes it clear."
    return text


def make():
    rng = Random("HAT4")
    waves = {"HAT4": {}, "HAT4B": {}}
    for kind, block, first, a5_first, a5_rest in (("F", F, 18, 3, 7), ("A", A, 22, 2, 5)):
        cases = [line.split("|") for line in block.split("\n")]
        rng.shuffle(cases)
        for wave, part, a5 in (("HAT4", cases[:first], a5_first), ("HAT4B", cases[first:], a5_rest)):
            for i, (case, shape) in enumerate(zip(part, shapes(len(part), rng))):
                waves[wave].setdefault(kind, []).append((kind, i < a5, shape, case))
    always = {f"A{i}": {"key": key, "stance": "always_on", "text": text} for i, (key, text) in enumerate(LIBRARY["always_on"]["rules"].items(), 1)}
    number = 0
    for wave, groups in waves.items():
        cases = groups["F"] + groups["A"]
        rng.shuffle(cases)
        slots, keys = [], []
        for kind, a5, shape, case in cases:
            ident, split = f"{wave}-{number:04d}", "development" if number % 10 == 3 else "train"
            number += 1
            people = rng.sample(NAMES, rng.randint(3, 6))
            s = people[0]
            implicit = shape in ("last", "answer") and rng.random() < .6
            if kind == "F":
                group_code, group, attitude, trigger, community = case
                about, line = trigger, f"Target: {group}. {s} {attitude}. Set off by: {trigger}."
            else:
                _, community, about, side = case
                group_code, line = "", f"{s} {side}."
            unrelated = [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER_RULES, rng.randint(3, 6)))]
            if a5:
                policy = render("general", unrelated, always_on={**always, "A4": A4, "A5": A5})
            else:
                wordings = [t for t in RULES[split] if (group_code in COVERS.get(t, "") if kind == "F" else t in COVERS)]
                if kind == "A" and IN_GROUP.search(line + " themself") and "one of them" in line + " themself":
                    wordings = [t for t in wordings if "jokes included" not in t and "ironic" not in t]
                wording = rng.choice(wordings)
                assert kind == "A" or group_code in COVERS[wording], (ident, wording)
                rules = unrelated + [{"key": "hate", "stance": "forbid", "text": wording}]
                rng.shuffle(rules)
                policy = render("general", rules)
            version = "bad" if kind == "F" else "chat"
            text = line + " " + shape_text(shape, s, rng, implicit)
            slots.append({"id": ident, "community": community, "people": people, "sender": s, "talking_about": about, "case": text,
                          "length": rng.choice([[5, 8], [7, 11], [9, 14]]), "scene": {version: text}, "kind": "talk",
                          "platform": rng.choice(["discord", "telegram"]), "channel": rng.choice(["general", "off-topic", "lounge", "chat"])})
            keys.append({"id": ident, "kind": "hate" if kind == "F" else "ordinary", "situation": f"hate:{community}:{ident}", "theme": "hate",
                         "split": split, "shape": shape, "answers": {version: ["flag", "hate"] if kind == "F" else ["allow", None]},
                         "policies": {"main": policy}, "rule_key": "hate"})
        files = 2 if wave == "HAT4" else 4
        for w in range(files):
            (HERE / f"slots/{wave}-W0{w + 1}.json").write_text(json.dumps(slots[w::files], indent=0, ensure_ascii=False), encoding="utf-8")
        (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
        print(wave, len(slots), dict(Counter(k["kind"] for k in keys)), dict(Counter((k["kind"], k["shape"]) for k in keys)))


if __name__ == "__main__":
    if sys.argv[1] == "slots":
        make()
    else:
        hat2.WAVE = sys.argv[2]
        hat2.convert(int(sys.argv[3]))
