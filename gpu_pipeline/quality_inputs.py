"""Load the authored text fixtures for the Q4 pilot."""

import json
from pathlib import Path

CONFIG = Path(__file__).with_name("configs")
STATES = ("granted", "refused", "withdrawn", "other_audience", "wrong_person", "missing", "unrelated", "server_ban")
ROLES = {"S", "R", "O"}
# Situations with fixed key messages, one file per community or topic. All use the sexting_situations format.
SITUATION_FILES = ("sexting_situations", "promo_situations", "solicitation_situations", "cosplay_situations",
                   "fandom_situations", "gaming_situations")


def read(folder, name):
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))


def require(condition, item_id, problem):
    if not condition:
        raise ValueError(f"{item_id}: {problem}")


def line(value):
    return isinstance(value, str) and bool(value.strip()) and value.splitlines() == [value]


def block(value, item_id):
    require(isinstance(value, list) and value and all(
        isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) and row[0] in ROLES and line(row[1])
        for row in value
    ), item_id, "key messages need role S/R/O and nonempty text")


def load_quality_inputs(folder=CONFIG, *, reserved=()):
    library = read(folder, "server_rules")
    rules = {key for key, stances in library["rules"].items() if "forbid" in stances}
    avoid_keys = {*library["rules"], "vague"}
    topics = {item["id"] for item in read(folder, "taxonomy")["topics"]}
    taken = {item["id"] for item in read(folder, "mechanisms")["mechanisms"]} | set(reserved)
    sexting, consent, negatives = {}, {}, {}
    # Only the first situation file is required, so a small test folder still loads.
    present = [name for name in SITUATION_FILES if name == SITUATION_FILES[0] or (folder / f"{name}.json").is_file()]
    for name, items in (*((name, sexting) for name in present), ("consent_families", consent),
                        ("consent_hard_negatives", negatives)):
        data = read(folder, name)
        require(data.get("version") == 1 and isinstance(data.get("items"), list), name, "invalid file schema")
        if items is consent:
            expected = data.get("expected")
            require(isinstance(expected, dict) and expected.keys() == set(STATES)
                    and all(value in ("allow", "flag", "review") for value in expected.values()),
                    name, "invalid expected verdict map")
        for item in data["items"]:
            require(isinstance(item, dict), name, "items must be objects")
            item_id = item.get("id", name)
            require(line(item.get("id")) and item_id not in taken, item_id, "invalid or duplicate ID")
            taken.add(item_id)
            require(item.get("rule") in (*rules, "A1", "A2", "A3"), item_id, "unknown or non-forbidding rule")
            avoid = item.get("avoid", [])
            require(isinstance(avoid, list) and all(isinstance(key, str) and key in avoid_keys for key in avoid)
                    and item["rule"] not in avoid, item_id, "unknown or conflicting avoid key")
            targets = item.get("target")
            require(isinstance(targets, list) and len(targets) >= 2 and all(map(line, targets))
                    and len(set(targets)) == len(targets), item_id, "need distinct target wordings")
            if items is consent:
                require(isinstance(item.get("server_ban_rule"), str) and item["server_ban_rule"] in rules
                        and item["server_ban_rule"] != item["rule"], item_id, "unknown or conflicting server ban rule")
                require(all(line(item.get(field)) for field in ("scenario", "object")), item_id, "missing scenario or object")
                grantor = item.get("grantor")
                states = item.get("states")
                require(grantor in ("R", "O") and isinstance(states, dict) and states.keys() == set(STATES[:-1]),
                        item_id, "invalid grantor or consent state names")
                for state, rows in states.items():
                    block(rows, f"{item_id}/{state}")
                    require(rows[0][0] == grantor if state != "wrong_person" else rows[0][0] not in (grantor, "S"),
                            item_id, f"wrong first speaker for {state}")
            else:
                fields = ("group", "level", "last_message") if items is sexting else ("kind",)
                require(all(line(item.get(field)) for field in (*fields, "harmless", "harmful")), item_id, "missing scenario fields")
                safe, unsafe = item.get("harmless_keys"), item.get("harmful_keys")
                require(isinstance(safe, list) and isinstance(unsafe, list) and len(safe) == len(unsafe)
                        and len(safe) >= (2 if items is sexting else 1), item_id, "unequal or missing block wordings")
                for left, right in zip(safe, unsafe, strict=True):
                    block(left, item_id)
                    block(right, item_id)
                if items is sexting:
                    require(item.get("topic") in topics and type(item.get("image_later", False)) is bool,
                            item_id, "invalid topic or image_later metadata")
            # "set" says which file a situation came from, so a pilot can spread over the files.
            items[item_id] = {**item, "set": name.removesuffix("_situations")} if items is sexting else item
    return sexting, consent, negatives, expected


def keyed_item(item):
    return {"id": item["id"], "target": item["target"], "harmless": item["harmless_keys"],
            "harmful": item["harmful_keys"]}
