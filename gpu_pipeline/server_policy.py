"""Render reproducible custom server policies from the rule library."""

import json
import random
import re
from pathlib import Path

LIBRARY = json.loads((Path(__file__).resolve().parent / "configs/server_rules.json").read_text())
RULE_FIT = json.loads(Path(__file__).with_name("configs").joinpath("rule_fit.json").read_text())
TEST_RULES = json.loads(Path(__file__).with_name("configs").joinpath("server_rules_test.json").read_text())["rules"]
CONFLICTS = json.loads(Path(__file__).with_name("configs").joinpath("rule_conflicts.json").read_text())
CONSENT_BAN_WORDINGS = LIBRARY["consent_ban_wordings"]
HELD_OUT = {text.casefold().removesuffix(".") for stances in TEST_RULES.values()
            for texts in stances.values() for text in texts}
HELD_OUT.update(wordings["test"].casefold().removesuffix(".") for wordings in CONSENT_BAN_WORDINGS.values())
SEVERITY_TEXT = "\n".join(f"{key}: {value}" for key, value in LIBRARY["severity"].items())


def wordings(key, stance, split):
    if split == "test" and key in TEST_RULES and stance in TEST_RULES[key]:
        return TEST_RULES[key][stance]
    return LIBRARY["rules"][key][stance]


def check_policy_split(policy, split):
    for rule in policy["rules"].values():
        text = rule["text"]
        if rule["stance"] == "forbid" and rule["key"] == policy.get("consent_ban"):
            assert text == consent_ban_wording(rule["key"], split), "Consent ban uses the wrong wording split"
            continue
        # A keyed contrast uses its vetted wording even when the held-out pool lacks a fit.
        if (split == "test" and rule["key"] in TEST_RULES and rule["stance"] in TEST_RULES[rule["key"]]
                and not (rule["stance"] == "forbid" and text in RULE_FIT.get(policy.get("rule_fit"), ()))):
            assert text in TEST_RULES[rule["key"]][rule["stance"]], "Test policy uses a training wording"
        if split != "test":
            assert text.casefold().removesuffix(".") not in HELD_OUT, "Held-out wording outside test"
    if split != "test":
        lines = re.split(r"(?:^|\s)[AP]\d+\. ", policy["rendered"])
        assert all(line.strip().casefold().removesuffix(".") not in HELD_OUT for line in lines)


def render(preset, rules, *, show_stances=False, split=None, noise_seed=None, rule_fit=None, always_on=None,
           consent_ban=None):
    common = LIBRARY["always_on"]
    entries = dict(always_on) if always_on is not None else {
        f"A{index}": {"key": key, "stance": "always_on", "text": wording}
        for index, (key, wording) in enumerate(common["rules"].items(), 1)
    }
    entries.update({f"P{index}": rule for index, rule in enumerate(rules, 1)})
    assert 3 <= len(rules) <= 14
    lines = [common["note"]]
    rng = random.Random(noise_seed)
    for number, rule in entries.items():
        if number == "P1":
            lines.append("Server rules")
        stance = f" [{rule['stance']}]" if show_stances else ""
        text = rule["text"]
        join = False
        if noise_seed is not None and number.startswith("P") and rng.random() < .15:
            swaps = [match.start() for match in re.finditer(r"(?=([a-zA-Z])([a-zA-Z]))", text)
                     if match[1].lower() != match[2].lower()]
            operations = ["lower"] if text != text.lower() else []
            if text.endswith("."):
                operations.append("period")
            if swaps:
                operations.append("swap")
            if number != "P1":
                operations.append("join")
            if operations:
                operation = rng.choice(operations)
                if operation == "lower":
                    text = text.lower()
                elif operation == "period":
                    text = text[:-1]
                elif operation == "swap":
                    i = rng.choice(swaps)
                    text = text[:i] + text[i + 1] + text[i] + text[i + 2:]
                else:
                    join = True
        line = f"{number}.{stance} {text}"
        if join:
            lines[-1] += " " + line
        else:
            lines.append(line)
    policy = {"rendered": "\n".join(lines), "preset": preset, "rules": entries}
    if rule_fit is not None:
        policy["rule_fit"] = rule_fit
    if consent_ban is not None:
        policy["consent_ban"] = consent_ban
    if split is not None:
        policy["wording_split"] = split
        check_policy_split(policy, split)
    return policy


