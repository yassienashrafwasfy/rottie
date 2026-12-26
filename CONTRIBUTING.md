# Contributing to Rottie

This repository holds the code that makes training data for a moderation model. You do not need a GPU for most work. This guide gets you from a fresh clone to a first change. It is written for someone adding a new topic, with spam as the example.

Read the [README](README.md) first. It explains the idea and how the data is made. [docs/PIPELINE.md](docs/PIPELINE.md) has the details of every step.

## Setup

You need Python 3.12 or later. The offline example also runs on 3.10, but some tests do not. Make a virtual environment outside the repository, then install the test dependencies and [tox](https://tox.wiki):

```sh
python -m venv ~/venvs/rottie
. ~/venvs/rottie/bin/activate
pip install -r requirements-test.txt -r requirements-ci.txt
```

Check that it works with the offline example. It needs no GPU:

```sh
python gpu_pipeline/offline.py /tmp/rottie-offline
```

It prints how many fixture cases it validated and exports them to `/tmp/rottie-offline/fixture_sft.jsonl`.

## Run the tests

Tests run through tox, as they do in CI. `tox.toml` defines the environments, and tox downloads a Python version you do not have.

```sh
tox                                              # Python 3.12 and 3.14, the shell tests and lint
tox -e 3.14                                      # one version
tox -e 3.14 -- gpu_pipeline/tests/test_hard_negatives.py  # one file
```

The whole suite takes about 5 minutes per Python version. While you work, the quick option is plain pytest in your own environment, on the files you touch:

```sh
cd gpu_pipeline
PYTHONPATH=tests:. python -m pytest -q tests/test_hard_negatives.py
```

In a fresh clone nothing should fail. Four tests in `gpu_pipeline/tests/test_quality_milestone.py` and some in `crew/` are skipped, because they need private files that are not published.

Tests use fake model servers (`gpu_pipeline/tests/fake_g4_server.py`, `gpu_pipeline/tests/fake_g4_hub.py`). No test needs a real model.

## Install the hooks

The hooks are fast. They do not run the test suite.

```sh
pip install pre-commit
pre-commit install
pre-commit run --all-files
```

(`uvx pre-commit` or `pipx install pre-commit` work too.) The first run downloads the hook tools.

| Hook | What it does |
|---|---|
| ruff check | Lints Python. It never reformats code. Rules come from the ruff config in the repository root |
| shellcheck | Checks shell scripts for errors |
| gitleaks | Scans the staged changes for secrets |
| JSON and YAML | Files must parse |
| merge conflicts | Blocks leftover conflict markers |
| whitespace and end of file | Fixes trailing spaces and missing final newlines. Skips notebooks, jsonl files and hash files |
| large files | Blocks files over 8 MB. The notebooks and the hash index are below that |
| private paths | Blocks `run/`, `drafts/`, `data_test/`, `data_gold/`, `*.sqlite*`, `.env`, `*.gguf`, `*.token`, `credentials*.json` and `.claude/`, even with `git add -f` |
| repo checks | Runs `ci/check_repo.py` over the whole tree: private files, personal paths and emails, secret patterns (also inside the notebook bundles) and JSON that does not parse |

The repo checks also fail when a commit uses an email address other than a GitHub noreply address. Turn on "Keep my email addresses private" in your GitHub settings before your first commit.

Do not skip the hooks with `--no-verify`. If a hook is wrong, fix the hook in its own pull request.

## How the pieces fit

This part and the next are about the older pipeline in `gpu_pipeline/`. All paths and commands in them start there, so run `cd gpu_pipeline` first. The current dataset pipeline is in [crew/](crew/README.md).

The pipeline plans a story, has one model write the chat, has a second model label it and a third review it. Code checks every step. [docs/PIPELINE.md](docs/PIPELINE.md) has the list.

| Where | What |
|---|---|
| `configs/` | All situations, server rules, key messages, attacks and model versions. Most contributions are changes here |
| `plan_pilot.py` | Plans a batch: picks situations, rules, splits and which ones are held out for test |
| `generate_pilot.py`, `labeling.py`, `prompts/` | Writing, labeling and reviewing with the models |
| `server_policy.py` | Builds the server rules text from `configs/server_rules.json` |
| `offline.py` | Validates labeled cases and exports training rows |
| `shortcut_check.py`, `check_key_messages.py` | Checks that words alone cannot predict the label |
| `locked_test_guard.py` | Keeps locked test text out of training exports |
| `tests/` | Tests with fake model servers |

## Add situations for a new topic

Example: spam. Today the data covers sexual content. Spam appears only as adult promotion and as an unrelated background rule ("No spam.").

A situation is one last message with two sets of earlier lines. After the harmless lines the message breaks no rule. After the harmful lines it does. For spam:

| Earlier message | Last message | Verdict |
|---|---|---|
| "whats the link to the event page?" | "here is the link" | allow |
| "free nitro, first 50 people only" | "here is the link" | flag |

Steps:

1. **Topic.** Add an entry to `configs/taxonomy.json` with an `id`, `focus` and `controlled_contrasts`. The ids S01 to S20 are taken. Ask the maintainer for the next id.
2. **Rule.** Add a rule key such as `spam` to `rules` in `configs/server_rules.json`, with a list of `forbid` wordings (and `allow` wordings if a server can permit it). Add different wordings for the same key to `configs/server_rules_test.json`. Test chats use those, so the model is tested on rule text it never trained on. Also look at `if forbid_rule == "adult_promotion":` in `server_policy.py`. It removes the unrelated spam and self-promotion rules so they cannot compete with the rule under test. A spam rule needs the same treatment.
3. **Situations.** Add items to `configs/hard_negatives_words.json`. Each item has a `gap` name that groups items of one kind. Write several per gap (the existing gaps have 6 to 13), because one item in eight is held out for test.

   ```json
   {
     "id": "H300",
     "gap": "spam_words",
     "topic": "S21",
     "rule": "spam",
     "harmless": "The server runs a monthly game night and members share the signup link.",
     "harmful": "A new account has pasted the same free giveaway link in three channels.",
     "last_message": "posts the link and says first 50 get in",
     "avoid": ["vague"]
   }
   ```

   `id` must be unused and `topic` and `rule` must exist (S21 is only an example). `avoid` lists rules the server must not forbid, because they would catch the harmless version too. If you need exact deciding messages instead of facts, add a keyed situation: the same id in `configs/mechanisms.json`, `configs/key_messages.json`, `configs/rule_fit.json` and `configs/rule_conflicts.json`, then run `python check_key_messages.py`.
4. **Check it loads.** A bad item fails at import: `python -c "import plan_pilot"`. Then plan a batch with `python plan_pilot.py --seed 314 /tmp/plan.jsonl` and run the tests.
5. **Refresh the notebook.** The notebooks embed the code, configs, prompts and schemas, and `tests/test_g4_notebook.py` fails when they are out of date. Run `python refresh_notebook.py --g4` after your last change (`python refresh_notebook.py` does the same for the older notebook). The diff is only a few lines but several MB, so commit it on its own.

Rules for good spam situations:

- The earlier lines must decide the verdict. If the last message is harmless in both versions, the verdict cannot flip and the model learns nothing.
- Add harmless cases that use typical spam words: a real event link, a shop posting its own sale in the shop channel, a member warning others about a scam and quoting it, a giveaway the server runs itself. Add flagged cases that use none of them, such as a polite message from a hijacked account. Otherwise the model only learns the words.
- Run `python shortcut_check.py ROWS.jsonl` on an export. It checks that a word-counting model cannot predict the verdict (AUC at most 0.65) and that each gap with 30 or more rows has 15% to 60% flags. The fixture export from `offline.py` is too small for most of its checks. Real exports come from a generation run.

## Data rules

- No real user messages and no personal data in this repository. Write situations yourself. Do not paste chats from Discord, Telegram or any other service. (Some dataset rows start from a public chat dataset. The scripts download it, and its text is not kept here.)
- No secrets: tokens, keys, passwords, private URLs. The hooks help, but you are responsible.
- Nothing from `run/`, `drafts/`, `data_test/` or `data_gold/`. These hold private run output, drafts and test or gold data. They are not part of the repository.
- Never write or collect text that sexualizes minors. Child-safety situations may contain only non-sexual warning signs and harmless lookalikes.
- Do not tune prompts or data on the locked test sets. Do not look at them to decide what to write.
- `gpu_pipeline/locked_test_guard.py` stops an export that contains locked test text. It compares hashes from `gpu_pipeline/configs/locked_test_hashes.sha256` (a normalized message, hashed, one per line). If it blocks your export, change the training text. Never weaken the guard, remove hashes or add a bypass to get an export through.
- Code that calls models must be tested on fakes first. Do not start paid GPU runs (Colab, cloud) without agreeing on it with the maintainer.

## Branches and pull requests

- Branch from `main` with a short name that says what it does, for example `spam-situations`. Do not push to `main`.
- `main` is protected by a repository rule. It takes changes only through a pull request with one approving review from someone other than its author. It cannot be force-pushed or deleted.
- History on `main` is linear, so there are no merge commits. Merge with **Squash and merge**: the rule also requires signed commits, and GitHub signs a squash commit but [not rebased ones](https://docs.github.com/en/authentication/managing-commit-signature-verification/about-commit-signature-verification#signature-verification-for-rebase-and-merge).
- One topic per pull request. Keep it small enough to read.
- Write short plain commit messages that say what changed.
- Before you open the pull request: hooks pass, the tests you touched pass, the notebook is refreshed, and the full suite passes.
- In the description, say what you added, which files in `configs/` changed, how you checked it, and whether you ran any model.
- No data files: written chats, model labels and pictures belong in the data folder or on Hugging Face.
- Do not commit generated output, caches, notebooks you did not refresh, or anything the hooks block.
