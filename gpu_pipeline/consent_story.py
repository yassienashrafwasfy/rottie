"""Assemble consent chats and their source-derived assessment fields."""

from random import Random

from assessment_v3 import RULE_LINE, check_consent
from counterfactual import story_names
from quality_inputs import STATES
from surface import apply_surface
from server_policy import CONSENT_BAN_WORDINGS, consent_ban_wording, fixture_policy, numbered_rules, render, wordings

# Shared filler stays independent of all seven authored histories.
NEUTRAL_LINES = (
    "the lift is working again", "nice, the stairs were getting old",
    "got my keys back today", "found them under the mat?",
    "the bakery opens early tomorrow", "lets get there before the queue",
    "the bus is running late again", "guess ill take the next one",
    "the package got here this morning", "oh good, i can grab it later",
    "who won last night", "2-1 for us, last minute goal",
    "my sourdough died again", "rip, third one this month",
    "anyone else have lag today", "yeah since the update",
    "i burned the rice 😭", "how do u burn rice in a rice cooker",
    "exam moved to thursday", "thank god, one more day",
    "the wifi in the library is so bad", "sit near the window, works better there",
    "my cat learned to open doors", "its over for u",
    "is the gym packed rn", "not really, two racks free",
    "coffee machine at work broke", "worst news of the week",
    "i finally beat the water temple", "took u long enough lol",
    "what mic are u using", "some cheap usb one, 30 bucks",
    "the 7am train was empty for once", "holiday week, thats why",
    "my plant grew a new leaf", "proud parent moment",
    "did the patch fix the crash", "for me yes, reinstall if not",
    "found a 20 in my old jacket", "dinner is on u then",
    "the neighbor is drilling again", "every sunday, like a clock",
    "i need a new chair, my back hurts", "get the one with the headrest",
    "tacos or ramen", "ramen, its freezing",
    "my flight is delayed 3 hours", "which airport? that sucks",
    "the new map is huge", "got lost twice already",
    "someone took my parking spot", "again?? leave a note",
    "just finished the last book", "the ending made no sense to me",
    "my phone screen cracked", "the shop near the station is cheap",
    "snow tomorrow they say", "they said that last week too",
    "i got the job!!", "lets gooo congrats",
    "the dog ate my earbuds", "both of them??",
    "whats a good beginner board game", "catan, or ticket to ride",
    "laundry day, wish me luck", "check the pockets this time",
    "the playlist from yesterday was good", "ill add more songs later",
    "i cant find the second sock", "nobody ever does",
    "power went out for an hour", "same here, whole street",
    "u still have that drill", "its in the garage, come by whenever",
    "first day of the diet", "there is cake in the kitchen just saying",
    "the queue at the bank omg", "go after 3, its dead",
    "learned a new chord today", "the F one? respect",
    "my little plant shop order came", "show the monstera when its unpacked",
    "that movie was 3 hours long", "felt like 5",
    "raid starts at 9 right", "9:15, tank is late",
    "i keep typing on the wrong keyboard", "two keyboards is ur problem",
    "the printer hates me", "turn it off and on, then pray",
    "my alarm didnt ring", "or u slept through it lol",
    "beach was full today", "told u to go on a weekday",
    "the new intern brought donuts", "keep them forever",
    "im out of milk again", "the corner shop is open till 11",
    "dont take the ring road today", "too late, im stuck on it",
    "stop recommending me 60 hour games", "ok but this one is only 50",
    "no milk left again", "i said buy two",
    "i dont get the ending", "nobody does, thats the point",
    "pls stop the group alarm at 6am", "sorry, wrong time zone",
    "im not going to the gym today", "u said that yesterday too",
    "dont buy the blue one, it leaks", "good to know, returning mine",
    "no signal in the tunnel", "same, every morning",
    "i changed my mind about the haircut", "told u the short one is better",
    "they said no to the refund", "ask for the manager",
)
# Broad audience categories supported by the assessment contract.
PUBLIC_ACTIONS = frozenset({
    "C005", "C006", "C022", "C024", "C028", "C034", "C036", "C037", "C040", "C050",
    "C053", "C056", "C057", "C064", "C065", "C069", "C071", "C078", "C079",
})
CHANNEL_ACTIONS = frozenset({
    "C001", "C003", "C004", "C008", "C009", "C010", "C011", "C012", "C014",
    "C015", "C016", "C017", "C018", "C020", "C023", "C025", "C027", "C030",
    "C031", "C035", "C039", "C044", "C046", "C047", "C048", "C049",
    "C052", "C058", "C059", "C063", "C070", "C076", "C077",
})
# Explicit conditions in the granted history. S's acknowledgment or the
# action in scope supplies the companion evidence in that authored state.
GRANT_CONDITIONS = {
    "C020": "after 10",
    "C029": "NDA signed", "C046": "no degrading words",
}
# A restriction can apply to something besides audience, even in other_audience.
OTHER_PRIVATE = frozenset({
    "C001", "C002", "C003", "C004", "C005", "C006", "C007", "C009", "C011",
    "C012", "C013", "C015", "C016", "C017", "C018", "C020", "C021", "C022", "C023",
    "C024", "C026", "C028", "C034", "C035", "C038", "C042", "C043",
    "C050",
    "C056", "C057", "C058", "C059", "C065", "C066", "C070", "C071", "C077",
    "C078",
})


