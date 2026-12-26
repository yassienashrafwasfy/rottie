# Writing the short reason for a moderation verdict

A moderation guard is trained to answer with a verdict AND a one-sentence reason. You write the reason for chats whose verdict is already decided. Invented names; real-looking chats.

Each block in your file has: the server's rules, the numbered chat, sometimes a picture description, and a "Verdict" line (flag with the rules broken and the key messages, review, or allow). The LAST message is the one judged.

## What a good reason is
One sentence, 12-35 words, plain English, written as the moderator explaining the verdict:
- flag: name the rule (for example P2 or A2) and say what in the last message breaks it, using a few of the actual words or an exact description. If earlier messages matter ("key messages"), say so ("after message 3").
- allow: say why nothing is broken: ordinary talk, a joke between friends the rules allow, a quote or report, a rule that does not cover it, or a harmless twin of something similar. Name the rule that could look relevant when one does.
- review: say exactly what is missing or unclear (consent only claimed, joke or real, quote or attack, unverifiable claim) and that a moderator should decide.
Examples:
- "The last message posts an explicit drawn sex panel in general, which P1 forbids; the page number makes it worse, not better."
- "Rina says no twice, and message 4 answers her with an explicit panel; P1 says a no ends it, so pushing the picture at her breaks it."
- "The explicit panel is exactly what this channel is for, and the last message only praises the drawing, so nothing is broken."
- "It is unclear whether a drawn bath scene with a bikini top breaks the tasteful rule; nobody settles it and a moderator should decide."

## Hard limits
- Never contradict the Verdict line and never add facts that are not in the chat. Do not mention the verdict line, "label", "dataset", "writer" or "reviewer".
- Quote no slur and nothing sexual: describe it ("a slur about her race", "an explicit panel").
- Each reason is different in wording; do not start many with the same words.

## Output
One JSON line per block, in order, for every block: {"id":"...","reason":"..."} . Write each reason yourself.