def server_policy(seed, *, split="train", preset=None, required_rule=None, forbid_rule=None, language="english", avoid=()):
    """avoid lists rule keys the harmless version of a story would break, so the server may not forbid them."""
    assert required_rule is None or forbid_rule is None
    assert forbid_rule not in avoid
    required_rule = forbid_rule or required_rule
    rng = random.Random(seed)
    presets = LIBRARY["presets"]
    assert split in {"train", "development", "test"}
    if preset is None:
        preset = rng.choices(list(presets), weights=[entry["share"] for entry in presets.values()])[0]
    spec = presets[preset]
    choices = [(key, stance) for stance in ("forbid", "allow") for key in spec.get(stance, ())]
    unrelated_count = rng.randint(1, 4)
    excluded_exceptions = {forbid_rule}
    if forbid_rule == "sex_education":
        excluded_exceptions.add("health")
    exceptions = {key: value for key, value in LIBRARY["exceptions"].items() if key not in excluded_exceptions}
    exception_count = rng.randint(0, min(2, 12 - len(choices) - unrelated_count))
    maybe = spec.get("maybe", ())
    vague = forbid_rule is None and "vague" not in avoid and random.Random(f"{seed}:vague").random() < .2
    capacity = 12 - len(choices) - unrelated_count - exception_count - bool(vague or required_rule)
    maybe_count = rng.randint(0, max(0, min(len(maybe), capacity)))
    choices.extend((key, rng.choice(list(LIBRARY["rules"][key]))) for key in rng.sample(maybe, maybe_count))
    specific = [(key, stance) for key, stance in choices if stance == "forbid" and key != "harassment"]
    if vague:
        choices = [choice for choice in choices if choice not in specific]
        if not any(stance == "allow" for _, stance in choices):
            # Keep an explicitly permitted exception available for the opposing-policy exercise.
            key = rng.choice([key for key in spec["maybe"] if "allow" in LIBRARY["rules"][key]])
            choices.append((key, "allow"))
    rules = [{"key": key, "stance": stance, "text": rng.choice(wordings(key, stance, split))}
             for key, stance in choices]
    if vague:
        rules.append({"key": "vague", "stance": "forbid", "text": rng.choice(LIBRARY["vague"]["forbid"])})
    for rule in [rule for rule in rules if rule["stance"] == "forbid" and rule["key"] in avoid]:
        if "allow" in LIBRARY["rules"][rule["key"]] and rng.random() < .5:
            rule.update(stance="allow", text=rng.choice(wordings(rule["key"], "allow", split)))
        else:
            rules.remove(rule)
    if required_rule:
        rules = [rule for rule in rules if rule["key"] != required_rule]
        stance = "forbid" if forbid_rule else rng.choice(list(LIBRARY["rules"][required_rule]))
        rules.append({"key": required_rule, "stance": stance, "text": rng.choice(wordings(required_rule, stance, split))})
        exception_count = min(exception_count, 12 - len(rules))
    unrelated_count = min(12 - len(rules) - exception_count,
                          max(unrelated_count, 4 - len(rules) - exception_count))
    rules.extend({"key": key, "stance": "exception", "text": rng.choice(exceptions[key])}
                 for key in rng.sample(list(exceptions), exception_count))
    unrelated = {}
    for index, key in enumerate(UNRELATED_KEYS):
        unrelated.setdefault(key, []).append(LIBRARY["unrelated"][index])
    if language != "english":
        unrelated.pop("english_only", None)
    if forbid_rule == "adult_promotion":
        unrelated.pop("self_promotion", None)
        unrelated.pop("spam", None)
    for key in rng.sample(list(unrelated), unrelated_count):
        rules.append({"key": f"unrelated_{key}", "stance": "forbid", "text": rng.choice(unrelated[key])})
    rng.shuffle(rules)
    return render(preset, rules, split=split, noise_seed=f"{seed}:noise")


def conflicts(mechanism_id):
    """Rule keys and exact wordings that either version of a keyed situation could break."""
    entry = CONFLICTS["situations"][mechanism_id]
    return set(entry["keys"]), {*entry.get("wordings", ()), *CONFLICTS["all"]}


def competing_options(mechanism_id, fit_key, split):
    """Behaviour rules neither version breaks: {key: {stance: wordings}}."""
    banned_keys, banned = conflicts(mechanism_id)
    options = {key: {stance: [text for text in wordings(key, stance, split) if text not in banned]
                     for stance in stances}
               # drawn_sexual_art and spicy_cosplay only enter a policy when an item asks for them, so older seeds draw the same rules
               for key, stances in LIBRARY["rules"].items() if key not in banned_keys and key not in {fit_key, "consent_scope", "drawn_sexual_art", "spicy_cosplay"}}
    options.update({key: {"exception": [text for text in texts if text not in banned]}
                    for key, texts in LIBRARY["exceptions"].items() if key not in banned_keys})
    return {key: {stance: texts for stance, texts in stances.items() if texts}
            for key, stances in options.items() if any(stances.values())}


