"""Make a finished picture look like a real upload. The same seed always gives the same result.

The image stage calls apply_look(picture, slot["look"], slot["seed"]) with the look and seed from the pending slot.
"""

from io import BytesIO
from random import Random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter


def jpeg(image, quality):
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return Image.open(BytesIO(buffer.getvalue())).convert("RGB")


def shrink(image, factor):
    width, height = image.size
    small = image.resize((max(1, int(width * factor)), max(1, int(height * factor))), Image.BILINEAR)
    return small.resize((width, height), Image.BILINEAR)


def motion_blur(image, rng):
    # A 5 by 5 line through the middle, along one of four directions.
    line = rng.choice([[(0, 2), (1, 2), (2, 2), (3, 2), (4, 2)], [(2, 0), (2, 1), (2, 2), (2, 3), (2, 4)],
                       [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4)], [(4, 0), (3, 1), (2, 2), (1, 3), (0, 4)]])
    kernel = [1 if (x, y) in line else 0 for y in range(5) for x in range(5)]
    return image.filter(ImageFilter.Kernel((5, 5), kernel, scale=5))


def low_light(image, rng):
    dark = ImageEnhance.Brightness(image).enhance(rng.uniform(.3, .5))
    return ImageEnhance.Color(dark).enhance(.7)


def crop(image, rng):
    width, height = image.size
    left, right = (int(width * rng.uniform(.05, .2)) for _ in range(2))
    top, bottom = (int(height * rng.uniform(.05, .2)) for _ in range(2))
    return image.crop((left, top, width - right, height - bottom))


def screenshot_border(image, rng):
    # A status bar on top and a navigation bar below, as a phone screenshot has.
    width, height = image.size
    top, bottom = max(2, height // 14), max(2, height // 10)
    canvas = Image.new("RGB", (width, height + top + bottom), (24, 24, 28))
    canvas.paste(image, (0, top))
    draw = ImageDraw.Draw(canvas)
    for index in range(3):
        left = max(0, width - (index + 1) * max(3, width // 20))
        draw.rectangle((left, top // 4, min(width - 1, left + max(2, width // 40)), top - top // 4), fill=(210, 210, 210))
    draw.rectangle((width // 3, height + top + bottom // 3, 2 * width // 3, height + top + 2 * bottom // 3), fill=(120, 120, 126))
    return canvas


def resized(image, rng):
    return shrink(image, rng.uniform(.3, .5))


def reshared(image, rng):
    for _ in range(2):
        image = jpeg(shrink(image, .7), rng.randint(35, 50))
    return image


DEFECTS = {
    "none": lambda image, rng: image.copy(),
    "jpeg compression": lambda image, rng: jpeg(image, rng.randint(12, 30)),
    "motion blur": motion_blur,
    "low light": low_light,
    "crop": crop,
    "screenshot border": screenshot_border,
    "downscaled": resized,
    "re-shared twice": reshared,
}


def apply_look(image, look, seed):
    """Apply each defect of look in order. The result is a new RGB image."""
    image = image.convert("RGB")
    for index, defect in enumerate(look):
        image = DEFECTS[defect](image, Random(f"{seed}:{index}:{defect}"))
    return image
