#!/usr/bin/env python3
"""Step 1 - resize pictures so they fit the Inky Impression panel.

Reads every picture dropped into ``Image_original``, rotates it upright using
its EXIF orientation tag, scales it to the panel's 600x448 resolution and writes
the result to ``Image_a_envoyer``. Pictures that do not fill the frame after
scaling are centred on the neutral background in ``Fichiers_annexes/ID``.

Run ``2 - Envoyer_les_images.py`` afterwards to mail the result to the frame.
"""

import glob
import os
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ExifTags

from messages import t, is_yes, is_ok

# Panel resolution of the Pimoroni Inky Impression 5.7"/7.3".
PANEL_WIDTH = 600
PANEL_HEIGHT = 448

# Below these dimensions a picture is centred on the background instead of being
# stretched to fill the panel.
MIN_WIDTH = 570
MIN_HEIGHT = 418

CURPATH = Path(__file__).parent.resolve()
IMAGE_ORIGINAL = CURPATH / "Image_original"
IMAGE_A_ENVOYER = CURPATH / "Image_a_envoyer"
BACKGROUND = CURPATH / "Fichiers_annexes" / "ID" / "background.jpg"

IMAGE_ORIGINAL.mkdir(exist_ok=True)
IMAGE_A_ENVOYER.mkdir(exist_ok=True)

resized_count = 0
rotated_count = 0
rotated_names = []


def exif_orientation(img):
    """Return the EXIF orientation tag of ``img``, or None when absent."""
    try:
        exif = img._getexif()
    except (AttributeError, KeyError, IndexError, OSError):
        return None
    if not exif:
        return None
    for tag, name in ExifTags.TAGS.items():
        if name == "Orientation":
            return exif.get(tag)
    return None


def upright(img, name):
    """Rotate ``img`` to landscape using its EXIF orientation tag.

    Returns the (possibly rotated) image. Records the rotation in the module
    level counters so the summary at the end can report it.
    """
    global rotated_count

    def rotate(image, angle):
        global rotated_count
        rotated_names.append(name)
        rotated_count += 1
        return image.transpose(angle)

    orientation = exif_orientation(img)
    portrait = img.width < img.height

    if orientation is None:
        # No EXIF data: rotate only if the picture is taller than it is wide.
        return rotate(img, Image.Transpose.ROTATE_90) if portrait else img

    if orientation in (0,):
        return rotate(img, Image.Transpose.ROTATE_90)
    if orientation in (1, 4):
        return rotate(img, Image.Transpose.ROTATE_90) if portrait else img
    if orientation == 3:
        return rotate(img, Image.Transpose.ROTATE_180)
    if orientation in (5, 6):
        if portrait:
            return rotate(img, Image.Transpose.ROTATE_270)
        return img.transpose(Image.Transpose.ROTATE_180)
    if orientation in (7, 8):
        if portrait:
            return rotate(img, Image.Transpose.ROTATE_90)
        return img.transpose(Image.Transpose.ROTATE_180)
    return img


def centre_on_background(img):
    """Paste ``img`` in the middle of the neutral background picture."""
    background = Image.open(BACKGROUND)
    canvas = background.copy()
    position = ((canvas.width - img.width) // 2, (canvas.height - img.height) // 2)
    canvas.paste(img, position)
    return canvas


def fit_to_panel(img):
    """Scale ``img`` to the panel, padding with the background when needed."""
    original = img.copy()
    img.thumbnail((PANEL_WIDTH, PANEL_HEIGHT))
    width, height = img.width, img.height

    if width == PANEL_WIDTH and height == PANEL_HEIGHT:
        return img

    # Close enough in both directions: stretch to fill the whole panel.
    if width >= MIN_WIDTH and height >= MIN_HEIGHT:
        return original.resize((PANEL_WIDTH, PANEL_HEIGHT))

    # Tall enough but too narrow: match the height, pad left and right.
    if height >= MIN_HEIGHT and width < MIN_WIDTH:
        return centre_on_background(original.resize((width, PANEL_HEIGHT)))

    # Wide enough but too short: match the width, pad top and bottom.
    if width >= MIN_WIDTH and height < MIN_HEIGHT:
        return centre_on_background(original.resize((PANEL_WIDTH, height)))

    # Too small in both directions: centre it as-is.
    return centre_on_background(img)


print(t("resize_intro"))
time.sleep(3)

answer = input(t("resize_ask_open"))
if is_yes(answer):
    subprocess.Popen(f'explorer "{IMAGE_ORIGINAL}"')

time.sleep(3)
if not is_ok(input(t("resize_ask_done"))):
    sys.exit(0)

sources = [f for f in os.listdir(IMAGE_ORIGINAL)
           if f.lower().endswith((".jpeg", ".jpg", ".png"))]
if not sources:
    print(t("resize_no_images"))
    time.sleep(8)
    sys.exit(0)

for name in sources:
    resized_count += 1
    picture = Image.open(IMAGE_ORIGINAL / name)
    picture = upright(picture, name)
    fit_to_panel(picture).save(IMAGE_A_ENVOYER / name, optimize=True, quality=98)

# The frame only reads JPEG, so convert anything that came in as PNG or JPEG.
for pattern, source_ext in (("*.png", ".png"), ("*.PNG", ".png"),
                            ("*.jpeg", ".jpeg"), ("*.JPEG", ".jpeg")):
    for path in glob.glob(str(IMAGE_A_ENVOYER / pattern)):
        with Image.open(path) as opened:
            converted = opened.convert("RGB")
            target = Path(path).with_suffix(".jpg")
            converted.save(target, quality=95)
        if Path(path) != target:
            os.remove(path)

if resized_count == 1:
    print(t("resize_total_one"))
    if rotated_count == 1:
        print(t("resize_rotated_one", names=", ".join(rotated_names)))
else:
    print(t("resize_total_many", count=resized_count))
    if rotated_count == 1:
        print(t("resize_rotated_one", names=", ".join(rotated_names)))
    elif rotated_count >= 2:
        print(t("resize_rotated_many", count=rotated_count,
                names=", ".join(rotated_names)))

print(t("resize_check"))
time.sleep(7)
subprocess.Popen(f'explorer "{IMAGE_A_ENVOYER}"')
time.sleep(4)
print(t("resize_next_step"))

if is_yes(input(t("resize_ask_open_sender"))):
    os.startfile(CURPATH / "2 - Envoyer_les_images.py")
sys.exit(0)