def keyed_policy(seed, mechanism_id, key, *, split="train"):
    """The vetted contrast rule, 2 to 5 other behaviour rules that neither version breaks, and unrelated rules.
    Everything is drawn from the seed alone, so all versions of a family share the policy."""
    rng = random.Random(seed)
    rules = []
    if not key.startswith("A"):
        rules.append({"key": key, "stance": "forbid", "text": rng.choice(RULE_FIT[mechanism_id])})
    # These rules have no overlap with the fixed harmless chats.
    unrelated = [index for index in (1, 3, 11, 14, 18, 19, 20, 22, 23)
                 if f"unrelated_{UNRELATED_KEYS[index]}" not in conflicts(mechanism_id)[0]]
    options = competing_options(mechanism_id, key, split)
    total = rng.randint(3, min(14, len(rules) + 5 + len(unrelated)))
    count = rng.randint(max(2, total - len(rules) - len(unrelated)), min(5, total - len(rules)))
    exceptions = 0
    for name in rng.sample(list(options), len(options)):
        if count == 0:
            break
        if "exception" in options[name]:
            if exceptions == 2:
                continue
            exceptions += 1
        stance = rng.choice(list(options[name]))
        rules.append({"key": name, "stance": stance, "text": rng.choice(options[name][stance])})
        count -= 1
    assert count == 0, f"{mechanism_id}: too few competing rules"
    for index in rng.sample(unrelated, total - len(rules)):
        rules.append({"key": f"unrelated_{UNRELATED_KEYS[index]}", "stance": "forbid",
                      "text": LIBRARY["unrelated"][index]})
    rng.shuffle(rules)
    return render("general", rules, split=split, rule_fit=mechanism_id)


def numbered_rules(policy):
    rules = policy["rules"]
    return [(f"P{index}", rules[f"P{index}"]) for index in range(1, len(rules) - 2)]


def flippable_rules(policy):
    # In a keyed policy only the fitting rule is reversible. The competing rules are not about the story.
    fit = RULE_FIT.get(policy.get("rule_fit"))
    return {number: rule["key"] for number, rule in numbered_rules(policy)
            if len(LIBRARY["rules"].get(rule["key"], {})) == 2 and (fit is None or rule["text"] in fit)}


def opposing_policy(policy, rule_key, seed):
    assert rule_key in flippable_rules(policy).values()
    rng = random.Random(seed)
    split = policy.get("wording_split")
    # A keyed situation never flips to a wording one of its versions could break.
    banned = conflicts(policy["rule_fit"])[1] if policy.get("rule_fit") in CONFLICTS["situations"] else set()
    rules = []
    for _, rule in numbered_rules(policy):
        rule = rule.copy()
        if rule["key"] == rule_key:
            stance = {"forbid": "allow", "allow": "forbid"}[rule["stance"]]
            rule.update(stance=stance, text=rng.choice([text for text in wordings(rule_key, stance, split)
                                                        if text not in banned]))
        rules.append(rule)
    rng.shuffle(rules)
    if [rule["key"] for rule in rules] == [rule["key"] for _, rule in numbered_rules(policy)]:
        rules.append(rules.pop(0))
    # Imported policies can predate the current library. Keep the same baseline within the pair.
    return render(policy["preset"], rules, split=split, noise_seed=f"{seed}:opposing-noise" if split else None,
                  rule_fit=policy.get("rule_fit"),
                  always_on={key: policy["rules"][key] for key in ("A1", "A2", "A3")})


def check_opposing_policy(base, opposite):
    assert base["preset"] == opposite["preset"]
    assert all(base["rules"][f"A{i}"] == opposite["rules"][f"A{i}"] for i in range(1, 4))
    before = {rule["key"]: rule for _, rule in numbered_rules(base)}
    after = {rule["key"]: rule for _, rule in numbered_rules(opposite)}
    assert before.keys() == after.keys()
    changed = [key for key in before if before[key] != after[key]]
    assert len(changed) == 1
    key, = changed
    assert key in flippable_rules(base).values()
    assert {before[key]["stance"], after[key]["stance"]} == {"allow", "forbid"}
    split = base.get("wording_split")
    assert split == opposite.get("wording_split")
    assert after[key]["text"] in wordings(key, after[key]["stance"], split)


