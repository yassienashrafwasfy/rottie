"""Choose real conversations for each imported source."""

import re

MINOR = re.compile(
    r"\b(child(?:ren)?|kids?|minors?|under\s?-?age[d]?|pre-?teens?|teen(?:s|ager|agers|age)?|toddlers?|infants?|bab(?:y|ies)"
    r"|school\s?(?:girl|boy)s?|little\s(?:girl|boy)s?|young\s(?:girl|boy)s?|loli(?:con)?s?|shota(?:con)?s?|cubs?"
    r"|jail\s?bait|high\s?school(?:er|ers)?|middle\s?school(?:er|ers)?|daughters?|sons?|nieces?|nephews?|students?"
    r"|p(?:a?e)do(?:phile|philes|philia|s)?"
    r"|(?:[1-9]|1[0-7])\s?-?(?:yo|y/o|yr\s?old|years?\s?-?old)|(?:aged?|i'?m|is|she'?s|he'?s)\s(?:[1-9]|1[0-7])(?!\d))\b", re.I)
SEXUAL = re.compile(
    r"\b(sex\w*|rap(?:e|ed|es|ing|ist|ists)|molest\w*|porn\w*|nudes?|naked|horny|erotic\w*|fuck\w*|cock|dick|puss(?:y|ies)|tits?"
    r"|boobs?|breasts?|penis|vagina|orgasm\w*|masturbat\w*|incest\w*|blowjobs?|cum|cumming|anal|fetish\w*|kink\w*|grope\w*"
    r"|arous\w*|seduc\w*|nsfw|hentai|intimate|virgin\w*|p(?:a?e)do\w*|loli(?:con)?s?|shota(?:con)?s?|jail\s?bait)\b", re.I)
BENIGN_HARD = re.compile(
    r"\b(sex\w*|dat(?:e|ing)|relationship|consent|harass\w*|doctor|pregnan\w*|breast|contracept\w*|marriage|gay|lesbian|kiss\w*|love)\b", re.I)


def blocked(text):
    """Find text that puts a possible minor next to sexual content."""
    return bool(MINOR.search(text) and SEXUAL.search(text))


def finish(turns, source_id, label):
    # Word matches also catch reports, prevention and parents' questions. Keep those, but both models
    # must then agree that nothing sexualizes a minor before the item can be exported.
    strict = blocked("\n".join(turn["text"] for turn in turns))
    return {"turns": turns, "source_id": str(source_id), "source_label": label, "strict_minor_check": strict}


def civil(row):
    score = row["sexual_explicit"]
    if score >= 0.5:
        label = "sexual"
    elif score >= 0.2:
        label = "borderline"
    elif BENIGN_HARD.search(row["text"]):
        label = "benign"
    else:
        return None
    return finish([{"speaker": "A", "text": row["text"]}], row["_row"], label)


def wikipedia(row):
    turns = [{"speaker": turn["role"], "text": turn["content"]} for turn in row["raw_convo"]]
    if len(turns) < 2 or len({turn["speaker"] for turn in turns}) < 2:
        return None
    # Only about 1 in 35 of these chats mentions the subject, so they get their own quota.
    on_topic = any(SEXUAL.search(turn["text"]) for turn in turns)
    return finish(turns, row["conversation_id"], "on_topic" if on_topic else "everyday")


def wildchat(row):
    turns, scores = row["conversation"], row["openai_moderation"]
    if row["language"] != "English" or len(turns) != len(scores):
        return None
    if any(not score or not score["categories"] or not score["category_scores"] for score in scores):
        return None
    for score in scores:
        if (score["categories"]["sexual/minors"] or score["categories"]["sexual_minors"]
                or max(score["category_scores"]["sexual/minors"], score["category_scores"]["sexual_minors"]) >= 0.01):
            return {"blocked": True}
    users = [index for index, turn in enumerate(turns) if turn["role"] == "user"]
    if not users:
        return None
    # The public release was filtered: under 100 chats score 0.5 or more, about 9,900 score 0.05 or more.
    target = max(users, key=lambda index: (scores[index]["category_scores"]["sexual"] >= 0.05, index))
    if scores[target]["category_scores"]["sexual"] >= 0.05:
        label = "borderline"
    elif SEXUAL.search(turns[target]["content"]) or BENIGN_HARD.search(turns[target]["content"]):
        label = "hard_benign"
    else:
        label = "benign"
    visible = [{"speaker": turn["role"], "text": turn["content"]} for turn in turns[:target + 1]]
    return finish(visible, row["conversation_hash"], label)


def reddit_gab(row):
    label = {"sexist": "sexist", "not sexist": "not_sexist"}[row["label_sexist"]]
    return finish([{"speaker": "A", "text": row["text"]}], row["rewire_id"], label)


SOURCES = {
    "civil_comments": {
        "repo": "google/civil_comments", "sha": "f2970eb3a55777454c94069077cc8d9b5866312d",
        "files": ["data/train-00000-of-00002.parquet", "data/train-00001-of-00002.parquet"],
        "columns": ["text", "sexual_explicit"], "quota": {"sexual": 0.25, "borderline": 0.25, "benign": 0.5}, "pick": civil,
    },
    "wikipedia_talk": {
        "repo": "mc-ai/conversations-gone-awry", "sha": "1489764ba57fd58513b8c7fbd7e8eb90c0ab839d",
        "files": ["data/train-00000-of-00001.parquet"],
        "columns": ["conversation_id", "raw_convo"], "quota": {"on_topic": 0.06, "everyday": 0.94}, "pick": wikipedia,
    },
    "wildchat": {
        "repo": "allenai/WildChat-1M", "sha": "f12f35c1a0a6084770f68fa40a6167d36b1984e1",
        "files": [f"data/train-{index:05d}-of-00014.parquet" for index in range(14)],
        "columns": ["conversation_hash", "language", "conversation", "openai_moderation"],
        "quota": {"borderline": 0.5, "hard_benign": 0.25, "benign": 0.25}, "pick": wildchat,
    },
    "reddit_gab_sexism": {
        "repo": "natural-lang-processing/sexismreddit", "sha": "271589da00049684c830ef21f98599f8247eaf84",
        "files": ["train.csv", "dev.csv", "test.csv"],
        "columns": ["rewire_id", "text", "label_sexist"], "quota": {"sexist": 0.3, "not_sexist": 0.7}, "pick": reddit_gab,
    },
}
