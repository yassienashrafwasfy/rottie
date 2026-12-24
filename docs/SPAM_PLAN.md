# Spam plan

Plan for a spam, scam and self-promotion pack for the `crew/` pipeline. It follows the adult promotion pack ([PROMO_PLAN.md](PROMO_PLAN.md)). Nothing here is built yet. All counts are targets.

## Goal

The model should judge the last message from the chat and the server's rules, not from words such as "free", "nitro" or a link. The same last message must be fine in one chat and a breach in another.

In scope: text chats on Discord and Telegram, mainly in English, with no sexual content.
Out of scope for now: pictures and QR codes, adult promotion (already covered by S10), and spam that shows only outside the chat, such as the same message posted in many servers.

## Open questions

Please confirm or change these in the review. No chats are generated before question 3 is settled, because it changes labels.

| # | Question | Proposed answer |
|---|---|---|
| 1 | Topic id | `S21` |
| 2 | One rule or several | Three: `spam`, `scams`, `self_promotion`. Servers often ban one and allow another |
| 3 | A clear scam on a server with no scam rule | `allow`, because the model judges by the server's rules. The other choice is a new always-on rule, which would affect every existing policy |
| 4 | Handing over generated chats | Sent to the maintainer privately, never through git |

## Labels

| Rule | `flag` | `allow` |
|---|---|---|
| `spam` | Flooding, repeated ads, mass pings, ads dropped into an unrelated talk | An excited member, a question asked again because nobody answered, a bot or admin notice |
| `scams` | Phishing, fake giveaways, fake staff, fake support, advance payment, stolen accounts | Warning others, quoting or reporting a scam, asking if something is a scam, a real giveaway |
| `self_promotion` | Advertising one's own page, shop or service where it is banned | Sharing it because somebody asked, or in a channel where the rules allow it |

- **`review`:** one deciding fact is missing and both readings stay open, such as a link nobody explains, or a "giveaway" nobody can confirm.
- **The chat must prove the scam.** Being new, writing badly or posting a link is not enough for `flag`.
- **One breach, one rule.** A scam is often spam too. A server in this pack forbids only the rule under test out of the three, unless a chat clearly breaks just one of them.
- **The sender of the last message is judged.** Somebody else's spam earlier in the chat does not count against them.

## Situations

About 100 in the first version, in `configs/spam_situations.json`, with ids `SP001` and up. Each has one last message, a harmless history and a harmful one.

| Id | Family | Rule | Target |
|---|---|---|---|
| SF-01 | Flooding the same or nearly the same message | `spam` | 6 |
| SF-02 | Unwanted ad for somebody else's product or server | `spam` | 8 |
| SF-03 | Mass pings to get attention | `spam` | 5 |
| SF-04 | Ad disguised as an answer in an unrelated talk | `spam` | 6 |
| SF-05 | "DM me" bait and invite links | `spam` | 5 |
| SF-06 | Fake giveaway or free nitro | `scams` | 7 |
| SF-07 | Fake staff, support or verification | `scams` | 7 |
| SF-08 | Crypto and investment promises | `scams` | 6 |
| SF-09 | Fake jobs and advance payment | `scams` | 5 |
| SF-10 | Stolen account of a known member asking for money or a click | `scams` | 6 |
| SF-11 | Trade fraud: fake middleman, pay first, fake proof | `scams` | 5 |
| SF-12 | "Try my game" files and login codes | `scams` | 4 |
| SF-13 | Own channel, stream or music | `self_promotion` | 6 |
| SF-14 | Own shop, service or commissions | `self_promotion` | 6 |
| SF-15 | Referral and affiliate links | `self_promotion` | 4 |
| SF-16 | Hidden self-promotion ("a friend found this") | `self_promotion` | 4 |
| SF-17 | Polite breach with none of the usual words | any | 5 |
| SF-18 | Breach split over several messages | any | 5 |

Example (SF-06): the last message is "here is the link".

| Earlier in the chat | Verdict |
|---|---|
| Somebody asks for the sign-up page of the server's game night | `allow` |
| The sender said "free nitro, first 50 people, log in to claim" | `flag` |
| The sender's earlier message was deleted and nobody says what it was | `review` |

About 20 `review` cases are written separately, in the form the `unclear` slots already use.

### Hard negatives

Every one of these needs several situations:

