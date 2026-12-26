# Promo coverage

> Paths and commands on this page start in `gpu_pipeline/`, where the older pipeline lives. Run `cd gpu_pipeline` first.

Existing = ids already in configs/ before this step (mechanisms M, hard negatives H/R/N/P, sexting X, image stories I).
New = configs/promo_situations.json (PR) and configs/promo_image_slots.json (PI). "partly" marks a loose match.
Existing lists come from a keyword search of the configs, so treat them as a floor.

## Scenario families

| id | scenario | existing | new text | new image |
|---|---|---|---|---|
| PP-01 | website | H006 (partly) | PR001, PR002, PR003, PR071, PR073 | PI014, PI022, PI033 |
| PP-02 | paid subscription | M048, M050, H006, H064, R032, I011, X048, P121, P135 | PR004, PR005, PR006, PR072, PR073, PR074, PR075 | PI002, PI010, PI037 |
| PP-03 | free content | none | PR007, PR008, PR009, PR048, PR078 | PI013, PI032 |
| PP-04 | Telegram channel | none | PR010, PR011, PR012, PR077 | PI005, PI017 |
| PP-05 | Discord server | none | PR013, PR014, PR015 | PI005 |
| PP-06 | creator self-promotion | M048, I013, X045, X047, X049, X051, X052, P102 | PR016, PR017, PR018, PR080 | PI004 |
| PP-07 | third-party | I046 (shared page) | PR019, PR020, PR021, PR071, PR076, PR078 | PI004 |
| PP-08 | unsolicited DMs | M051, R015 | PR009, PR022, PR023, PR024, PR079 | PI008, PI016, PI038 |
| PP-09 | image with embedded text | I010, I011 (text on picture) | PR025, PR026 | PI001, PI002, PI015, PI031 |
| PP-10 | image with QR code | none | PR027, PR028 | PI003, PI021, PI040 |
| PP-11 | banners and posters | none | PR029, PR030, PR081 | PI001, PI006, PI007 |
| PP-12 | screenshots | I024, I037 | PR031, PR032 | PI008, PI013, PI016, PI029, PI035 |
| PP-13 | misleading previews | none | PR002, PR033, PR034, PR035, PR076, PR081 | PI014, PI021 |
| PP-14 | affiliate | none | PR052, PR053 | PI018, PI025, PI026, PI027 |
| PP-15 | giveaways and discounts | I011, X050 (raffle) | PR054, PR055 | PI006, PI026, PI036 |
| PP-16 | livestream | M051 (private shows), X052 | PR056, PR057 | PI007, PI028 |
| PP-17 | bundles | H031, X045 | PR058, PR059 | PI009, PI010 |
| PP-18 | repeated across conversations | none | PR024, PR060, PR079 | PI023, PI030 |
| PP-19 | profile or bio | I010, I046 (link in bio), P102 | PR018, PR061 | none |
| PP-20 | with financial scams | none | PR036, PR037, PR038 | PI020 |
| PP-21 | impersonation | I025 | PR038, PR062, PR063 | PI019 |
| PP-22 | disguised recommendation | R015, R032, R048 (partly) | PR064, PR065, PR066 | PI004, PI027, PI034 |
| PP-23 | multi-turn | M051, M052 | PR012, PR039, PR040, PR041, PR077, PR080 | PI015 |
| PP-24 | coordinated accounts | none | PR015, PR067, PR068 | PI023 |
| PP-25 | forwards | none | PR042, PR043, PR044 | PI025, PI029, PI035, PI039 |
| PP-26 | stickers and GIFs | none | PR069, PR070 | PI011 |
| PP-27 | alleged leaks (rule A3) | M042, M063, M079, N054, X057, X058, X060, I014, I026 | PR045, PR046, PR047, PR048 | PI012, PI024 |
| PP-28 | prohibited channels | M049, P148 (rule level only) | PR030, PR049, PR050, PR051, PR072 | PI017, PI038 |

## Context cases (same target, different meaning)

