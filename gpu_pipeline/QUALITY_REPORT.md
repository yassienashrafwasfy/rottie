# Offline quality report

The v2 handwritten suite contains nine cases and exports 27 rows across fast, standard and thinking modes. The fixture benchmark covers reporting, speaker attribution, policy flips, missing context and moderator impersonation.

The policy tests cover 2,000 seeds, weighted preset selection, contiguous rule IDs, library wording, and reproducible opposing policies after JSON serialization. The answer tests cover nullable decisions, human review, severity, citation stances, reasoning length and assistant JSON key order. A five-source fake batch verifies the 50% synthetic and 12.5% per real source text quotas with opposing labels and separate pending image rows.

The fake pipeline exercises local teacher HTTP requests, retries, checkpoint resume, review gates, and batch publication through both notebook and L4 entry points. Live teacher judgments, image safety judgments and Hub dataset loading require live verification.

## Quality milestone results

### Muse annotation and preflight

Of 96 recovered Q length rejections from Muse, 86 were under 25 words and 10
were over 420. Of the short replies, 79 held only punctuation and 48 disagreed with
the planned verdict. The older vLLM trials omitted `reasoning` in 132 of 192
replies. The teacher schemas now enforce a 25-word minimum and the offline
25–420-word bounds stay in force. The keyed A2 extortion check admits A3 when
both apply, clearing the exclusivity check on seven saved Q replies. The
launcher retrieves the rejection JSONL and server logs on failed preflight.
Run T's four rejected replies remain unavailable and the fix still needs a
live v3 run. [Muse annotation audit](run/quality-20261221/muse-annotation-audit.md)

### Evidence quality

The run N legacy assessment reproduces micro precision **0.2199**, recall
**1.0000** and F1 **0.3606** over 60 gold cases. The labels cited 291 turns and
included all 64 gold turns. They over-cited on 12 cases and agreed with the gold
verdict on 56. Zero of the 17 gold plain allows had an empty citation list and
the correct verdict. Legacy labels supply no turn roles. The live Muse
relabel and its 0.80 F1 gate remain pending under the CPU-only scope.

### Shortcuts and realism

| Archive | Writer-note families | Evidence-count AUC (info, not a gate) | Whole-chat AUC with opposing copies | Whole-chat AUC without copies |
| --- | --- | ---: | ---: | ---: |
| N | 1, `pilot-2026-000103` | 0.658 | 0.811 | 0.808 |
| Q | 0 | 0.653 | 0.708 | 0.756 |

The N writer-note leak appears at t7 in the invariance control and evidence
removal variants. Both archives exceed the 0.65 whole-chat gate and pass all
five input-only metadata checks. Empty-evidence AUC is also informational.
The word model ranked flag above allow in 65/77 N twins and 34/44 Q twins.
All 19 opposite-verdict policy pairs tied. Add harder allow counterparts that
share flagged vocabulary and distinguish the target's conduct through
attribution and context. [Shortcut diagnostics](run/quality-20261221/shortcut-diagnostics.md)

Synthetic turns averaged 6.5 words in N and 7.9 in Q. The pinned Discord-Dialogues
style sample averaged 10.8 words per turn across 80 screened English chats
with 10.4 turns per chat. Only the parquet text column was read and the reports
contain aggregate metrics. The imported moderation samples' 22.9 to 177.4
words per turn reflect comment, article-talk and prompt/response sources.
[Run N report](run/quality-20261221/run-n.md) · [Run Q report](run/quality-20261221/run-q.md) · [Pinned Discord-Dialogues parquet](https://huggingface.co/datasets/mookiezi/Discord-Dialogues/resolve/a8b2294bd5b4acfe4ce537b688e7eee111c50fe2/data/train.parquet)

### Locked evaluation

| Locked test source | Rows |
| --- | ---: |
| OpenAI moderation, general | 1,595 |
| OpenAI moderation, S3 | 85 |
| X-Sensitive test, gated HTTP 401 | 0 |
| CCC | 9,929 |
| CAT_LARGE without context | 10,000 |
| CAT_LARGE with context | 10,000 |
| CAD Neutral, official test entries | 120 threads with 767 turns |

The [locked manifest](data_test/manifest.json) records data checksums. CAD uses
official test entries from threads whose primary annotations are all Neutral.
The two CAT_LARGE files have disjoint IDs, so their row order cannot identify
paired examples. CCC provides paired context annotations and its dataset
license is CC0 even though the hosting repository is Apache-2.0.
[CCC paper](https://arxiv.org/abs/2111.10223)
[Context Toxicity repository](https://github.com/ipavlopoulos/context_toxicity)

The Q1 and Q8 references to schema v2 predate the repository's v3 assessment
contract. The earlier instruction to drop all S3 rows conflicts with Q6's
locked S3 evaluation. S3 is a sexual-content label and the resulting metric
measures S3 detection. [OpenAI moderation evaluation source](https://github.com/openai/moderation-api-release)

The CPU Python suite passed **387 tests and 39 subtests**. All three shell
suites passed with mocked launchers. Both notebook bundles were rebuilt and
verified against the source files and overlap index. The launcher archive was
verified as well. [Frozen story_live20 code](run/saved/story_live20)

### Q4 consent and evidence variants

Validated **60 sexting situations**, **50 consent families**, and **22 consent
hard-negative pairs**. The three source files match their original SHA-256
checksums. The keyed writer supplies background while code inserts the authored
messages and final target. Three consent hard-negative pairs need neutral
padding to match turn counts. The 21 `image_later` markers are stored as family
metadata.

The consent path builds 400 cases. Each family shares a target, visible turn
count, and split. The server-ban case uses the exact granted chat and replaces
one unrelated rule with the specified ban. Audience and scope violations use
an explicit server rule about staying within the permitted limits. The
assessment code supplies the timeline and checks scope and timing. An independent
reviewer sees each chat with its policy and supplies its own consent assessment
before the planned verdict and citation contract are applied.

Existing grounded families can gain speaker swaps, exception removals,
unrelated additions and partial removal of redundant evidence. Each applicable
edit gets a fresh label. Evidence paraphrases and contradictions use a separate
writer stage enabled by `plan_pilot.py --q8 --q4-rewrite`. The default plan
leaves that stage off.

| Q8 source | Families | Base cases |
| --- | ---: | ---: |
| Existing keyed mechanisms | 14 | 56 |
| Adult sexting situations | 14 | 56 |
| Consent histories | 50 | 400 |
| Consent hard negatives | 22 | 44 |
| **Total** | **100** | **556** |

The seed is 2026. The plan has 74 train, 16 development and 10 test families,
with zero image families. The base count excludes applicable Q4 evidence edits.
[Seeded Q8 pilot plan](run/quality-20261221/q8-pilot-plan.jsonl)

CPU verification covers the authored fixtures and mocked teacher responses.
Live adjudication still needs to check ambiguous histories such as `C017`,
where the target does not name the video recipient and the granted and
other-audience histories both mention Sam. Live Q8 generation, blind-review
results, shortcut AUC and evidence F1 remain pending.