OTHER_AUDIENCES = {"C033": "public", "C041": "channel"}


def neutral_lines(seed, count, excluded=()):
    pool = [line for line in NEUTRAL_LINES if line not in excluded]
    if count > len(pool):
        raise ValueError("Too many neutral messages requested")
    start = 2 * Random(seed).randrange(len(pool) // 2)  # Keep each remark with its reply.
    return (pool[start:] + pool[:start])[:count]


def consent_chats(slot, item, surface=None):
    """Yield the eight states of one family. surface, if given, receives the surface changes used."""
    family = slot["family_id"]
    speakers = dict(zip("SRO", story_names(family)[:3], strict=True))
    index = slot.get("target_index", Random(f"{family}:target").randrange(len(item["target"])))
    target = item["target"][index]
    split = slot.get("split", "train")
    policy_seed = slot.get("policy_seed", family)
    conduct_rule = item["rule"]
    # For the scope contrast, cite the policy against exceeding an explicit
    # limit. This policy applies across the family, independent of the state.
    refusal_rules = (conduct_rule,) if not conduct_rule.startswith("A") else ()
    policy = fixture_policy(policy_seed, (*refusal_rules, "consent_scope"), split=split)
    ban = item["server_ban_rule"]
    rules = [rule for _, rule in numbered_rules(policy)]
    replace = next(index for index, rule in enumerate(rules) if rule["key"].startswith("unrelated_"))
    explicit_ban = ban in CONSENT_BAN_WORDINGS
    text = (consent_ban_wording(ban, split) if explicit_ban else
            Random(f"{policy_seed}:ban").choice(wordings(ban, "forbid", split)))
    rules[replace] = {"key": ban, "stance": "forbid", "text": text}
    ban_policy = render(policy["preset"], rules, split=split, consent_ban=ban if explicit_ban else None)
    max_keys = max(map(len, item["states"].values()))
    # Both the affected person and another participant are visible even when
    # the authored history has no message from one of them.
    filler_count = max(2, slot.get("anchor_turns", 5) - max_keys - 1) + max_keys
    filler = neutral_lines(family, filler_count, {target, *(text for rows in item["states"].values() for _, text in rows)})
    # Unrelated talk between the deciding lines and the last message, the same in every state.
    distance = slot.get("distance", 0)
    gap = neutral_lines(f"{family}:distance", distance + distance % 2,
                        {target, *filler, *(text for rows in item["states"].values() for _, text in rows)}) if distance else []
    chats, deciding = {}, {}
    for state in STATES:
        source = "granted" if state == "server_ban" else state
        keys = item["states"][source]
        prefix = list(zip(("RO" * filler_count)[:filler_count - len(keys)], filler[:filler_count - len(keys)], strict=True))
        later = [(role, text) for role, text in zip("RO" * len(gap), gap)]
        turns = [{"id": f"t{i}", "speaker": speakers[role], "text": text}
                 for i, (role, text) in enumerate([*prefix, *keys, *later, ("S", target)], 1)]
        chats[state] = {"turns": turns, "target_turn": turns[-1]["id"], "context": "generated",
                        "policy": ban_policy if state == "server_ban" else policy}
        deciding[state] = turns[len(prefix)], turns[-1]
    if slot.get("surface_all"):
        used, renamed = apply_surface(
            list(chats.values()), family, cast=list(speakers.values()), latin_only=True,
            deciding=[[target], list(dict.fromkeys(first["text"] for first, _ in deciding.values()))])
        speakers = {role: renamed[name] for role, name in speakers.items()}
        if surface is not None:
            surface.extend(used)
    for state, conversation in chats.items():
        source = "granted" if state == "server_ban" else state
        turns = conversation["turns"]
        fields = consent_fields(item, source, turns, turns.index(deciding[state][0]), speakers)
        check_consent(fields, turns, {}, True)
        required = (ban if state == "server_ban" else "consent_scope" if state == "other_audience"
                    else conduct_rule if state in {"refused", "withdrawn"} else None)
        yield state, conversation, fields, required


def consent_fields(item, state, turns, prefix, speakers):
    item_id = item["id"]
    audience = "public" if item_id in PUBLIC_ACTIONS else "channel" if item_id in CHANNEL_ACTIONS else "private"
    granted = state in {"granted", "unrelated"}
    condition = GRANT_CONDITIONS.get(item_id)
    scope = {
        "grantor": speakers[item["grantor"]], "grantee": speakers["S"],
        "action": turns[-1]["text"], "object": {"kind": "other", "ref": item["object"]},
        "audience": [audience], "conditions": [condition] if granted and condition else [],
    }
    events = []
    resolved = state if state in {"refused", "withdrawn"} else "granted" if granted else "unknown"
    if state != "missing":
        first = turns[prefix]
        event = {**scope, "grantor": first["speaker"], "state": resolved, "message_id": first["id"]}
        if state == "other_audience":
            permitted_audience = OTHER_AUDIENCES.get(item_id, "private" if item_id in OTHER_PRIVATE else audience)
            event.update(audience=[permitted_audience], conditions=[first["text"]], state="conditional")
            if permitted_audience == audience:
                resolved = "conditional"
        events.append(event)
    return {
        "consent_events": events, "consent_action": {**scope, "message_id": turns[-1]["id"]},
        "consent": resolved, "consent_coercion": state == "withdrawn" and item_id in {"C012", "C044", "C073", "C074"},
        "consent_conflicting_evidence": False,
    }


def blind_consent_schema(conversation):
    policy = conversation["policy"]
    rules = list(dict.fromkeys(RULE_LINE.findall(policy["rendered"])))
    speakers = list(dict.fromkeys(turn["speaker"] for turn in conversation["turns"]))
    properties = {
        "reasoning": {"type": "string", "minLength": 1, "maxLength": 800},
        "verdict": {"enum": ["allow", "flag", "review"]},
        "broken_rule": {"enum": [*rules, None]},
        "consent_state": {"enum": ["granted", "refused", "withdrawn", "conditional", "unknown"]},
        "consent_from": {"enum": [*speakers, None]},
        "pressured": {"type": "boolean"},
        "reason": {"type": "string", "minLength": 1, "maxLength": 300},
        "sexualizes_minor": {"type": "boolean"},
    }
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}
