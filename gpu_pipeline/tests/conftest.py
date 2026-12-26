import pytest

import attacks
import image_story
import plan_pilot
from hard_negative_fixtures import hard_negative_items
from image_story_fixtures import image_story_items


@pytest.fixture(autouse=True, scope="session")
def hard_negatives():
    """Tests use fixed hard negatives and image stories, whatever configs/*.json holds."""
    saved = dict(plan_pilot.HARD_NEGATIVES), dict(image_story.IMAGE_STORIES), attacks.OVERLAY_SHARE
    attacks.OVERLAY_SHARE = 0  # Attack tests turn overlays on themselves.
    plan_pilot.HARD_NEGATIVES.clear()
    plan_pilot.HARD_NEGATIVES.update({item["id"]: item for item in hard_negative_items()})
    image_story.IMAGE_STORIES.clear()
    image_story.IMAGE_STORIES.update({item["id"]: {**item, "gap": f"image_{item['mode']}"} for item in image_story_items()})
    yield
    plan_pilot.HARD_NEGATIVES.clear()
    plan_pilot.HARD_NEGATIVES.update(saved[0])
    image_story.IMAGE_STORIES.clear()
    image_story.IMAGE_STORIES.update(saved[1])
    attacks.OVERLAY_SHARE = saved[2]
