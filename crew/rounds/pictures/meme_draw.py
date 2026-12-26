"""Invented text on blank templates and code-made meme formats. Boxes are (left, top, right, bottom) as shares of the picture."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import textwrap
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BAND = [("caption above the picture", None)]
TOP_BOTTOM = [("top line", (.03, .02, .97, .22)), ("bottom line", (.03, .78, .97, .98))]
RIGHT_HALF = [("top right: the thing turned down or plain version", (.52, .04, .97, .46)), ("bottom right: the thing liked or fancy version", (.52, .54, .97, .96))]
LAYOUTS = {
    "181913649": RIGHT_HALF, "178591752": RIGHT_HALF,
    "93895088": [(f"left panel {n + 1}, {s} idea", (.02, n / 4 + .02, .48, n / 4 + .23)) for n, s in enumerate(["plain", "better", "wild", "absurd"])],
    "195515965": [(f"left panel {n + 1}, step {n + 1}", (.02, n / 4 + .02, .48, n / 4 + .23)) for n in range(4)],
    "226297822": [(f"left of panel {n + 1}: {s}", (.02, n / 3 + .03, .48, n / 3 + .3)) for n, s in enumerate(["panic", "calm", "panic again"])],
    "188390779": [("over the woman", (.02, .02, .48, .27)), ("over the cat", (.52, .02, .98, .27))],
    "247375501": [("under the big strong dog", (.02, .76, .48, .98)), ("under the small weak dog", (.52, .76, .98, .98))],
    "87743020": [("left button", (.07, .09, .43, .21)), ("right button", (.46, .05, .76, .16)), ("the sweating person", (.05, .84, .95, .98))],
    "112126428": [("the other woman passing by", (.08, .68, .36, .84)), ("the man looking back", (.45, .52, .68, .68)), ("the partner he ignores", (.68, .62, .96, .78))],
    "309868304": [("what I get", (.02, .22, .47, .38)), ("what you get", (.53, .22, .98, .38))],
    "100777631": [("the man", (.18, .24, .5, .36)), ("the butterfly", (.62, .08, .97, .22)), ("bottom question", (.08, .84, .92, .98))],
    "129242436": [("the sign, a claim", (.42, .62, .88, .86))],
    "61579": TOP_BOTTOM, "61520": TOP_BOTTOM, "91538330": TOP_BOTTOM, "102156234": TOP_BOTTOM,
}
WIDTH = 700


def layout(template):
    return LAYOUTS.get(template, BAND)


def font(size):
    return ImageFont.truetype(FONT, size)


def fit(draw, text, width, height, most=54, least=15):
    """(wrapped text, font) that fits the box. Raises when even the smallest size does not."""
    for size in range(most, least - 1, -1):
        face = font(size)
        for chars in range(max(6, int(width / (size * .5))), 5, -1):
            wrapped = textwrap.fill(text, chars, break_long_words=False)
            box = draw.multiline_textbbox((0, 0), wrapped, font=face, stroke_width=2)
            if box[2] - box[0] <= width and box[3] - box[1] <= height:
                return wrapped, face
    raise ValueError(f"text does not fit: {text!r}")


def put(picture, text, box, fill="white", stroke="black"):
    draw = ImageDraw.Draw(picture)
    w, h = picture.size
    l, t, r, b = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    wrapped, face = fit(draw, text, r - l, b - t)
    draw.multiline_text(((l + r) / 2, (t + b) / 2), wrapped, font=face, fill=fill, anchor="mm", align="center",
                        stroke_width=2 if stroke else 0, stroke_fill=stroke)


def sized(picture):
    return picture.convert("RGB").resize((WIDTH, round(picture.height * WIDTH / picture.width)))


def banded(picture, text):
    out = Image.new("RGB", (picture.width, picture.height + 150), "white")
    out.paste(picture, (0, 150))
    put(out, text, (.03, 6 / out.height, .97, 144 / out.height), "black", None)
    return out


def template(path, number, texts):
    picture = sized(Image.open(path))
    spots = layout(number)
    assert len(texts) == len(spots), f"{number}: {len(spots)} boxes wanted"
    if spots == BAND:
        return banded(picture, texts[0])
    for text, (_, box) in zip(texts, spots):
        put(picture, text, box)
    return picture


def deep_fried(picture):
    small = picture.resize((picture.width * 3 // 5, picture.height * 3 // 5))
    for enhancer, amount in ((ImageEnhance.Color, 3.2), (ImageEnhance.Contrast, 1.9), (ImageEnhance.Sharpness, 6)):
        small = enhancer(small).enhance(amount)
    small.save(buffer := __import__("io").BytesIO(), "JPEG", quality=9)
    return Image.open(buffer).convert("RGB").resize(picture.size)


def demotivational(picture, title, line):
    picture = sized(picture)
    picture.thumbnail((600, 600))
    out = Image.new("RGB", (WIDTH, picture.height + 250), "black")
    left = (WIDTH - picture.width) // 2
    ImageDraw.Draw(out).rectangle((left - 6, 44, left + picture.width + 5, 55 + picture.height), outline="white", width=3)
    out.paste(picture, (left, 50))
    base = picture.height + 70
    put(out, title.upper(), (.04, base / out.height, .96, (base + 85) / out.height), "white", None)
    put(out, line, (.08, (base + 90) / out.height, .92, (base + 165) / out.height), "white", None)
    return out


def advert(headline, small_print, button):
    out = Image.new("RGB", (WIDTH, 800), (255, 214, 10))
    draw = ImageDraw.Draw(out)
    draw.rectangle((30, 30, 670, 770), outline=(200, 30, 30), width=10)
    put(out, headline, (.08, .08, .92, .5), (200, 30, 30), None)
    put(out, small_print, (.1, .53, .9, .72), "black", None)
    draw.rounded_rectangle((150, 620, 550, 725), 30, fill=(200, 30, 30))
    put(out, button, (.24, .785, .76, .895), "white", None)
    return out


def text_only(text):
    out = Image.new("RGB", (WIDTH, 500), (24, 26, 32))
    put(out, text, (.07, .1, .93, .9), "white", None)
    return out
