<p align="center">
  <img src="assets/cover.jpg" alt="Rottie: a Rottweiler biting through a steel gear" width="100%">
</p>

# Rottie

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-orange.svg)](LICENSE)
![Status: in progress](https://img.shields.io/badge/status-in%20progress-black.svg)
[![CI](https://github.com/yassienashrafwasfy/rottie/actions/workflows/ci.yml/badge.svg)](https://github.com/yassienashrafwasfy/rottie/actions/workflows/ci.yml)

Rottie is a research project to build a small moderation model for Discord and Telegram bots. It reads a server's rules and the recent chat, then decides whether the last message breaks a rule.

This repository holds the code that makes the training data. **There is no trained model yet.**

## The dataset

The current dataset is on Hugging Face: [masterofaudio2077/rottie-chat-moderation-en](https://huggingface.co/datasets/masterofaudio2077/rottie-chat-moderation-en). It is gated, and access is approved by hand. It is still growing. No data is kept in this repository.

| | Count (26 December 2026) |
|---|---|
| Original chats | 17,517 (15,558 train, 1,959 development) |
| Messages in them | 151,478, of which 135,013 are different |
| Verdicts | 8,690 `allow`, 7,249 `flag`, 1,578 `review` |
| Chats with pictures | 5,620 |
| Extra rows made from those chats | 7,523 |
| Images with labels and no chat | 3,375 |

There is no test split.

The chats and labels are under Apache 2.0. The photos, panels, screenshots and GIFs that others made are **not** covered by that licence.

The verdict on a chat is one of:

| Verdict | Meaning |
|---|---|
| `allow` | The last message breaks no rule |
| `flag` | It breaks a rule |
| `review` | There is not enough evidence, so a moderator should look |

The same words can be fine or harmful depending on what came before and what the server allows. "Send it again" is harmless about homework and a problem after someone has said no.

## How the data is made

1. Code plans each scene: the server rules, the people, the situation and the verdict it should get.
2. Claude Haiku 5.5 writes the chat. Claude Opus 5.6 wrote some of the picture chats. 3,425 chats are built on real Discord conversations from the public [Discord-OpenMicae](https://huggingface.co/datasets/mookiezi/Discord-OpenMicae) dataset.
3. Code checks the format and drops broken chats.
4. Claude Sonnet 5.6 judges the chat blind. It sees the rules and the messages, not the intended verdict.
5. Only chats where the two agree are kept.

No person has checked the labels, so expect some mistakes.

Code also makes extra rows from approved chats: longer chats, changed spellings, the same chat under other server rules and messages that try to give orders to the moderation bot. A small AI model writes short reasons, which one more AI reviewer checks.

Newer rounds each work on one weak spot. Three examples: harmless chats that use alarming phrases, next to harmful ones that sound friendly; polls, voice messages, files, forwards, edits and deletions; and chats where one missing fact means a moderator has to look (`review`).

**Photos.** Photos come from public Pinterest pages: cosplay, swimwear, costumes, portraits, selfies, gym pictures and props. AI models check them first. Everyone shown must clearly be an adult, with no visible name and no nudity. A writer then makes up a chat about the photo. The people in the photos are not the speakers and have nothing to do with the chat. Other picture chats use manga panels from titles with adult casts, anime pictures, memes, screenshots, medical pictures and GIFs.

The scripts and prompts are in [crew/](crew/README.md), and the scripts of single rounds are in [crew/rounds/](crew/rounds/README.md). The private run data is not in this repository.

## The older GPU pipeline

The files in `gpu_pipeline/` are an earlier pipeline that runs open models on one GPU. It builds story families, where the rules and the last message stay fixed and the facts change. Its details are in [docs/PIPELINE.md](docs/PIPELINE.md). Its test runs were small and read by an AI assistant, not by people: blind labels matched 42 of 44 in the third test, evidence F1 was 0.61 (goal 0.80) and a word-counting model reached an AUC of 0.71 to 0.81 (goal 0.65 or lower).

## Run it

The offline example of the older pipeline needs Python 3.10 or later and no GPU:

```sh
pip install jsonschema
python gpu_pipeline/offline.py /tmp/rottie-offline
```

Run the tests with [tox](https://tox.wiki). It makes its own environments from `tox.toml` and downloads a Python version you do not have:

```sh
pip install -r requirements-ci.txt
tox                                              # Python 3.12 and 3.14, the shell tests and lint
tox -e 3.14                                      # one version
```

Use Python 3.12 or later for the tests. Some tests need private data that is not published. They are skipped and say why.

| Folder | Contents |
|---|---|
| `crew/` | The current dataset pipeline and its prompts |
| `crew/rounds/` | Scripts of single rounds, sorted by topic |
| `image_sources/` | Finding, checking and labelling photos |
| `gpu_pipeline/` | The older pipeline. `crew/` also uses its configs and some of its modules |
| `gpu_pipeline/configs/` | Situations, server rules, key messages, attacks and model versions |
| `gpu_pipeline/prompts/`, `schemas/` | Instructions and JSON formats |
| `gpu_pipeline/l4/` | Scripts that run batches on Colab GPUs |
| `gpu_pipeline/tests/` | Tests with fake model servers |
| `docs/` | Pipeline details and coverage plans |

See also [BOT_SECURITY.md](BOT_SECURITY.md) for attacks on the bot and [DATASET_CARD.md](gpu_pipeline/DATASET_CARD.md) for the GPU pipeline's data format.

## Checks

Every push and pull request runs the checks below with GitHub Actions (see `.github/workflows/`). They need no secrets. The tools are listed in `requirements-ci.txt`, so `pip install -r requirements-ci.txt` gives you all of them except gitleaks, which you can download from its releases page. CI runs the tests and linters through `tox`, so the commands live in `tox.toml`.

| Check | What it looks for | Run it yourself |
|---|---|---|
| Ruff | Syntax errors, unused names and common bug patterns | `tox -e lint` |
| Shellcheck | Mistakes in the shell scripts | `tox -e lint` |
| Actionlint | Mistakes in the workflow files | `tox -e lint` |
| Tests | The pytest tests in `gpu_pipeline/tests/`, `crew/` and `image_sources/` on Python 3.12 and 3.14, and the shell tests on 3.14 | `tox -e 3.12,3.14,shell` |
| Bandit | Risky Python calls, medium and high severity only | `bandit -c bandit.yaml -r . -ll -q` |
| pip-audit | Known vulnerabilities in the test and CI packages | `pip-audit -r requirements-test.txt` |
| Repo checks | Private files, home paths, personal email addresses, secrets inside the notebook bundles, JSON that does not parse | `python ci/check_repo.py` |
| Gitleaks | Secrets anywhere in the git history | `gitleaks git --redact .` |
| CodeQL | Deeper security analysis, on pushes to main and weekly | runs on GitHub only |

The repo checks also fail when a commit uses an email address other than a GitHub noreply address. Turn on "Keep my email addresses private" in your GitHub settings before you commit.

If you change a Python or shell file that the notebooks embed, run `python refresh_notebook.py` and `python refresh_notebook.py --g4` in `gpu_pipeline/`. The notebook tests fail until you do. The notebooks do not embed `crew/` or `image_sources/`.

## Limits

- The labels come from models and have not been checked by people. Models can share blind spots.
- Most chats are invented. 3,425 are built on real Discord conversations from a public dataset.
- Child-safety stories contain only non-sexual warning signs and harmless lookalikes. This project does not write or collect text that sexualizes minors, and it does not replace hash matching or reporting tools.
- Configs contain offensive and sexual language between adults, because a moderation model has to see it.
- Do not use the output to punish people without a human check.

## License

The code and configs are under the [Apache License 2.0](LICENSE). Public datasets, models and photos used by the pipeline keep their own licenses.
