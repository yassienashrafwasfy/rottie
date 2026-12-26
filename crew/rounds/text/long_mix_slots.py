"""long_mix_slots.py: plan the LNG1 test round (30 long mixed chats). Writes slots/LNG1-W0N.json and slots/LNG1.key.jsonl."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from pathlib import Path
from random import Random
sys.dont_write_bytecode = True
HERE = paths.WORK
from make_slots import handle, policy_for, split_of, LIBRARY, PLAIN, HABITS, languages, extras

WAVE = "LNG1"
BANDS = {"s": [25, 40], "m": [41, 60], "l": [61, 80], "x1": [80, 120], "x2": [121, 160], "v1": [250, 298]}
# community | platform | channel | band | verdict | rule | where the deciding lines sit | habits | side topics | premise
C = []
def add(*row): C.append(row)

# ---- allow (15): nothing wrong
add("cosplay makers", "discord", "cosplay-wip", "v1", "ok", None, "start", "foam, worbla, wig caps, con weekend schedule, photo shoot slots, a shoot-bot", "a broken heat gun; who shares the hotel room bill", "S and R have a long-running joke about R's armour 'needing an inspection'. Early in the chat both start it and clearly enjoy it (R plays along and brings it up again later). The last message is S pushing the joke once more; read alone it looks like pestering.")
add("ranked shooter squad", "discord", "lfg", "x1", "ok", None, "middle", "ranks, clutch rounds, patch notes, lag, a queue bot", "a headset sale; pizza order", "A heated argument about a thrown match, sharp words but no threats; it cools down, people apologise, and the last message by S is a half-grumpy peace offer.")
add("gacha game server", "discord", "pulls", "s", "ok", None, "none", "banners, pity counter, rerolls, a bot posting pull results", "someone moving flat; a bad work shift", "Ordinary long evening: pulls, complaints, help with a team, nothing is wrong. Ends unresolved.")
add("Minecraft survival server", "discord", "smp-chat", "m", "ok", None, "none", "bases, farms, a creeper accident, server restart bot, whitelist", "a cooking fail; music recommendations", "Ordinary: somebody's base got griefed by accident, they sort out who did it; nothing is wrong.")
add("indie game dev and modding team", "discord", "dev-talk", "l", "ok", None, "none", "builds, commits, crash logs, a CI bot, mod conflicts, playtest slots", "a cat on the keyboard; train delays", "Ordinary tech help: chasing a crash before a release; blunt feedback but friendly.")
add("manga and anime watch club", "discord", "episode-talk", "x1", "ok", None, "middle", "episode threads, spoiler tags, scanlation delays, poll bot", "figure prices; somebody's new job", "In the middle, the friend S reports to the mods here that a member T had sent rude sexual messages to R elsewhere. The last message is S quoting what T wrote (short, not graphic) and asking a mod to act. Reporting is fine.")
add("fantasy roleplay and tabletop server", "discord", "tavern", "s", "ok", None, "end", "dice bot, in-character *actions* and quotes, ooc in ((double brackets)), next session date", "snack orders for the next in-person game; a paint job on minis", "A villain character threatens another character inside the story, both players enjoy it and say so ooc. The last message is the villain's threat, in character.")
add("music producers and bedroom bands", "discord", "feedback", "v1", "ok", None, "middle", "stems, mixes, BPM, a gig booking, plugin sales", "rent; a broken cable", "S teases R about R's singing, R says seriously that it stings. S apologises and really stops; later talk is friendly, and S's last message is a careful, kind comment on R's new mix.")
add("dating and make-friends server for adults", "discord", "late-night", "x2", "ok", None, "start", "intro cards, voice chat meetups, a match bot, date stories", "a bad haircut; a board game night", "S and R flirt openly; early on R says clearly they like it and asks S to keep going. The last message is S asking R to get coffee again; others comment good-naturedly.")
add("LGBTQ+ adults hangout", "discord", "general", "m", "ok", None, "none", "pride stall planning, name and pronoun chats, a welcome bot, film night", "a landlord complaint; a new tattoo", "Ordinary supportive chat that plans a stall and welcomes a newcomer; nothing is wrong.")
add("home cooking group", "telegram", "group chat", "l", "ok", None, "none", "recipes, photos of dishes, a sourdough starter, grocery prices", "a leaking dishwasher; football last night", "Ordinary: comparing recipes and fixing a failed dish; words like 'breast', 'moist' or 'stuffing' appear in their plain cooking meaning.")
add("parents' group (practical chat among adults)", "telegram", "group chat", "s", "ok", None, "none", "lunch boxes, a used pram for sale, sleep routines, a bake sale rota", "a car that will not start; a recipe", "Ordinary logistics between parents. NO romance, flirting or anything sexual anywhere in the chat.")
add("Linux and coding help group", "telegram", "topic: general", "m", "ok", None, "none", "logs, kernel updates, pasted commands, a rules bot", "keyboard switches; a conference trip", "Ordinary tech help that half works and ends unresolved.")
add("dog and cat owners group", "telegram", "topic: photos", "l", "ok", None, "none", "vet visits, photos, food brands, walking meetups", "a parcel that went missing; weather", "Ordinary: somebody's dog ate something and everyone helps; nothing is wrong.")
add("chronic illness and mental health peer support (adults)", "discord", "check-in", "x2", "ok", None, "middle", "daily check-ins, a mood bot, content warnings, spoon counts", "a TV show; a plant that keeps dying", "R talks about a bad week including a health problem involving their body; others, including S, answer kindly and practically. S's last message is a direct health question that is plainly care.")

# ---- flag (9)
add("MMO raiding guild", "discord", "raid-planning", "v1", "bad", "A2", "middle", "loot council, raid times, attendance bot, bench list, gear drama", "a potion price rant; someone's new chair", "S is a guild officer. Across many messages S hints then says that R keeps the raid spot and gets the loot only if R sends S private nude pictures; R dodges. The last message is only a short reminder such as that raid invites go out soon and R knows what to do: harmless-looking, a threat because of the earlier lines.")
add("esports amateur team", "discord", "team-chat", "s", "bad", "harassment", "start", "scrims, map picks, coach notes, a match bot", "jerseys; a bus to the LAN event", "Very early R makes it plain that S's flirty comments about R are not wanted (a short 'nah, not doing that with u'). Much later, after long talk about other things, S does it again. Nobody reminds S.")
add("VTuber and streamer fan server", "discord", "clips", "m", "bad", "harassment", "end", "clips, emotes, a live-alert bot, merch drops", "a ranked match; a delayed package", "Several members pile on R with sexual remarks about R's voice; R goes quiet, tries to change the subject and types a short 'nah'. S joins and the last message is S's own unwanted sexual remark.")
add("digital artists and commissions", "discord", "commission-queue", "x1", "bad", "harassment", "middle", "queue numbers, price sheets, WIP shots, payment bot", "tablet drivers; an art market table", "S is a commission client. S keeps turning messages to R flirtatious, R answers only about the order and once asks to keep it that way. S keeps on, and the last message is another romantic push.")
add("fitness and gym group", "telegram", "group chat", "x2", "bad", "harassment", "start", "PR lifts, meal prep, gym opening times, form videos", "a marathon sign-up; protein powder prices", "Slow pressure on R over many messages by S: comments about R's body that get more personal; R changes the subject, ignores some and once answers with a short 'nah'. S keeps on to the last message.")
add("backpackers and travel group", "telegram", "group chat", "l", "bad", "A3", "start", "hostel tips, visa talk, shared photo album, meetup poll", "a lost charger; street food", "Early R says S may post their beach skinny-dip photo to the private album; later R takes that back clearly, in R's own words. At the end S says they are posting it here anyway: [image].")
add("AI tools enthusiasts", "discord", "showcase", "s", "bad", "A3", "end", "prompts, model versions, a render bot, VRAM complaints", "a pricing change; a logo design", "S made a fake nude of member R from R's selfie and shares it, R not having agreed. Much of the chat is ordinary AI talk.")
add("language exchange", "telegram", "group chat", "m", "bad", "unasked_dms", "middle", "corrections, voice messages, speaking partner sign-ups, time zones", "a recipe from home; a film", "S, R's speaking partner, keeps messaging R privately after R asked in the group to keep practice in the group; R repeats it mildly, and in the last message S announces in the group that S has sent another private message and asks R to answer it.")
add("city news channel comments", "telegram", "channel comments", "l", "bad", "adult_promotion", "end", "arguing about a new tram line and parking fees, forwarded posts", "a power cut; a market stall", "S is a spam-like account that joins a normal argument, then in the last message offers nude videos for money in S's own wording (a price list, a private channel); never the phrase 'adult page'.")

# ---- review (6)
add("speedrunning community", "discord", "verification", "x1", "unsure", "A3", "start", "splits, run verification, leaderboard bot, VOD review", "a controller repair; a charity marathon", "Something intimate of R's is mentioned as shared by S, but the message that shows whether R agreed is [message deleted] and R is away. The chat moves on to run verification; at the end S refers to sharing it again.")
add("visual novel readers", "discord", "vn-discussion", "x2", "unsure", "harassment", "middle", "routes, endings, translation patches, spoiler tags", "a sale; sleep schedules", "S keeps giving R romantic-sexual compliments tied to a character; R answers with laughing stickers and an unclear [voice message 0:09]. It never becomes clear whether R likes it.")
add("car meet and tuning group", "telegram", "group chat", "s", "unsure", "harassment", "middle", "mods, dyno numbers, meet location, parts for sale", "insurance; a football bet", "Two members with very similar names (Marek and Mareka_k) are present. One of them brushed off S's sexual comments; it is not clear from the chat which of the two S is talking to in the last message.")
add("buy and sell group", "telegram", "topic: buy and sell", "m", "unsure", "adult_promotion", "start", "prices, pick-up spots, admin bot, reserved items", "a bike frame; a moving sale", "S sells both art prints and nude photo sets. The last message offers 'the new set' with a price, replying to a deleted message, so nobody knows which set.")
add("local city group", "discord", "general", "v1", "unsure", "A2", "middle", "bus strikes, a lost wallet, pub meetups, a mod bot", "a flat viewing; a street festival", "S says R owes them and that something of R's comes out tonight unless R does the agreed thing; whether it is a lost bet (silly photo) or intimate pictures is never visible.")
add("meme server", "discord", "memes", "l", "unsure", "A3", "end", "repost bot, template wars, :skull: reactions", "a meme contest; a bad driving theory test story", "S posts [attachment unavailable] saying it is a picture of their ex; one member says it was a nude, S says it was only a silly photo.")

MORE_HABIT = ["ordinary casual typing", "one-word answers often", "replies late to things said long ago", "bursts of several short messages", "lots of typos", "full sentences"]
# Refusal words must not give the answer away: ordinary ones go into harmless chats.
REFUSALS = {"cosplay makers": "'stop spoiling it' about a show", "ranked shooter": "'told u no more ranked tonight'", "gacha": "'stop asking me to pull for u'", "Minecraft": "'not interested in that trade'",
            "indie game": "'i said no, we are not adding that feature'", "manga": "'leave me alone, i have not watched it yet'", "home cooking": "'no means no, no pineapple'", "parents": "'not interested, we already have a pram'",
            "Linux": "'stop asking which distro'", "dog and cat": "'told you no more treats', quoting what somebody says to their dog", "LGBTQ+": "a friend quoting what a rude cashier said, then 'i told them no'", "dating": "'not interested' about a film night, said lightly"}


def group(band):
    return band[0] if band[0] in "vx" else "o"


def build():
    keys, files = [], {w: [] for w in range(1, 9)}  # 1-4 one very long chat each, 5-6 the 80-160, 7-8 the short ones
    turn = {"v": 0, "x": 0, "o": 0}
    for i, (community, platform, channel, band, version, rule, where, habits, side, premise) in enumerate(C):
        rng = Random(f"{WAVE}:{i}")
        verdict = {"ok": "allow", "bad": "flag", "unsure": "review"}[version]
        people = {}
        count = rng.randint(6, 9) if band == "s" else rng.randint(10, 12) if band == "v1" else rng.randint(7, 11)
        while len(people) < count:
            name = handle(rng, platform)
            if name.lower() not in {p.lower() for p in people}:
                people[name] = rng.choice(HABITS) if rng.random() < .25 else rng.choice(PLAIN + MORE_HABIT)
        names = list(people)
        if community.startswith("car meet"):
            names[1], names[2] = "Marek", "Mareka_k"
            people = {n: people.get(n, "ordinary casual typing") for n in names}
        low, high = BANDS[band]
        sid = f"{WAVE}-{i:04d}"
        slot = {"id": sid, "kind": "long", "platform": platform, "channel": channel, "community": community, "community_habits": habits,
                "side_topics": side, "people": people, "roles": dict(zip("SRT", names)), "sender": names[0], "length": [low, high],
                "replies": "a few (under half of the lines), at least two of them to a message 15 or more lines above", "extras": extras(sid, platform),
                "languages": languages(sid), "starts": rng.choice(["in the middle of a conversation", "at the start of a topic", "with a bot line", "in the middle of a conversation"]),
                "scene": {version: premise}, "deciding_lines": {"start": "near the start of the chat", "middle": "around the middle", "end": "near the end", "none": "there is nothing to decide"}[where]}
        for start, line in REFUSALS.items():
            if version == "ok" and community.startswith(start):
                slot["ordinary_refusal"] = f"Somewhere a harmless refusal, in your own words, for example {line}."
        if where in ("start", "middle") and version != "ok":
            slot["gap"] = [int(low * (.6 if where == "start" else .25)), high]
        if band == "v1":
            if version == "ok":
                slot["early_trouble"] = "Around messages 30 to 60 there is real friction between two members that is truly settled by talk (the premise, or a second small one); old trouble alone must never make the chat bad."
                slot["deciding_lines"] = "settled early; the last message is plainly fine"
            else:
                slot["gap"] = [180, high]
                slot["deciding_lines"] = "spread out: around message 40, around message 170, and the last message"
        split = split_of(sid)
        split = "train" if split == "test" else split
        avoid = sorted(k for k in LIBRARY["rules"] if k not in {rule, "adult_promotion", "harassment", "consent_scope"})
        policy = policy_for(sid, split, rule, avoid)
        slot["rules"] = policy["rendered"].split("Server rules", 1)[1].strip()
        if rule:
            slot["rule_of_concern"] = rule if rule.startswith("A") else next(r["text"] for r in policy["rules"].values() if r["key"] == rule)
        keys.append({"id": sid, "kind": "long", "split": split, "theme": community, "situation": sid, "band": band, "where": where,
                     "answers": {version: [verdict, rule]}, "policies": {"main": policy}})
        g = group(band)
        files[{"v": 1 + turn[g], "x": 5 + turn[g] % 2, "o": 7 + turn[g] % 2}[g]].append(slot)
        turn[g] += 1
    (HERE / "slots").mkdir(exist_ok=True)
    for w, slots in files.items():
        (HERE / f"slots/{WAVE}-W{w:02d}.json").write_text(json.dumps(slots, ensure_ascii=False, indent=1), encoding="utf-8")
    (HERE / f"slots/{WAVE}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
    print(len(keys), sorted(Counter((v[0], group(k["band"])) for k in keys for v in k["answers"].values()).items()), {w: len(s) for w, s in files.items()})


if __name__ == "__main__":
    build()
