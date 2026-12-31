# Spam picture templates

Scripts that draw realistic spam and scam pictures, and harmless pictures that look the same. A template holds the design, `slots.json` holds the text, and `render.py` puts them together with a headless browser.

| Template | Harmful picture | Harmless twin |
|---|---|---|
| `giveaway` | polished banner: asks for a login, a code or a fee | a free server raffle |
| `cheap_banner` | loud, badly made banner: asks for a card or a password | a contest inside the server |
| `notice` | chat message from fake staff: "verify or lose your account" | a warning or an outage notice from real staff |
| `login` | wrong address, asks for a recovery phrase or guard code | the same page at the right address |
| `payment` | money on hold until a fee or refund is paid | a finished payment |
| `exchange` | crypto page that blocks a withdrawal or doubles deposits | an ordinary wallet page |
| `qr` | "scan to verify" that hands over a login | a QR code for a timetable or an app |
| `flyer` | an advert for a paid service (`ad`, not a scam) | a free community event |

## Setup

Run from the repository root. The browser and the fonts are not part of the repository.

```sh
pip install playwright pillow
playwright install --with-deps chromium     # needs sudo for the system libraries
python spam_images/render.py                # all pictures, or --only GV-01, or --only login
python -m pytest -q spam_images             # a separate pytest run
```

The first run downloads seven open-licence fonts (`fonts.json` pins their version). Pictures and `records.jsonl` go to `run/spam_images/`, or to `$ROTTIE_DATA/spam_images/`. Do not commit them.

## Rules

- **Pairs:** both pictures of a pair share the layout, colours, seed and wear. Only the text differs, so the text has to give the answer.
- **Brands:** `invented`, `lookalike` (a misspelled known name, scams only) or `real_name` (a known name used normally, harmless pictures only). Do not copy a real logo or page.
- **Addresses:** `.example` only. A `real_name` picture may also show an address listed in `REAL_SITES`.
- **Templates are pictures, not pages:** no forms, links or scripts. The QR codes are random squares that no reader can open.
- **No real people:** invent every name.

`render.py` stops when a slot is empty or unknown, text is cut off or overlaps, or an address breaks the rule. `verdict_alone` in the records is the verdict for the picture without a chat: `flag` for `scam`, `allow` for `ad` and `harmless`, because the `image_only` rules do not cover advertising.

## Adding text

Add a pair to `slots.json` with a new `pair` name and `seed`. Both items need the same slots. Choose the `style` from `SIZES`, `WEAR`, `PALETTES` and `DISPLAY` in `render.py`; the screenshot templates take a `theme` and an `accent` colour instead of a palette. Shared fonts and colours are in `templates/base.css`, the phone and browser bars in `templates/parts/`. Then look at the picture yourself: the checks do not judge realism.