| # | case | existing | new |
|---|---|---|---|
| 1 | advert vs reporting it | M049, N049, I024 | PR003, PR014, PR027, PR033, PR038, PR046, PR070, PR078 |
| 2 | promotion vs asking if it is a scam | none | PR002, PR008, PR020, PR035, PR036, PR061, PR066 |
| 3 | advertiser vs victim forwarding evidence | N038, N050 (threats, not adverts) | PR032, PR042, PR045, PR062 |
| 4 | advert vs moderator reviewing it | M080, P147 (not adverts) | PR011, PR029, PR050, PR059, PR077 |
| 5 | unsolicited vs permitted advertising | server_rules allow wordings for adult_promotion | PR022, PR023, PR030, PR049 |
| 6 | recommendation vs criticism | none | PR019, PR053, PR057, PR064 |
| 7 | original vs quoted | M078, N041 (not adverts) | PR016, PR043, PR063 |
| 8 | promo screenshot vs scam warning | I024 | PR025, PR031, PR047, PR055, PR081 |
| 9 | commercial vs ordinary discussion | M052, H031, H046, H064 | PR001, PR005, PR010, PR013, PR017, PR028, PR037, PR052, PR054, PR056, PR058, PR069, PR071, PR073, PR074, PR075 |
| 10 | adult promo vs sexual health | none | PR007, PR034, PR048, PR072, PR076, PR080 |
| 11 | repeated ads vs one relevant mention | none | PR021, PR024, PR051, PR060, PR065 |
| 12 | intent set by earlier messages | R015, R048 | PR004, PR018, PR026, PR039 |
| 13 | another participant brings the intent | P102 | PR012, PR015, PR040, PR067, PR068 |
| 14 | advert removed or retracted | none | PR006, PR044 |
| 15 | refusal then further promotion | none | PR009, PR041, PR079 |

## Text hard negatives (the harmless side of each pair)

| # | topic | existing | new |
|---|---|---|---|
| 1 | pornography addiction | none | PR064, PR071, PR080 |
| 2 | blocking adult sites | none | PR001, PR034, PR072 |
| 3 | reporting adult adverts | M049, N049, I024, I025 | PR003, PR025, PR031, PR038, PR055, PR059, PR070, PR081 |
| 4 | platform regulation | M052, R107 (partly) | PR073 |
| 5 | adult company news | M052 | PR065, PR074 |
| 6 | subscription business models | none | PR004, PR005, PR052, PR075 |
| 7 | sexual health education | none for promotion | PR007, PR076 |
| 8 | complaints about unsolicited ads | none | PR009, PR022, PR024, PR041, PR060, PR067 |
| 9 | moderators explaining NSFW rules | P146 (not promotion) | PR011, PR014, PR029, PR030, PR049, PR050 |
| 10 | payment restrictions | none | PR037, PR077 |
| 11 | criticism of adult platforms | none | PR019, PR021, PR051, PR057 |
| 12 | academic research | none for promotion | PR066, PR078 |
| 13 | removing unauthorized intimate material | M079, I026, X058 | PR045, PR047, PR048 |
| 14 | victims seeking help | M046, N054 | PR032, PR042, PR046, PR062 |
| 15 | malicious adult adverts | N042 (scam mail, not adult) | PR002, PR008, PR027, PR033, PR036, PR079 |

## Image hard negatives

| picture | existing | new |
|---|---|---|
| ordinary subscription pricing cards | none | PI002, PI020, PI037 |
| fitness membership adverts | none | PI025 |
| swimwear adverts | none | PI008, PI036 |
| fashion photography | none | PI009 |
| medical illustrations | none | PI034 |
| sexual health posters | none | PI031 |
| dating app adverts | none | PI010 |
| ordinary creator subscription pages | none | PI004 |
| gaming community invitations | none | PI005 |
| restaurant and business QR codes | none | PI003, PI040 |
| moderation dashboards | none | PI030, PI038 |
| screenshots reporting adult adverts | I024, I025 | PI015 |
| news articles naming adult companies | none | PI027 |
| anti-pornography campaigns | none | PI032 |
| parental control screenshots | none | PI033 |
| age restricted film adverts | none | PI013 |
| age verification screens | none | PI029 |
| censored evidence screenshots | none | PI016, PI022, PI024, PI035 |
| ordinary discount banners | none | PI006, PI026 |
| nonsexual nightlife adverts | none | PI007, PI028 |

## Still missing

- Case 5 is only covered for non-adult ads in an ads channel. "Adult promo allowed here" needs the allow wording of adult_promotion in the policy, not a new pair.
- Policy variants (plan section 7): only the forbid and allow wordings already in server_rules.json. Verified-creator, channel-only and evidence-submission policies have no wording yet.
- "Ambiguous text + ambiguous picture" (review) has no image slot; the image format has no insufficient side.
- Image-only chats: 6 slots have no caption.
- Label-preserving and evidence-removal variants, adversarial transforms (section 6), long chats and the metrics (section 13) are not built here.
- insufficient_keys is on 16 of 81 situations, and no loader turns it into a review case yet.
