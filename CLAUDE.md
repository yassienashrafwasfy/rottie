# CLAUDE.md

Rottie makes training data for a small Discord/Telegram moderation model. The model reads the server rules and recent chat, then judges the last message as `allow`, `flag` or `review`. There is no trained model yet, only the data code.

Read these instead of guessing: [README.md](README.md) (overview, checks), [CONTRIBUTING.md](CONTRIBUTING.md) (setup, adding a topic, data and PR rules), [docs/PIPELINE.md](docs/PIPELINE.md) (GPU pipeline), [crew/README.md](crew/README.md) (current pipeline, step by step).

## Commands

Needs Linux (several modules import `fcntl`) and Python 3.12 or later. Run everything from the repository root.

```sh
pip install -r requirements-test.txt -r requirements-ci.txt
PYTHONPATH=tests:. python -m pytest -q tests/test_x.py    # one file, the quick loop
python -m pytest -q crew                                  # separate run
python -m pytest -q image_sources                         # separate run
tox                                                       # 3.12, 3.14, shell tests, lint
tox -e lint                                               # ruff, shellcheck, actionlint
python ci/check_repo.py                                   # private files, paths, emails, secrets, JSON
```

- Never put `tests/`, `crew/` and `image_sources/` in one pytest call. Each imports its own modules by bare name.
- `tox -e 3.14 -- tests/test_x.py` still runs all of `crew/` and `image_sources/` afterwards. If `tests/` fails, tox stops before them.
- Do not run two copies of `tests/` or the shell tests at once on one machine. They use fixed ports (from 18690, and 18790) and look for running processes by name.
- Keep the virtual environment outside the repository. `bundle_project.sh` packs a `.venv` found inside it, which breaks the launcher tests (`test_bundle_e2e.py`, `test_speed_bench.py`, `test_single_l4.sh`, `test_writer_tune_l4.sh`), and `bandit -r .` scans it.
- Without private data, 4 tests in `tests/test_quality_milestone.py` and 8 in `crew/test_row_v2.py` skip. Other skips or failures are worth a look.
- Ruff only lints. There is no formatter, so do not reformat files.

## Architecture

Two pipelines share code:

- **`crew/` is the current one.** Code plans slots (`make_slots.py`), Claude Haiku writes the chats, code checks them (`check_crew.py`), Claude Sonnet reviews blind (`review.py`), and `export_crew.py` keeps only chats where plan and reviewer agree. The reviewer must never see the slots or the intended verdict. Run `make_slots.py` only once per wave name.
- **The top-level `*.py` files, `l4/`, `prompts/` and `schemas/` are the older GPU pipeline**, which runs open models on Colab. `plan_pilot.py` plans, `generate_pilot.py` and `labeling.py` write and label, `offline.py` validates and exports.

`crew/` imports these top-level modules, so a change to one affects both pipelines and needs both `tests/` and `crew/` run: `plan_pilot`, `server_policy`, `surface`, `attacks`, `compaction`, `long_assembler`, `assessment_v3`, `image_story`, `locked_test_guard`. Both also read `configs/`.

`image_sources/` finds, checks and labels photos. `crew/paths.py` sets where private data lives: `$ROTTIE_DATA`, or `run/` by default.

## Embedded notebooks

Both notebooks carry a zip of the top-level Python files, `configs/`, `prompts/`, `schemas/`, `tests/fixtures/`, `DATASET_CARD.md` and some `l4/` and shell files. The exact list is in `refresh_notebook.py`. `crew/` and `image_sources/` are not in it.

After changing, adding or removing an embedded file, run both, or the notebook tests fail:

```sh
python refresh_notebook.py
python refresh_notebook.py --g4
```

Never edit the embedded block by hand. The diff is several MB, so commit it on its own.

## Rules

- **Never commit** anything from `run/`, `drafts/`, `data_test/` or `data_gold/`, or any secret. Do not get around `.gitignore` or the hooks (`git add -f`, `--no-verify`).
- **Locked test sets:** never open them, tune on them or use them to decide what to write. Never weaken `locked_test_guard.py`, remove hashes from `configs/locked_test_hashes.sha256` or add a bypass. If the guard blocks an export, change the training text.
- **Never write or collect text that sexualizes minors.** Child-safety cases hold only non-sexual warning signs and harmless lookalikes.
- **No real user messages or personal data.** Invent every chat.
- **No paid GPU runs** (Colab, cloud) without the maintainer's agreement. Test code that calls models on the fakes in `tests/` first.
- **Commits** need a GitHub noreply email. `ci/check_repo.py` checks every commit in the local repository and also fails on home paths and personal emails in files, including untracked ones.
- **`main`** takes changes only through a reviewed pull request, merged with "Squash and merge". One topic per pull request.
