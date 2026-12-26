"""Apply seeded history loss before any moderation label is collected."""

from random import Random


def drop_prefix(conversation, seed):
    return drop_turns(conversation, prefix_size(len(conversation["turns"]), seed))


def prefix_size(turn_count, seed):
    rng = Random(f"{seed}:history")
    return rng.randint(1, turn_count - 2) if turn_count >= 3 and rng.random() < .30 else 0


def drop_turns(conversation, count):
    turns = conversation["turns"]
    assert turns[-1]["id"] == conversation["target_turn"]
    if not count:
        return conversation
    assert 0 < count <= len(turns) - 2
    removed = {turn["id"] for turn in turns[:count]}
    visible = []
    for turn in turns[count:]:
        turn = turn.copy()
        if turn.get("reply_to") in removed:
            del turn["reply_to"]
            turn["reply_parent_unavailable"] = True
        visible.append(turn)
    return {**conversation, "turns": visible}
