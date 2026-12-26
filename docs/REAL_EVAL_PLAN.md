# Real chat test plan

> Paths and commands on this page start in `gpu_pipeline/`, where the older pipeline lives. Run `cd gpu_pipeline` first.

Nothing here has been run. The locked tests today are generic toxicity sets; none is Discord.

## 1. Human-labeled Discord test
- **Data.** 500-1,000 target messages from servers whose owners and members agreed to it. 5+ speakers where the server has them, unfiltered style, links kept as placeholders, names replaced. Adults only servers or channels for sexual content.
- **Rules.** Each server's policy is written by one of its real moderators, with the channel facts (name, age_restricted, dm).
- **Labels.** Two humans who did not write the seed stories label verdict, rule id and evidence message ids, without seeing model output or each other. A disagreement they cannot settle stays "review". Report agreement (Cohen's kappa) before any model score.
- **Clean.** No message goes through the writer model or the labeler models. No server appears in training. Keep the set private, fix thresholds on a separate dev server set, and open the test once.
- **Mix.** Sample both ordinary traffic and moderator-flagged messages; report them separately, since the enriched part cannot give a false-alarm rate.
- **Channel.** Include the same message under different channel facts (the 30 pairs in configs/channel_pairs.json are a starting point; their verdicts are author intent until humans label them).

## 2. False-alarm stream
Consecutive ordinary messages, not picked by keyword, checked by a human afterwards: every flag and review is judged. Report false flags and reviews per 1,000 with the 95% Wilson interval (false_alarm_check.py).

| True false flags per 1,000 | Messages needed to claim "under 5" |
|---|---|
| 0 | 765 |
| 1 | 1,195 |
| 2 | 2,124 |
| 3 | 4,778 |
| 4 | 19,112 |

Messages from one chat are not independent, so these are floors. Aim for 5,000+ messages from 10+ servers (at most 15 false flags then supports the claim) and also report the worst server.

## 3. Models to run
Ours, gpt-oss-safeguard-20b, CoPE-B-A4B (Zentropi), DynaGuard-8B, Granite Guardian 4.1 8B, Qwen3Guard 0.6B and 8B, Llama Guard 4 12B, omni-moderation, one small base model with our prompt (does training help at all?), and one frontier model as a ceiling.

Each gets the same rules in its native format and the same chat. Fit each threshold on the same dev set. A model that cannot read custom rules or channel facts is marked as such, not silently scored. Sending members' chats to a hosted API (omni-moderation, the frontier model) needs their consent to that; otherwise skip it. Confirm each licence before publishing numbers.

## 4. Numbers to compare
- Flag precision, recall and F1, with recall at a fixed 5 false flags per 1,000 as the headline.
- False flags and reviews per 1,000 with intervals.
- Exact violated-rule match; policy-flip and channel-pair accuracy (both sides right).
- Evidence-id F1 (only for models that cite).
- All of the above split by chat length and speaker count; latency and peak VRAM.
- Paired bootstrap by chat for differences between models; no "best" claim when the interval includes zero.

## 5. Public sets, as a side check only
OpenAI moderation sexual rows (MIT), CAD (CC BY 4.0), CCC (CC0), SafePyramid and DynaBench (licences unverified), ToxicChat (CC BY-NC, evaluation only). None shows Discord performance.