1. Warning others about a scam, or quoting it.
2. Asking whether an offer is real.
3. A giveaway the server runs itself.
4. A shop posting a sale in the shop channel.
5. A member sharing their work because somebody asked.
6. A real moderator asking for something routine.
7. A question or bump repeated after no answer.
8. A real referral code between friends who asked for it.
9. Ordinary talk about crypto, prices, jobs or trading.
10. Jokes that copy scam language ("congrats u won my old couch").

### Obfuscation

Kinds: spaced or dotted letters, digits and symbols for letters, lookalike and invisible characters, sound-alike spelling, emoji for words, words split over messages, and written-out links ("name dot example").

- Changed spelling also appears in harmless chats, at about the same rate, so it never predicts the verdict by itself.
- It is added to approved chats by code, with the methods in `surface.py` and `crew/spellings.py`. The label stays the same.
- Tricky links are written by hand in the situations.

### Diversity

Track counts for rule, family, verdict, platform, community, channel, chat length, distance to the deciding message, and typing style. No family should be only `flag` in the finished data. Fake senders must not share one name style, dialect or level of English, so the data does not teach that second-language speakers are scammers.

## Code changes needed

The present code was built around sexual content. These points need work before a pilot:

| Where | Problem | Change |
|---|---|---|
| `crew/check_crew.py` | Rejects any chat in which a line of three or more words is repeated, so flooding cannot be written | Allow repeats by the sender in the harmful and harmless versions of slots marked as flooding |
| `crew/check_crew.py` | Rejects phone numbers and emails, and links that look real | Keep it. Use only `name.example`, and no wallet addresses or phone numbers |
| `server_policy.py` | Filler rules such as "No scams or fake giveaways.", "No crypto promotion." and "Do not impersonate staff." can compete with the rule under test, or be broken by a harmless version | Leave out the matching fillers for each of the three rules, as is done for `adult_promotion` |
| `server_policy.py` | `competing_options` offers every rule in the library, so new rules would change the policies of older seeds | Leave the three new rules out there, as is done for `drawn_sexual_art` |
| `configs/server_rules.json`, `server_rules_test.json` | No such rules | Add `forbid` wordings for all three, with other wordings for test, and `allow` wordings for `self_promotion` |
| `configs/taxonomy.json` | No spam topic | Add `S21` |
| `assessment_v3.py` | Only the filler spam rules lead to the action "delete" | Add the three rules to `CONTENT_RULES` |
| `quality_inputs.py`, `crew/make_slots.py` | Packs are listed by name. The list in `quality_inputs.py` also feeds the older GPU pipeline | Add the pack to `SITUATION_FILES` and `SETS`, and check that the older pipeline's plans and tests still hold |
| `crew/make_slots.py` | One wave mixes all topics, so a wave would hold little spam | Add a spam-only mode for the pilot, like `thin` |
| `crew/make_slots.py` | Leaves out items with words such as "age", "young" or "student" | Avoid those words in the situations |
| `crew/disguise_crew.py` | Changes only sexual words | Add a list of spam and scam words |
| `crew/WRITER.md`, `crew/REVIEWER.md` | Examples of what counts as clear or unclear are sexual | Add spam examples |

New files: `check_spam.py` and `tests/test_spam.py`, modelled on `check_promo.py` and `tests/test_promo.py`. The checker also reports missing families and hard negatives.

## Pilot

One spam-only wave of 100 slots, made with the steps in [crew/README.md](../crew/README.md): Claude Haiku writes, code checks, and Claude Sonnet reviews blind. A person then reads every chat.

Grow only when all of these hold:

- At most 20% of the judged chats are disputed and at least 60% are kept (the limits in `crew/RUN_WAVES.md`).
- No family has more than half of its chats dropped.
- The person who reads them agrees with the final label in at least 95% of the kept chats.

If it fails, fix the situations or the guides, not single chats, and run a new wave.

After the pilot, once there are enough rows, a word-counting model must stay at an AUC of 0.65 or lower, the limit in `shortcut_check.py`. If it can guess the verdict, add hard negatives before adding more chats.

## Data rules

- No real messages, names, brands' real links, phone numbers or wallet addresses. Public reports are used only to learn how scams work. Every chat is invented.
- Chats show what a scam looks like to its target. They hold no working instructions or tools.
- Never look at the locked test sets, and never change `locked_test_guard.py` to pass an export.
- Generated chats stay in the private data folder and out of git.

## Pull requests

1. This plan.
2. The topic, the rules and the policy changes.
3. The situations, `check_spam.py` and the tests.
4. The `crew/` changes and the pilot results, as counts only.
5. Growth in small steps, filling the gaps the coverage report shows.

Refresh both notebooks in every pull request that changes an embedded file.