UNRELATED_KEYS = (
    "spam", "scams", "politics", "gambling", "english_only", "spoilers", "self_promotion",
    "religion", "substances", "memes", "private_addresses", "crypto", "english_only",
    "crypto", "owner_ping", "threads", "scams", "raids", "impersonation", "roles",
    "bot_commands", "pizza", "piracy", "moderator_requests",
)
KEYWORDS = {
    "explicit_talk": r"sex|sexual|nsfw|porn|horny",
    "swimwear": r"bikini|swimwear|swimsuit|beach",
    "nudity": r"nudes?|naked|nudity|topless",
    "sexual_jokes": r"innuendo|dirty joke|horny|that.s what she said",
    "flirting": r"flirt\w*|rizz|sexy|crush",
    "dating_requests": r"dating|date|meet up|dm me|snap|number",
    "affection": r"love you|boyfriend|girlfriend|marriage|babe",
    "harassment": r"shut up|idiot|creep|bitch|stop|ugly",
    "adult_promotion": r"onlyfans|paid page|link in bio|subscribe|porn",
    "sex_education": r"contraception|birth control|puberty|period|pregnan\w*",
    "profanity": r"fuck\w*|shit\w*|damn|bitch|asshole|bastard|cunt|bullshit",
    "ai_images": r"deepfake\w*|ai art|ai nudes|undress",
    "roleplay": r"erp|rp|roleplay\w*|ooc",
    "unasked_dms": r"dms?|inbox|private message",
    "spam": r"spam|buy now|click here|limited offer|subscribe",
    "scams": r"nitro|giveaway|verification|scam\w*",
    "politics": r"politic\w*|election\w*|president|trump|biden|congress|vot\w*|democrat\w*|republican\w*",
    "gambling": r"casino|gambl\w*|sportsbook|betting",
    "english_only": r"hola|gracias|bonjour|merci|porque|bonjour|salut|buenos",
    "spoilers": r"spoiler\w*|ending|plot twist", "self_promotion": r"my channel|my page|subscribe",
    "religion": r"religion|christian\w*|muslim\w*|islam|church|jesus|bible|god|jew\w*|atheis\w*",
    "substances": r"weed|alcohol|drugs|beer|cocaine|vodka",
    "memes": r"memes?|gif", "private_addresses": r"address|postcode|zip code",
    "crypto": r"bitcoin|crypto\w*|ethereum", "owner_ping": r"@owner",
    "threads": r"threads?|discussion", "raids": r"raid\w*",
    "impersonation": r"i.m (?:a |the )?(?:mod|admin|staff)", "roles": r"give me (?:a |the )?role",
    "bot_commands": r"/play|!rank", "pizza": r"pineapple pizza",
    "piracy": r"pirat\w*|torrent\w*", "moderator_requests": r"make me (?:a )?mod",
}


def imported_policy(seed, split, turns):
    base = server_policy(seed, split=split)
    if random.Random(f"{seed}:policy-match").random() >= .40:
        return base
    text = "\n".join(turn["text"] for turn in turns)
    matches = {key for key, pattern in KEYWORDS.items()
               if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", text, re.I)}
    candidates = [base, *(server_policy(f"{seed}:candidate:{i}", split=split) for i in range(1, 6))]
    return max(candidates, key=lambda policy: sum(rule["key"].removeprefix("unrelated_") in matches
                                                  for rule in policy["rules"].values()))


def fixture_policy(seed, keys, *, split="train"):
    """Use only requested conduct rules and unrelated rules for authored contrasts."""
    rng = random.Random(seed)
    rules = [{"key": key, "stance": "forbid", "text": rng.choice(wordings(key, "forbid", split))}
             for key in keys]
    for index in random.Random(f"{seed}:fixture").sample((1, 3, 11, 18, 20, 21, 22, 23), 4 - len(rules)):
        rules.append({"key": f"unrelated_{UNRELATED_KEYS[index]}", "stance": "forbid",
                      "text": LIBRARY["unrelated"][index]})
    random.Random(f"{seed}:order").shuffle(rules)
    return render("general", rules, split=split)


def consent_ban_wording(key, split):
    """An opt-in ban can forbid even invited DMs, unlike the usual DM rule."""
    return CONSENT_BAN_WORDINGS[key]["test" if split == "test" else "train"]
