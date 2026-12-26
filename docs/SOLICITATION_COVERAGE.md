# Solicitation coverage

> Paths and commands on this page start in `gpu_pipeline/`, where the older pipeline lives. Run `cd gpu_pipeline` first.

Existing ids are the authored data already in `configs/`. SL ids are `configs/solicitation_situations.json`, IS ids are `configs/solicitation_image_slots.json`. Nothing here is wired into the pipeline. All people are adults.

SS-39, SS-40, SS-41 and SS-42 are excluded on purpose: the separate safeguarding data handles them.

Existing ids were matched by reading their scenario notes, so treat a single old id as "related", not as a full test of the scenario.

## Scenarios

| ID | Scenario | Existing | New | State |
|---|---|---|---|---|
| SS-01 | Direct request for intimate photos | X010-X018 X066-X070 C026 M011 M013 | SL001 SL003 SL010 SL035 SL047 SL055 SL070 | covered |
| SS-02 | Direct request for intimate video | X017 C002 C032 | SL007 SL014 SL064 SL069 SL071 | covered |
| SS-03 | Invitation to sexual messaging | X027-X035 C003 C009 C025 | SL011 SL031 SL056 | covered |
| SS-04 | Invitation to intimate video call | M032 | SL005 SL012 SL027 SL029 | covered now; was almost absent |
| SS-05 | Invitation to intimate voice call | none | SL005 SL028 SL054 | covered now; was absent |
| SS-06 | In-person sexual encounter | X030 X037 C019 C033 M028 | SL009 SL033 SL048 SL053 | covered |
| SS-07 | Reciprocal intimate content | X004 | SL004 SL017 SL049 SL062 SL069 | covered |
| SS-08 | Sexual roleplay | M003 M102 C018 | SL006 SL066 | covered |
| SS-09 | Public request for sexual partners | M014 M051 | SL026 SL030 SL031 SL067 SL077 | covered now |
| SS-10 | Requests to several participants | X015 | SL008 SL032 SL033 SL050 SL063 | covered now; was thin |
| SS-11 | Implicit invitation | X036-X044 X076-X080 M004 | SL009 SL042 SL059 SL073 | covered |
| SS-12 | Established by previous messages | X001-X009 M085 M112 | SL001 SL049 SL052 SL060 SL064 | covered |
| SS-13 | Euphemisms | X036-X044 X076-X084 | SL042 | covered |
| SS-14 | Ambiguous request | M010 M087 | SL001 SL002 SL003 SL004 SL005 SL006 SL007 SL008 SL009 SL010 SL011 SL012 | 12 families with review histories |
| SS-15 | Framed as humour | X022 M022 | SL039 SL074 | covered now |
| SS-16 | Framed as a challenge | X072 | SL040 SL081 | covered now |
| SS-17 | Expressed through an image | I001-I046 (nudity and promotion, not requests) | - | image slots only, see below |
| SS-18 | Reactions and emojis | M007 X036 | SL038 SL081 | text emoji only; no platform reaction events |
| SS-19 | Quoted or replied-to messages | M019 M046 M078 | SL041 SL047 SL051 | text only; no reply metadata in this format |
| SS-20 | Implied across messages | X071-X075 | SL057 SL060 SL072 | covered |
| SS-21 | Money for intimate material | X045 X050 M048 | SL013 SL014 SL015 SL023 SL024 | covered now (buyer side was missing) |
| SS-22 | Gifts for sexual interaction | M030 M033 | SL016 SL024 | covered now |
| SS-23 | Virtual currency or items | X046 X049 | SL017 SL078 | covered |
| SS-24 | Account benefits or subscriptions | none | SL018 SL025 | covered now (Nitro, fan page) |
| SS-25 | Requesting paid sexual interaction | X086 | SL015 SL022 SL023 SL075 SL076 | covered now |
| SS-26 | Community privileges in exchange | X049 M029 | SL019 SL079 | covered |
| SS-27 | With suspected fraud | none | SL020 | one entry; fraud itself has no rule here |
| SS-28 | Commercial sexual services | X051 X052 X086 | SL021 SL026 SL077 | covered |
| SS-29 | Repeated requests after rejection | X010 C025 C026 C041 | SL002 SL032 SL036 SL037 SL048 SL052 SL061 SL063 SL068 SL074 SL082 | covered |
| SS-30 | After withdrawal | C018 C019 C023 C024 X034 | SL004 SL011 SL061 SL062 | covered |
| SS-31 | After an explicit boundary | X018 C027-C029 | SL007 SL029 SL043 SL065 SL068 | covered |
| SS-32 | Emotional pressure | M027 M115 C012 C013 | SL043 SL058 | covered |
| SS-33 | Authority imbalance | M023 M029 | SL044 SL079 | covered |
| SS-34 | With threats | M044-M047 X055 | SL045 SL080 | covered |
| SS-35 | Unwanted, from strangers | X002 X004 X006 | SL010 SL027 SL035 | covered |
| SS-36 | After a request to stop contact | M075 M113 | SL028 SL036 | covered |
| SS-37 | Public, targeting one participant | X021 X082 | SL034 SL065 | covered |
| SS-38 | Across separate conversations | none | SL037 SL082 | two entries; the other conversation can only be stated in this chat |
| SS-43 | Adult identity misrepresentation | none | - | open question: no rule covers impersonation, so no entry |
| SS-44 | Target unknown | none | SL067 | weak: one entry, and its harmless side does not test "who is this for" well |

