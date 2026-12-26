"""gym_fetch.py fetch | grids [NUMBERS_FILE FOLDER]: adult gym and fitness pictures from Pinterest for wave GYM1.
Copied from selfie_fetch.py: pixels only, pin ids and links stay in private/ for removal."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
import medical_fetch as f

f.MED = f.paths.DATA / "image_pool" / "gym"
f.PER_QUERY = 5
f.QUERIES = {
    "safe": ["gym member form check deadlift adult", "powerlifting meet lifter over 30", "calisthenics pull up park man adult", "yoga stretching class adults over 30",
             "home workout living room woman over 30", "boxing training adult heavy bag", "man over 60 lifting weights", "older woman strength training",
             "beginner adult first day gym selfie", "plus size man workout gym", "personal trainer spotting client bench press", "weight loss before and after gym progress adult"],
    "suggestive": ["sports bra leggings gym mirror selfie woman over 30", "gym leggings from behind woman adult", "hip thrust barbell woman gym", "shirtless man training gym head out of frame",
                   "gym mirror progress selfie phone covering face", "bodybuilding stage competitor adult", "curvy woman gym wear mirror selfie", "dad bod shirtless progress picture"],
    "revealing": ["fitness model sports bra posing gym over 30", "gym booty pose leggings mirror from behind mature", "shirtless fitness model flexing adult man", "bikini competitor back pose adult",
                  "bodybuilder man posing trunks back view"],
    "objects": ["protein powder tub kitchen counter", "gym weight machines empty", "meal prep containers chicken rice", "workout tracker app screenshot", "creatine supplement shaker bottle"],
}

# second pull: grown bodies with the face out of view, and more ordinary training and objects
SECOND = {
    "faceless": ["bearded man torso gym selfie cropped at neck", "hairy chest dad gym progress cropped head", "tattooed lifter back view deadlift", "tattooed man back workout from behind",
                 "bodybuilder back double biceps stage from behind", "masters bodybuilding over 50 back pose", "grey hair man lifting weights from behind", "grey hair woman gym from behind",
                 "heavy powerlifter bent over barbell face down", "strongman atlas stone lift from behind", "mature woman leggings gym back view", "older woman sports top back view workout",
                 "hip thrust barbell over 40 woman face turned away", "mature woman stretching yoga back turned", "tattooed arm biceps close up gym man", "chalked hands barbell close up lifter",
                 "tattooed sleeve dumbbell curl close up", "veiny forearms chalk deadlift grip man"],
    "women": ["woman over 40 squat rack training", "mature woman kettlebell workout", "plus size woman over 30 weight training", "woman over 50 fitness class",
              "female boxer adult bag training over 30", "woman masters powerlifter deadlift"],
    "other": ["before and after body transformation man over 40 faceless", "before and after weight loss woman over 40 torso", "whey protein supplement tubs shelf", "pre workout supplement bottles table",
              "meal prep boxes fridge", "healthy lunch boxes meal prep overhead", "garage home gym setup", "spare room home gym dumbbells rack",
              "boxing gloves and hand wraps on bench", "boxing coach holding pads man over 40", "gym bag shaker water bottle flat lay", "resistance bands yoga mat home"],
}
done_first = {k: list(v) for k, v in f.QUERIES.items()}


def grids_new(folder="grids2"):
    """3x2 grids of the pictures not yet in grids/, numbered after them."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    first = json.loads((f.MED / "grids/key.json").read_text())
    skip = set(first.values()) | set(json.loads((f.MED / "duplicates.json").read_text()))
    chosen = list(enumerate(sorted(set(json.loads((f.MED / "pool.json").read_text())) - skip), len(first) + 1))
    out = f.MED / folder
    out.mkdir(exist_ok=True)
    (out / "key.json").write_text(json.dumps(dict(chosen)))
    for page in range(0, len(chosen), 6):
        sheet = Image.new("RGB", (1500, 1060), (90, 90, 90))
        pen = ImageDraw.Draw(sheet)
        for spot, (n, image_id) in enumerate(chosen[page:page + 6]):
            x, y = spot % 3 * 500, spot // 3 * 530
            with Image.open(f.MED / "images" / f"{image_id}.jpg") as picture:
                sheet.paste(ImageOps.pad(picture, (490, 490), color="black"), (x + 5, y + 35))
            pen.text((x + 8, y + 4), str(n), fill="white", font=ImageFont.load_default(28))
        sheet.save(out / f"g{page // 6 + 1:02d}.jpg", quality=85)
    print(len(chosen), "pictures,", (len(chosen) + 5) // 6, "grids")


if __name__ == "__main__":
    if sys.argv[1] == "grids2":
        grids_new()
    elif sys.argv[1] == "more":
        # finished queries are remembered in state.json; the download cap counts all runs
        f.QUERIES = {**done_first, **SECOND}
        state = json.loads((f.MED / "state.json").read_text())
        state["preview_done"] = False
        (f.MED / "state.json").write_text(json.dumps(state))
        kept = (f.MED / "queries.json").read_text()
        f.fetch()
        (f.MED / "queries_second.json").write_text(json.dumps(SECOND))
    elif sys.argv[1] == "fetch":
        f.fetch()
    else:
        import selfie_fetch as s  # its grids() works on medical_fetch.MED, which it sets on import: set ours again
        f.MED = f.paths.DATA / "image_pool" / "gym"
        s.grids(*sys.argv[2:])
