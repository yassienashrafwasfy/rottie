"""Checks for the spam picture templates. The drawing tests skip when Playwright, Chromium or the fonts are missing."""
import copy
import json
import re

import pytest
import render

PAIRS = render.load_pairs()
ITEMS = [(pair, item) for pair in PAIRS for item in pair["items"]]
NAMES = [item["id"] for _, item in ITEMS]


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    if not all((render.FONTS / name).is_file() for name in json.loads((render.HERE / "fonts.json").read_text(encoding="utf-8"))):
        pytest.skip("run render.py once to download the fonts")
    with sync_api.sync_playwright() as play:
        try:
            chromium = play.chromium.launch()
        except sync_api.Error:
            pytest.skip("Chromium does not start here")
        yield chromium
        chromium.close()


def test_slot_file_is_clean():
    assert render.slot_problems(PAIRS) == []


@pytest.mark.parametrize("text", ["claim at quillmark-drop.com/now", "https://dlscord-gift.gg", "discord.com/nitro"])
def test_real_address_in_a_scam_is_refused(text):
    pairs = copy.deepcopy(PAIRS[:1])
    pairs[0]["items"][0]["slots"]["link"] = text
    assert any("is not a .example address" in problem for problem in render.slot_problems(pairs))


@pytest.mark.parametrize("index,brand_kind", [(0, "real_name"), (1, "lookalike")])
def test_brand_kind_must_fit_the_picture(index, brand_kind):
    pairs = copy.deepcopy(PAIRS[:1])
    pairs[0]["items"][index]["brand_kind"] = brand_kind
    assert any("does not go with" in problem for problem in render.slot_problems(pairs))


@pytest.mark.parametrize("path", sorted((render.HERE / "templates").rglob("*.html")), ids=lambda path: path.name)
def test_template_cannot_work_as_a_web_page(path):
    html = path.read_text(encoding="utf-8")
    assert not re.search(r"<\s*(script|form|input|button|a|iframe|meta\s+http-equiv)\b|\son\w+\s*=|https?://", html, re.I)


@pytest.mark.parametrize("pair,item", ITEMS, ids=NAMES)
def test_every_picture_draws(browser, pair, item):
    image, text = render.draw(browser, pair, item)
    width, height, scale = render.SIZES[pair["style"]["layout"]]
    assert image.size == (width * scale, height * scale)
    assert len(text) > 5


@pytest.mark.parametrize("pair", {pair["template"]: pair for pair in PAIRS}.values(), ids=lambda pair: pair["template"])
def test_same_seed_gives_the_same_picture(browser, pair):
    first, second = (render.wear(render.draw(browser, pair, pair["items"][0])[0], pair) for _ in range(2))
    assert first.tobytes() == second.tobytes()


def test_unknown_slot_is_refused(browser):
    pair = copy.deepcopy(PAIRS[0])
    pair["items"][0]["slots"]["extra"] = "never shown"
    with pytest.raises(ValueError, match="no such slot: extra"):
        render.draw(browser, pair, pair["items"][0])


def test_empty_slot_is_refused(browser):
    pair = copy.deepcopy(PAIRS[0])
    pair["items"][0]["slots"]["deadline"] = ""
    with pytest.raises(ValueError, match="empty slot: deadline"):
        render.draw(browser, pair, pair["items"][0])


@pytest.mark.parametrize("slot", ["card_value", "headline"])
def test_text_that_does_not_fit_is_refused(browser, slot):
    pair = copy.deepcopy(PAIRS[0])
    pair["items"][0]["slots"][slot] = "A prize name that is much too long " * 6
    with pytest.raises(ValueError, match="cut off|overlap|under a shape"):
        render.draw(browser, pair, pair["items"][0])
