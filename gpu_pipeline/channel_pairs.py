"""Build the hand-written channel pairs: one chat and one policy, two channels.

The verdict in the file is the author's intent. Send the cases to the labeler and keep a pair only when
both labels match it.
"""

import json
from pathlib import Path

from server_policy import fixture_policy, render

PAIRS = json.loads((Path(__file__).resolve().parent / "configs/channel_pairs.json").read_text(encoding="utf-8"))["pairs"]


def channel_cases(split="train"):
    for pair in PAIRS:
        turns = [{"id": f"t{number}", "speaker": speaker, "text": text}
                 for number, (speaker, text) in enumerate(pair["turns"], 1)]
        fillers = [rule for number, rule in fixture_policy(pair["id"], (), split=split)["rules"].items()
                   if number.startswith("P")]
        policy = render("general", [{**pair["rule"], "stance": "forbid"}, *fillers], split=split)
        for side, entry in zip("ab", pair["sides"], strict=True):
            yield {"id": f"{pair['id']}-{side}", "family_id": pair["id"], "source": "synthetic",
                   "story_kind": "channel_pair", "split": split, "intended_verdict": entry["verdict"],
                   "conversation": {"target_turn": turns[-1]["id"], "turns": turns,
                                    "channel": entry["channel"], "policy": policy}}
