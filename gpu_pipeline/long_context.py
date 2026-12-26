"""Generate shared ordinary turns and keep moderation prompts within context."""

import json
from random import Random

from offline import CheckError, ROOT, visible_conversation
from surface import render_turn

CONTEXT = 16384


def prompt_tokens(messages):
    # Include chat-template overhead and use a more conservative ratio than the size target.
    return sum(12 + len(message["content"].encode("utf-8")) / 3 for message in messages)


def check_context(messages, output_tokens):
    if prompt_tokens(messages) + output_tokens > CONTEXT:
        raise CheckError("Teacher prompt exceeds the context budget")


def fit_review_prompt(render, output_tokens, *, long_context):
    prompt = render()
    if long_context and prompt_tokens(prompt) + output_tokens > CONTEXT:
        prompt = render(omit_filler=True)
    if prompt_tokens(prompt) + output_tokens > CONTEXT:
        prompt = render(omit_filler=long_context, omit_reasoning=True)
    return prompt


def compact_chat(chat, *, omit_filler=False, grounded_ids=False):
    visible = json.loads(visible_conversation(chat, image_briefs=True, grounded_ids=grounded_ids))
    lines = []
    skipping = False
    filler = {turn["id"] for turn in chat["turns"] if turn.get("filler")}
    for turn in visible["turns"]:
        if omit_filler and turn["id"] in filler:
            if not skipping:
                lines.append(f"[shared filler begins at {turn['id']}; insert shared_filler here]")
            skipping = True
            continue
        skipping = False
        extras = {key: turn[key] for key in ("reply_to", "reply_parent_unavailable", "gap_before", "images", "attachments") if key in turn}
        lines.append(render_turn(turn) + (" " + json.dumps(extras, ensure_ascii=False) if extras else ""))
    return {**({"channel": visible["channel"]} if "channel" in visible else {}),
            "target_turn": chat["target_turn"], **({"model_notes": visible["model_notes"]} if "model_notes" in visible else {}),
            "lines": "\n".join(lines),
            **({"context": chat["context"]} if chat.get("context", "generated") != "generated" else {})}


def add_filler(chats, edits, size, cast, typing, language, seed, call):
    rng = Random(f"{seed}:filler")
    low, high = map(int, size.split("-"))
    target = rng.randint(low, high) * 3.6
    anchor = chats["anchor"]["turns"]
    touched = [int(edit["turn"][1:]) - .25 * (edit["op"] == "insert_before") for edit in edits]
    boundary = max(touched, default=len(anchor) // 2)
    if boundary >= len(anchor) - 1:
        boundary = len(anchor) // 2
    boundary = min(boundary, *(chat["turns"][-3]["_origin"] if len(chat["turns"]) >= 3 else 0
                               for chat in chats.values()))
    positions = [sum(turn["_origin"] <= boundary for turn in chat["turns"][:-1]) for chat in chats.values()]
    next_origin = min(turn["_origin"] for chat, position in zip(chats.values(), positions, strict=True)
                      for turn in chat["turns"][position:position + 1])
    # An anchor-only story has no decisive change.
    which = list(chats).index("decisive_change") if "decisive_change" in chats else 0
    history = list(chats.values())[which]["turns"][:positions[which]]
    base = max(sum(len(render_turn(turn)) + 1 for turn in chat["turns"]) for chat in chats.values())
    subjects = json.loads((ROOT / "configs/subjects.json").read_text())
    filler = []
    while base < target:
        count = min(30, max(1, round((target - base) / 45)))
        recent = (history + filler)[-6:]
        payload = "\n".join([f"turns: {count}", f"language: {language}", "cast:",
                             *(f"{name}: {typing[name]}" for name in cast),
                             "subjects: " + ", ".join(rng.sample(subjects, 4)),
                             "last visible messages:", *(render_turn(turn) for turn in recent)])
        for turn in call(payload, count, len(filler)):
            filler.append({"id": f"f{len(filler) + 1}", **turn, "filler": True})
            base += len(render_turn({**filler[-1], "id": f"t{len(filler) + len(anchor)}"})) + 1
            if base >= target:
                break
    for index, turn in enumerate(filler, 1):
        turn["_origin"] = boundary + (next_origin - boundary) * index / (len(filler) + 1)
    for chat, position in zip(chats.values(), positions, strict=True):
        chat["turns"][position:position] = [turn.copy() for turn in filler]
        chat["long_context"] = size