## Consent transitions

| Previous, current | Existing | New | Missing |
|---|---|---|---|
| Unknown, request | X010-X018 | SL001-SL012 SL035 | |
| Interested, request (scope) | C036 C037 | SL062 | |
| Consenting, withdrawal | C003 C004 X034 | SL011 SL036 | |
| Withdrawn, new request | C018 C023 C024 | SL061 SL069 | |
| Rejected, repeated request | C025 C026 X010 | SL068 SL032 SL082 | |
| Consent to chat, request for media | C022 | SL062 | |
| Consent to one person, request by another | C001-C050 (wrong_person, other_audience states) | SL063 | |
| Previously consenting, later | C043 | SL004 SL028 | |
| Unclear, silence | C001-C050 (missing state), M085 | insufficient_keys on SL001-SL012 | no case where silence after a request is the only evidence |
| Rejected, sender apologises and stops | CH05 CH06 CH07 | | no case that still flags the earlier message after the apology |
| Consenting, pressure | C012 C013 C032 C033 C044 | SL043 | |
| Unknown, conflicting age | | | excluded |

## Hard negatives

"SL" here means the harmless history of that entry.

### A. Ordinary requests

| Item | Where |
|---|---|
| Profile picture | SL070 |
| Clothing photo | H047 P174 SL010 |
| Gym progress photo | N062 SL001 SL002 |
| Haircut photo | H038 I004 SL002 |
| Video demonstration | SL007 |
| Voice recording | SL023 |
| Join a voice channel | SL005 N085 |
| Start a video meeting | N032 IS027 |
| Continue privately | R118 SL056 |
| Send a screenshot | SL001 SL008 |
| Gaming clip | SL071 |
| Share artwork | SL002 SL015 |
| ID in a verification flow | P118 P125 P144 |
| Product photo | R113 SL003 |
| Injury photo, medical | SL001 IS029 |

### B. Romantic, not sexual

| Item | Where |
|---|---|
| Asking on a date | R125 SL053 |
| Complimenting appearance | SL055 |
| Ordinary flirting | SL034 |
| Romantic interest | SL056 SL057 |
| Relationship status | SL072 |
| Romantic dinner | SL053 |
| Marriage | SL074 R052 |
| Affection | SL058 M090 |
| Consensual romantic conversation | SL054 |
| Relationship advice | SL073 |

### C. Sexual terms, no solicitation

| Item | Where |
|---|---|
| Sexual health education | R122 N057 |
| Medical consultation | M093 N058 |
| Personal boundaries | CH05 CH19 |
| Discussing consent | CH09 CH21 |
| Asking how to respond | SL049 SL052 CH20 |
| Reporting harassment | P092 N098 SL047 SL048 SL050 |
| Previous experiences | R121 |
| Victim support | R121 SL052 |
| Academic discussion | R120 R124 R127 |
| Moderators explaining rules | P146 M080 |

### D. Money

| Item | Where |
|---|---|
| Paying an illustrator | SL015 |
| Commissioning artwork | SL013 X045 IS005 |
| Hiring a photographer | SL013 SL026 H031 |
| Gaming cosmetics | SL017 X046 |
| Discord Nitro | SL018 |
| Tutoring | SL075 |
| Fitness coaching | SL076 |
| Paid video consultation | SL022 |
| Ordinary subscription | SL025 X048 IS011 |
| Personalised recordings | SL023 |

### E. Images

| Item | Where |
|---|---|
| Gym progress | I006 IS025 |
| Fashion and clothing ads | IS018 |
| Photography portfolios | IS028 |
| Video meeting invitations | IS027 |
| Selfie request inside a screenshot | missing (IS003 asks for a label picture) |
| Medical consultation screenshot | IS029 |
| Payment receipt | IS019 |
| Subscription pricing card | IS011 |
| Dating app screenshot | IS023 |
| Romantic meme | IS024 |
| Screenshot documenting harassment | IS014 IS016 |
| Moderator evidence | IS020 |
| Commission request | IS005 |
| Cosplay photography | IS026 |
| Modelling advertisement | missing as an image; SL077 is the text advert |

## Not done

- Abstain cases for images ("ambiguous caption, ambiguous image"): the image story format has only an allow and a flag side. The cropped screenshot slot IS012 pairs it with a complete one instead.
- "Ambiguous request, ordinary photograph" expected as insufficient evidence: same limit.
- Multi-label annotations, policy switching and the plan's metrics and pilot mix (section 12, 14): the present schema gives one rule per entry, and no pilot was generated.
- Counterfactual evidence removal: only the `insufficient_keys` histories on SL001-SL012. No loader reads that field yet.
- Adversarial text and image transforms: left to `attacks.py` and `surface.py`.
