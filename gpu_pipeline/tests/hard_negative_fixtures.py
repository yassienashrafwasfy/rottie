"""Stand-ins for configs/hard_negatives_*.json: nine gaps with four items each."""

GAPS = ("medical_words", "gaming_slang", "song_lyrics", "family_talk", "news_quotes",
        "cooking_words", "sport_trash_talk", "old_friends", "fan_fiction")
TOPICS = ("S01", "S02", "S03", "S04", "S05", "S06", "S08", "S09", "S10", "S12", "S13", "S14")
RULES = ("harassment", "A2", "explicit_talk", "adult_promotion", "sex_education", "A1", "flirting", "nudity", "A3")


def hard_negative_items():
    items = []
    for number, gap in enumerate(GAPS):
        for index in range(4):
            position = number * 4 + index
            items.append({
                "id": f"HN{position:03d}", "gap": gap,
                # One item sits on the child safeguarding topic.
                "topic": "S07" if position == 5 else TOPICS[position % len(TOPICS)],
                "rule": RULES[position % len(RULES)],
                "harmless": f"harmless fact {position}", "harmful": f"harmful fact {position}",
                "last_message": f"asks about thing {position}",
            })
    return items
