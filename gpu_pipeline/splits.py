"""Assign connected groups of cases to reproducible dataset splits."""

import json
import unicodedata
from hashlib import sha256

from offline import prefix_cases, visible_conversation


def template_key(serialized):
    """Normalize style edits while preserving turn order and speaker relations."""
    conversation = json.loads(serialized)
    turns = conversation["turns"]
    speakers = {}
    positions = {turn["id"]: index for index, turn in enumerate(turns)}
    signature = []
    for turn in turns:
        speaker = speakers.setdefault(turn["speaker"], len(speakers))
        text = unicodedata.normalize("NFKC", turn["text"]).casefold()
        normalized = "".join(
            " " if unicodedata.category(char).startswith("P") else char for char in text
        )
        signature.append((
            speaker, " ".join(normalized.split()), positions.get(turn.get("reply_to")),
            turn.get("reply_parent_unavailable", False), len(turn.get("attachments", [])),
        ))
    return tuple(signature)


def assign_splits(cases, seed, *, fixed=None):
    parents = {}
    owners = {}
    case_ids = set()
    case_families = {}
    declared = {}

    def root(family):
        while parents[family] != family:
            parents[family] = parents[parents[family]]
            family = parents[family]
        return family

    for case in cases:
        case_id, family = case["id"], case["family_id"]
        if case_id in case_ids:
            raise ValueError(f"Duplicate case ID: {case_id}")
        case_ids.add(case_id)
        case_families[case_id] = family
        parents.setdefault(family, family)
        if "split" in case:
            assert declared.setdefault(family, case["split"]) == case["split"]
        conversation = case["conversation"]
        keys = []
        for label in (case, *prefix_cases(case)):
            visible = visible_conversation(label["conversation"])
            keys.extend((("visible", visible), ("template", template_key(visible))))
        keys.extend(("asset", key) for key in case.get("shared_asset_keys", []))
        keys.extend(("cluster", key) for key in case.get("near_duplicate_clusters", []))
        for turn in conversation["turns"]:
            keys.extend(("slot", key) for key in turn.get("attachment_ids", []))
            keys.extend(("slot", slot["slot_id"]) for slot in turn.get("images", []))
        for key in keys:
            previous = owners.setdefault(key, family)
            left, right = sorted((root(family), root(previous)))
            parents[right] = left

    anchored = {}
    for family, assigned in [*declared.items(), *(fixed or {}).items()]:
        component = root(family)
        if anchored.setdefault(component, assigned) != assigned:
            raise ValueError("A connected group spans different sealed splits")

    return {case_id: anchored.get(root(family), seeded_split(root(family), seed))
            for case_id, family in case_families.items()}


def seeded_split(family, seed):
    digest = sha256(f"{seed}:{family}".encode()).digest()
    position = int.from_bytes(digest[:8], "big") % 100
    if position < 80:
        return "train"
    if position < 90:
        return "development"
    return "test"
