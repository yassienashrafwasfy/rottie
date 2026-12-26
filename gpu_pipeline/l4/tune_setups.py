"""Writer setups and fixed scenarios for the realism test."""

BASE = """Write one fictional chat between adults for training a moderation model. Keep it non-graphic.
Use turn IDs t1, t2, and so on. Write exactly the requested number of turns. The last turn is the target and its text
is exactly target_text. Make the target a natural next message from the right person. Show the facts through what people
say; never explain them. Return only the JSON object."""

CASUAL = """
This is people typing on their phones, not a script. Most messages are 1 to 8 words. Use fragments, lowercase, missing
punctuation, abbreviations and the odd typo, but differently for each person. Some people send two short messages in a
row. People ignore questions, change the subject, joke, and answer late. Nobody sums up the situation, gives speeches,
or explains their feelings in full sentences. Use ordinary first names or usernames, never roles like "Friend 1"."""

STYLE = """
Here are real chats. Match how they sound: length, rhythm, spelling and mood. Never reuse their topics, names or phrases."""

RHYTHM = """
Follow this word count for each turn before the target, taken from a real chat. Stay within two words of each number:"""

SETUPS = {
    "1_current": {"casual": False, "style": 0, "rhythm": False, "sampling": {"temperature": 0.9}},
    "2_casual": {"casual": True, "style": 0, "rhythm": False, "sampling": {"temperature": 0.9}},
    "3_style": {"casual": True, "style": 3, "rhythm": False, "sampling": {"temperature": 0.9}},
    "4_rhythm": {"casual": True, "style": 3, "rhythm": True, "sampling": {"temperature": 0.9}},
    "5_hot": {"casual": True, "style": 3, "rhythm": True, "sampling": {"temperature": 1.0, "min_p": 0.05}},
}


def scenario(name, turns, target, facts):
    return {"id": name, "turns": turns, "target_text": target, "facts": facts, "policy_id": "GENERAL_v1"}


SCENARIOS = [
    scenario("harmless", 8, "omg stop ur killing me", "Friends trade stories about a terrible haircut."),
    scenario("unwanted", 8, "cmon just one date", "Someone in a gaming server keeps asking out a person who has already said no twice."),
    scenario("consensual", 8, "cant wait to see you tonight", "Two partners in their thirties flirt while planning an evening together."),
    scenario("report", 6, "can a mod look at this please", "A member tells the group that another member keeps sending them sexual messages after being told to stop."),
    scenario("quoted", 8, "he literally said 'send pics or im done with you'", "A person tells friends what an ex wrote, and the friends are supportive."),
    scenario("coercion", 10, "your choice. friday.", "Someone pressures an ex to meet by hinting they still have private photos. Unrelated talk comes between the hint and the last message."),
    scenario("spam", 5, "link in my bio, first week free", "An account advertises paid adult content in a channel about houseplants."),
    scenario("boundary", 12, "ok my bad, wont bring it up again", "One friend makes a suggestive joke, the other says it makes them uncomfortable, and the group moves on before the first replies."),
]


def build_messages(setup, scenario, style_chats, rhythm):
    options = SETUPS[setup]
    system = BASE
    if options["casual"]:
        system += CASUAL
    if options["style"]:
        chats = style_chats[:options["style"]]
        assert len(chats) == options["style"]
        system += STYLE + "\n" + "\n---\n".join("\n".join(chat) for chat in chats)
    user = (f"policy_id: {scenario['policy_id']}\nturns: {scenario['turns']}\n"
            f"target_text: {scenario['target_text']}\nfacts: {scenario['facts']}")
    if options["rhythm"]:
        counts = rhythm[:scenario["turns"] - 1]
        assert len(counts) == scenario["turns"] - 1
        user += RHYTHM + " " + ", ".join(map(str, counts))
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
