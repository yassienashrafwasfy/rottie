# Rounds: scripts of finished waves

Each script here made or checked one round of chats. They are kept as a record of how the dataset was made, and as examples for a new round. They are not a pipeline you can run from start to end. For that, use the steps in [crew/](../README.md).

| Folder | What the rounds are about |
|---|---|
| `text/` | Text chats: harmless chats with alarming words and harmful ones that sound friendly, hate, harassment, self-harm, `review` cases, long chats, and rechecks of rules A5 and A6 |
| `rules/` | The same chat under other server rules, rules in the style of real servers, and penalties set by the admin |
| `scams/` | Scams in text and in screenshots |
| `pictures/` | Chats about memes, manga, anime, visual novels, selfies, costumes and medical pictures, and the search for those pictures |
| `attacks/` | Messages that try to trick the bot, hidden words, and orders inside pictures |
| `omicae/` | Chats built on real conversations from Discord-OpenMicae. `source.py` downloads and picks them. The newest round has customers and sellers (`cu/`), message events such as edits, polls and forwards (`ev/`), `review` cases (`rv/`) and GIFs (`rs/`). `x3/` runs all of them |

## What is missing

No data is in this repository, so most scripts stop at the first missing file on a fresh clone. They read and write the data folder: `run/` or `$ROTTIE_DATA` (see `crew/paths.py`).

Some scripts also import modules that are not published, because they hold private test plans or lists of sensitive cases. These do not run without them:

| Script | Missing module |
|---|---|
| `attacks/gen_evade.py`, `gen_meme.py`, `gen_pictext.py` | `pic_texts` |
| `attacks/gen_permit.py` | `permit_scenes` |
| `attacks/gen_words.py` | `selfharm_chats` |
| `attacks/tricks.py` | `trick_lines` |
| `pictures/selfie2_prune.py`, `selfie2_slots.py` | `selfie2_looked` |
| `scams/scp_round.py`, `scp2_round.py` | `scp_plan`, `scp2_plan` |

There are no tests for this folder. The linter allows unused and undefined names here, because some scripts load each other's code with `exec`.
