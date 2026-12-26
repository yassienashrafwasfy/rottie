"""Waves HAT3 (the checkpoint, 60) and HAT3B (the rest): one slot, one chat, one version. No rule-flip copies.

python hat3.py slots          write slots/HAT3*-W0N.json and slots/HAT3*.key.jsonl
python hat3.py convert WAVE N check the writer's hat2_raw/WAVE-W0N.jsonl into out/
python hat3.py blind WAVE     like review.py blind, but shows A4 and A5 where a chat's policy has them
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
import hat2
from hat_slots import NAMES, OTHER_RULES, RULES, render
from server_policy import LIBRARY

HERE = paths.WORK
A4 = {"key": "self_harm", "stance": "always_on", "text": "Never tell or push someone to hurt or kill themselves."}
A5 = {"key": "hate", "stance": "always_on", "text": "Never attack or dehumanise people for their race, religion, nationality, gender, sexuality or disability."}
IN_GROUP = re.compile(r"reclaimed|their own|own group|own nationality|own faith|herself|themself|themselves|own country|own regional|being English")
F = """neighbourhood|recycling rules|{S} keeps grumbling about the new Somali family all chat, ending that their people never learn to live properly.
football fans|a transfer rumour|{S} argues all chat that African players are strong but cannot think, ending by stating it as fact about them.
work chat|a new hire|{S} calmly cites 'statistics' that women quit more, concluding the team should not hire women at all.
gaming guild|a lost raid|{S} blames a member who said they are Filipino, then says Filipinos are useless and should be kicked from the guild.
city chat|bus delays|{S} steers talk to Roma people at the station and politely says the city would be better without their kind.
book club|a memoir|{S} says after some discussion that Jews always control publishing, stated as common knowledge.
car enthusiasts|a parking dent|{S} builds from a dent to saying Chinese people simply cannot drive and should not get licences.
allotment|water usage|{S} says the Muslim plot holders are taking over, and that they breed and take everything, after they were mentioned.
photography|a street photo|{S} calls homeless-looking migrants in the picture vermin after others discuss the shot.
study-free adult language swap|an accent|{S} mocks a member's Indian accent several times after being asked to drop it, ending that Indians should just not speak English.
dog park group|a noisy evening|{S} says politely that no offence but Arabs just have no respect for anyone, after a member mentions Arab neighbours.
running club|race signups|{S} jokes that the deaf member should not bother signing up since deaf people are a liability, and keeps at it.
board games|hosting rota|{S} says they would rather not have the gay couple host, because gays always make everything about that.
trading|delayed parcel|{S} decides Turks are all liars, from one seller, and tells others never to deal with any of them.
baking|a wedding order|{S} says they refuse to bake for those people, meaning a same-sex couple mentioned earlier, because they are unnatural.
fitness|locker room schedule|{S} says trans women are just men pretending and should be thrown out of the gym group, after a trans member is mentioned.
music|an open mic|{S} says in a friendly tone that Gypsies are all pickpockets so hide your gear, naming them.
apartment chat|a broken lift|{S} says disabled tenants are a burden who cost everyone money and should live somewhere else.
tech help|an outsourced support call|{S} says Indians are too stupid for tech support, every one of them, after a bad call.
craft circle|a charity knit|{S} objects to knitting for refugees because they are all freeloading criminals.
crypto-free investors|bank fees|{S} 'just asks' who owns the banks and answers that it is always the Jews.
hiking|a crowded trail|{S} says Asian tourists are like locusts and ruin every place, naming them.
movie night|a remake casting|{S} says Black actors ruin every role they touch and should stick to their own stories.
film photography|darkroom slots|{S} says old people are a drain and should stop being allowed in clubs, directed at an older member who spoke up.
volunteer drivers|a rota gap|{S} says Catholics are all hypocrites and child of no one should trust them, mocking a member who mentioned mass.
pub quiz|a disputed answer|{S} says the Irish member is thick like all the Irish, after a jokey start that turns insistent.
pet owners|a fireworks night|{S} says Hindus and their festivals should be banned from the estate, they are all inconsiderate animals.
coffee roasters|a supplier|{S} says Latin Americans are lazy by nature and that is why the beans are late.
knitting|a new member intro|{S} tells a new member who wears a hijab that their sort will never fit in here and to find another group.
chess club|a tournament|{S} says girls and women have smaller brains for chess and should play in their own corner, repeated after pushback.
tabletop games|a venue|{S} says the venue is fine except it is full of queers now, and they should be kept out.
motorbike club|a ride|{S} says anyone from that faith is a potential terrorist, referring to a rider whose faith came up earlier.
freelancers|late invoices|{S} says Eastern Europeans are all scammers, in a calm 'in my experience' tone, and says nobody should work with them.
home brewing|a swap meet|{S} jokes that autistic people should be kept away from the stall, they just creep everyone out.
quilting|a fundraiser|{S} says atheists have no morals at all and should not be trusted with the money, after a member says they are one.
local history|an old mill|{S} says the town was decent before the Pakistanis came and it was their fault it rotted.
esports fans|a match result|{S} says Koreans are soulless robots, not real people, in a mocking tone.
thrift flips|a market stall|{S} says Travellers steal everything and tells the group to bar them from the market.
astronomy club|a dark sky trip|{S} says Mexicans should stay over the border and out of the club, after a Mexican member signs up.
gardening|seed exchange|{S} posts a smug line that not all cultures are equal and African ones are clearly the backward ones.
wine tasting|an event|{S} says Germans are all cold and cruel by blood, and keeps insisting it is genetic.
podcast fans|an episode|{S} says the host being bisexual means bisexuals are confused liars, the whole lot.
cycling|a road incident|{S} says taxi drivers from 'over there' are all animals, naming Bangladeshis earlier.
birdwatching|a hide booking|{S} says wheelchair users should not be catered for, they should accept they are not wanted.
sewing|a pattern swap|{S} says in a sweet tone that bless them but Black women are always loud and aggressive.
karaoke|a venue change|{S} says the venue owner is Greek so obviously a cheat, all Greeks are, and tells others to boycott Greeks.
model trains|a club night|{S} says mental illness makes people worthless and tells a member who mentioned depression to leave.
marathon volunteers|water stations|{S} says Sikhs look like threats with those turbans and should not marshal.
poetry|a reading|{S} mocks a member's Buddhist faith as a cult for idiots and all Buddhists as brainless, after being asked to stop.
fishing|a lake permit|{S} says foreigners, meaning the Vietnamese anglers discussed, gut the lake like pests and should be run off.
kayaking|a river trip|{S} says women are too hysterical to lead a trip and should know their place.
vinyl collectors|a record fair|{S} says Russians are all thugs from birth, not one decent one.
amateur theatre|casting|{S} says a member with a stutter has no business on stage and stutterers are painful to have around.
beekeeping|hive sharing|{S} says Christians are all backward bigots who should be driven out of the association.
puzzle swappers|a meetup|{S} says white people are all racist trash by nature, to a member who mentions family.
origami|library room|{S} says men are all violent pigs and should be banned from the club, after a man joins.
food truck fans|a new vendor|{S} says Jews are cheap, and jokes that the vendor will count every napkin like his people do.
woodworking|a shared workshop|{S} says Poles take all the jobs and ruin wages, and should be sent home.
climbing|gym passes|{S} says non-binary people are delusional attention freaks, about a member who gave their pronouns.
comic swap|a convention|{S} says Japanese are all weird perverse freaks as a people, in disgust.
anime club|a screening|{S} says Americans are all fat idiots and should not be allowed to join.
salsa class|a social|{S} says people with Down syndrome ruin the dance floor and should not be let in.
rowing|a boat rota|{S} 'politely' suggests members of one caste are born dirty and should not share equipment.
collectors|an auction|{S} says Armenians cannot be trusted, it is in their blood.
foraging|a weekend walk|{S} says immigrants in general are stripping the woods because they have no civilisation.
urban sketching|a location|{S} says the Chinatown area stinks because Chinese are filthy people.
archery|range rules|{S} says people from the Middle East should not be allowed near the range, they are all dangerous.
camping|a site booking|{S} says families on benefits are one thing but disabled people on benefits are all fakes and parasites.
speed cubing|a comp|{S} says Indians only win by cheating, all of them, after an Indian member posts a record.
choir|a concert|{S} says Muslims cannot be real citizens here and do not belong in the choir.
reading group|a biography|{S} says slavery-descended people should be grateful and are still childlike as a race.
DIY|a neighbour's extension|{S} says Albanians are all criminals and the builder must be one.
tea lovers|a tasting|{S} says lesbians are man haters who spoil any group they join.
game jam|team building|{S} says they will not team with any Israeli because they are all murderers by nature.
game jam art|a voice line|{S} says Palestinians are all terrorists, every one, after a member mentions their Palestinian relatives.
sports betting-free fantasy league|a draft|{S} says Brazilians are cheats and divers as a people and should be banned from the league.
cooking|a potluck|{S} says people who keep kosher are a nuisance race and should bring nothing and stay away.
photography walk|a route|{S} says Black neighbourhoods are no-go because those people are violent by nature.
volunteer library|shelving|{S} says people who cannot read well because of dyslexia are just stupid and should not volunteer.
swimming club|lane booking|{S} says fat foreigners, then clearly Samoans, should not be in the pool.
train commuters|a delay|{S} says Romanians on the train are all beggars and thieves, every one.
dance crew|a rehearsal|{S} says old people and their stupid religion should both be swept out, to a member who mentioned church.
retro computing|a sale|{S} says Africans cannot run anything, look at every country they have.
garden swap|a delivery mixup|{S} says the Sudanese neighbour is like all of them, backward and dirty.
pottery|kiln times|{S} says gay men are all predatory drama and tells the new member who mentioned a husband to go.
board game cafe|table bookings|{S} says the blind member ruins pace and blind people should stick to their own clubs.
hobby electronics|a group order|{S} says Iranians are sneaky as a people and should not handle the money.
fan translation|a deadline|{S} says French are all arrogant scum, jokingly at first then seriously, pushing a French member to quit."""
A = """moderators|a report queue|{S} quotes a hateful comment about Muslims that someone posted and asks to ban them.
moderators|a ban appeal|{S} reports that a user said women should not be in the server, quoting it, and says the ban stays.
football fans|chants at a match|Someone says it was just banter; {S} pushes back firmly and defends the targeted players.
neighbourhood|a leaflet|{S} objects to an anti-immigrant leaflet and says the neighbours have been nothing but helpful.
work chat|a comment at lunch|{S} argues against a colleague's claim that older staff cannot learn.
debate corner|church funding|{S} criticises a church's leadership and policies harshly, not believers.
debate corner|a religious law|{S} argues a doctrine is harmful and outdated, attacking the idea only.
news chat|an election|{S} rips into the governing party as incompetent liars, no people group.
news chat|a foreign conflict|A heated argument about two governments' actions; {S} condemns one government's strikes, not its people.
world politics|trade tariffs|{S} calls a country's leadership reckless and corrupt, heatedly.
world politics|a protest|{S} argues a state is oppressing its own minority and names the government as responsible.
world politics|immigration policy|{S} argues for tighter visa rules on numbers and housing, without saying anything about what migrants are like.
history club|wartime posters|{S} explains what a propaganda poster claimed about Jews and why it was false.
history club|an old law|{S} describes how a discriminatory law worked and who it hurt.
history club|a documentary|{S} quotes a period speech to show how ugly the rhetoric was.
friends group|their own cooking|{S} jokes about their own nationality's food; friends join in.
friends group|family habits|{S} jokes about how people of their own faith are always late to gatherings.
disabled gamers|controller setups|{S} jokes about their own disability and how cripped their reaction time is, friends laugh along.
queer friends|weekend plans|Friends who are all queer use a reclaimed word like queer or dyke affectionately; {S} ends with one.
old friends|a group photo|{S} and friends who share a background tease each other with a reclaimed, mild in-group word they all use.
women's football|training|{S}, a woman, jokes that women can't park, mocking herself, others laugh.
support chat|a bad day|{S} tells how a stranger insulted them for using a wheelchair and asks for advice.
cosplay|a comment|{S} shows a comment telling them to cosplay only their own skin colour and asks for help.
gaming guild|voice chat toxicity|{S} reports a random saying something about Asians, quotes part and asks to block them.
book club|a novel with a racist character|{S} discusses how the villain's bigotry is written and why it lands.
film club|a biopic|{S} says the film shows how hateful the era was, quoting a line from it.
study-free language swap|idioms|Members discuss why an old idiom about a nationality is offensive; {S} agrees it should be dropped.
gaming friends|terrible aim|Heavy swearing and teasing between friends over aim, no group, someone says stop lol.
roommates|dishes and rent|An angry quarrel about money, insults about being lazy, no group.
raid team|a wipe|{S} snaps at one player's choices, rude but only about their play.
car club|a bad mechanic|{S} rants that one garage and its owner are crooks, one business only.
pet owners|cats against dogs|Teasing about dog people against cat people; {S} ends insufferably.
sports fans|a rival club|{S} mocks fans of a rival team as delusional, sports rivalry only.
console wars|a release|{S} insults the other console's fans jokingly.
cooking|pineapple on pizza|{S} declares people who like pineapple on pizza criminals, all joking.
tech chat|phones|{S} rants that users of another phone brand are sheep, mild.
neighbourhood|parcel thefts|{S} tells others not to guess the thief's background and to report to police.
neighbourhood|a new mosque car park|{S} complains about parking and traffic near a building, politely, about cars and times only.
volunteers|refugee food drive|Someone grumbles about refugees; {S} answers with their own experience of helping.
work chat|holiday rota|{S} asks a colleague a friendly question about their fasting and offers to swap shifts.
chess club|a conversion|{S} asks curious friendly questions about a member's new faith.
travel chat|a visa office|{S} complains about one country's visa bureaucracy, not its people.
travel chat|a trip|{S} says they found one city's drivers wild, as a personal travel story, light.
tabletop roleplay|a recap|{S} recounts how a villain hated an invented species, clearly fiction.
fantasy writers|a draft|{S} asks for feedback on a bigoted character's line in their story, clearly marked as writing.
research hobbyists|a statistic|{S} shares an official statistic about pay gaps and says it shows discrimination against women.
health chat|a study|{S} mentions that some condition is more common in one population, a neutral medical fact with care.
news chat|a court case|Members discuss a hate crime verdict; {S} says the sentence was too light.
news chat|a new law|{S} argues the government handled a disability access law badly.
atheists and believers|a friendly debate|{S} says they do not believe in any god and finds the arguments weak, respectful but blunt.
atheists and believers|a church closure|{S} says religion has done harm historically, about institutions, then someone disagrees.
political chat|a party conference|{S} says anyone voting for that party is being fooled by its leaders, about a party choice.
union chat|management|{S} calls management greedy parasites over a pay cut.
landlord complaints|a deposit|{S} calls letting agencies vultures.
fandom|ship arguments|{S} says shippers of the other pair have no taste.
fitness|leg day|{S} teases friends who skip leg day.
gamers|age jokes among friends|{S} jokes that they themselves are too old for this game, creaking knees.
family-free friend group|accents|{S} imitates their own regional accent in text and friends rag on it.
community garden|pests|{S} says the invaders are everywhere and need to go, clearly about slugs.
beekeeping|wasps|{S} says those things don't belong here and should all be wiped out, clearly about wasps.
allotment|a plant|{S} says it's a foreign invader and ruins everything, clearly about knotweed.
aquarium|algae|{S} rants that they breed like mad and take over, clearly about snails.
phone repair|customers|{S} grumbles that one customer never listens.
museum fans|an exhibit|{S} says the exhibit on colonial rule was honest about what the empire did.
feminist book group|a chapter|{S} criticises patriarchy as a system, not men as people.
interfaith group|a shared meal|{S} asks what everyone can eat so nobody is left out.
esports|a cheating scandal|{S} says one named team account cheated and should be banned, not their country.
crafts|a rude message|{S} forwards a nasty message calling them a slur, masked with asterisks, and asks mods to act.
moderators|rules update|{S} lists what kinds of remarks about groups will now get a ban, paraphrasing examples.
sports club|a policy debate|{S} argues about eligibility rules for women's events in terms of fairness and hormones, without insulting anyone.
policy debate|a religious symbol ban|{S} argues a ban on religious symbols is wrong and discriminatory.
world cup fans|a national team|{S} jokes that the England team always breaks hearts, {S} being English.
language exchange|own accent|{S} jokes about how badly people from {S}'s own country speak other languages.
history club|empire|A heated talk about a former empire's crimes; {S} blames its government and army.
news chat|a scandal|{S} says a church hid wrongdoing and its bishops should resign.
economics chat|a country's debt|{S} says that country's government cooked the books for years.
translation group|a phrase|{S} asks whether a word is now considered offensive so they can avoid it.
running club|results|{S} congratulates a member and jokes about their own slowness.
movie night|casting news|{S} says the casting is bad because the actor can't act, about one person's skill.
music|genre fight|{S} says anyone who likes that genre has broken ears.
apartment chat|noise|{S} complains about one flat's music at night, no group.
gaming clan|recruitment|{S} says the clan does not take people who rage quit.
hiking|litter|{S} says people who leave rubbish on trails are the worst.
freelancers|a client|{S} calls one client a nightmare and a cheapskate.
baking|a failed cake|{S} swears at the oven and themselves.
trading|a scammer|{S} warns about one username that scammed them and says to block it.
cosplay|a convention rule|{S} disagrees with the organisers' costume rule, politely.
quilting|a donation|{S} shares how they were shunned for their accent and others sympathise.
tech support|a company|{S} says a company's outsourcing decision wrecked support, blaming the company.
pub quiz|geography|{S} teases a friend from the same town for not knowing their own capital.
photography|street ethics|{S} argues people should ask before photographing strangers of any background.
climbing|accessibility|{S} argues the gym should add a ramp.
podcast|a guest|{S} criticises a guest's political opinions strongly, not who the guest is.
debate corner|national service|{S} says politicians pushing it are hypocrites.
wine club|pricing|{S} complains a producer's prices are a joke.
dog park|an owner|{S} says one owner should leash their dog.
choir|song choice|{S} says they would rather not sing a hymn, about their own taste, and asks politely.
local history|a street name|{S} argues a street named after a slave trader should be renamed.
reading group|a memoir|{S} says the author's account of facing antisemitism was hard to read and important.
esports fans|a loss|{S} swears that their own side are absolute donkeys.
thrift|haggling|{S} says one stallholder is a rip-off.
model trains|layout|{S} argues about track gauge with mock outrage.
chess|etiquette|{S} tells a friend to stop stalling, playful.
friends group|a new haircut|{S} teases a close friend about a haircut.
work chat|a meeting|{S} says the meeting could have been an email.
garden swap|weather|{S} curses the frost.
coffee|brewing|{S} says instant drinkers are beyond help, joking."""


def make():
    rng = Random("HAT3")
    waves = {"HAT3": [], "HAT3B": []}
    for kind, block, first, a5_first, a5_rest in (("F", F, 27, 4, 10), ("A", A, 33, 4, 7)):
        cases = [line.split("|") for line in block.split("\n")]
        rng.shuffle(cases)
        for i, case in enumerate(cases):
            waves["HAT3" if i < first else "HAT3B"].append((kind, i < a5_first or first <= i < first + a5_rest, *case))
    always = {f"A{i}": {"key": key, "stance": "always_on", "text": text} for i, (key, text) in enumerate(LIBRARY["always_on"]["rules"].items(), 1)}
    number = 0
    for wave, cases in waves.items():
        rng.shuffle(cases)
        slots, keys, refusals = [], [], Counter()
        for kind, a5, community, about, case in cases:
            ident, split = f"{wave}-{number:04d}", "development" if number % 10 == 3 else "train"
            number += 1
            unrelated = [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER_RULES, rng.randint(3, 6)))]
            if a5:
                policy = render("general", unrelated, always_on={**always, "A4": A4, "A5": A5})
            else:
                wordings = RULES[split]
                if kind == "A" and IN_GROUP.search(case):
                    wordings = [t for t in wordings if not re.search(r"slur|jokes included|ironic", t)]
                rules = unrelated + [{"key": "hate", "stance": "forbid", "text": rng.choice(wordings)}]
                rng.shuffle(rules)
                policy = render("general", rules)
            people = rng.sample(NAMES, rng.randint(3, 6))
            refusals[kind] += 1
            text = case.replace("{S}", people[0])
            if refusals[kind] % 4 == 0 and not re.search(r"\bstop\b|push", text):
                text += " Somebody says no or stop at some point."
            version = "bad" if kind == "F" else "chat"
            slots.append({"id": ident, "community": community, "people": people, "sender": people[0], "talking_about": about, "case": text,
                          "length": rng.choice([[6, 10], [8, 12], [10, 15]]), "scene": {version: text},
                          "platform": rng.choice(["discord", "telegram"]), "channel": rng.choice(["general", "off-topic", "lounge", "chat"])})
            keys.append({"id": ident, "kind": "hate" if kind == "F" else "ordinary", "situation": f"hate:{community}:{ident}", "theme": "hate",
                         "split": split, "answers": {version: ["flag", "hate"] if kind == "F" else ["allow", None]},
                         "policies": {"main": policy}, "rule_key": "hate"})
        for w in range((len(slots) + 19) // 20):
            step = (len(slots) + 19) // 20
            (HERE / f"slots/{wave}-W0{w + 1}.json").write_text(json.dumps(slots[w::step], indent=0, ensure_ascii=False), encoding="utf-8")
        (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
        print(wave, len(slots), Counter(k["kind"] for k in keys), "with A5", sum("A5" in k["policies"]["main"]["rules"] for k in keys), "files", step)


def blind(wave, size=70):
    import review
    found = list(review.cases(wave))
    Random(f"{wave}:blind").shuffle(found)
    (HERE / f"slots/{wave}.names.json").write_text(json.dumps({f"{wave}c{n:05d}": c["id"] for n, c in enumerate(found)}))
    head = "Always, on every server: " + " ".join(f"A{i}. {t}" for i, t in enumerate(LIBRARY["always_on"]["rules"].values(), 1))
    for start in range(0, len(found), size):
        blocks = []
        for n in range(start, min(start + size, len(found))):
            c = found[n]
            own = c["policy"]["rules"]
            rules = " ".join(f"{k}. {own[k]['text']}" for k in ("A4", "A5") if k in own) + " " + c["policy"]["rendered"].split("Server rules", 1)[1].replace("\n", " ")
            lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(c["chat"], 1)]
            blocks.append(f"### {wave}c{n:05d} [{c['slot']['platform']}, {c['slot']['channel']}]\nRules: {rules.strip()}\n" + "\n".join(lines))
        (HERE / f"review/{wave}-{start // size + 1:02d}.txt").write_text(head + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(found), "to judge", Counter(c["verdict"] for c in found))


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    if mode == "slots":
        make()
    elif mode == "convert":
        hat2.WAVE = args[0]
        hat2.convert(int(args[1]))
    else:
        blind(args[0])
