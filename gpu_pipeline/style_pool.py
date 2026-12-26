"""Keep screened style references in memory on the generation VM."""

from random import Random

FALSE_ALARM_FILE = "false_alarm_private.jsonl"
# Every chat the two samples are drawn from. normalize_real.py keeps the training chat stream away from them.
RESERVED_FILE = "reserved_chats_private.jsonl"


class StylePool:
    def __init__(self, chats):
        from l4.writer_tune import words

        assert len(chats) == 200
        assert len({len(chat) for chat in chats}) >= 3
        self.chats = chats
        self.phrases = set()
        for chat in chats:
            tokens = words(turn["text"] for turn in chat)
            self.phrases.update(tuple(tokens[index:index + 8]) for index in range(len(tokens) - 7))

    def sample(self, family_id, seed):
        return Random(f"{family_id}:{seed}:style").sample(self.chats, 3)

    def copied(self, turns):
        from l4.writer_tune import words

        tokens = words(turn["text"] for turn in turns)
        return any(tuple(tokens[index:index + 8]) in self.phrases
                   for index in range(len(tokens) - 7))


def select_chats(load, private_directory):
    from real_sources import digest, write_jsonl

    chats = load(count=5000, spread=1)
    assert len(chats) == len({digest(chat) for chat in chats}) == 5000
    styles = chats[24::25]
    eligible = [chat for index, chat in enumerate(chats, 1) if index % 25]
    held_out = Random("discord:false-alarm:v1").sample(eligible, 2000)
    private_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_jsonl(private_directory / FALSE_ALARM_FILE,
                ({"id": digest(chat), "turns": chat} for chat in held_out))
    write_jsonl(private_directory / RESERVED_FILE, ({"turns": chat} for chat in chats))
    return StylePool(styles)


def load_style_pool(private_directory):
    from functools import partial

    from langid import classify

    from l4.writer_tune import style_chats
    from source_rules import blocked

    return select_chats(partial(style_chats, blocked, lambda text: classify(text)[0] == "en"),
                        private_directory)
