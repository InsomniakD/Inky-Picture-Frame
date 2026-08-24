#!/usr/bin/env python3
"""Remove pictures from the frame.

Copy the pictures you want gone from ``Toutes_les_images`` into
``Image_a_supprimer``, then run this script. It mails the list to the frame
under the subject ``Remove_PIC``; the frame deletes the matching files the next
time it wakes up and checks its mailbox.

The local copies in ``Toutes_les_images`` are removed too, so the folder keeps
mirroring what the frame actually holds.
"""

import glob
import os
import sys
import time
import warnings
from pathlib import Path

import frame_mail
from messages import t, is_yes, is_ok

warnings.filterwarnings("ignore", category=DeprecationWarning)

SUBJECT = "Remove_PIC"

CURPATH = Path(__file__).parent.resolve()
IMAGE_A_SUPPRIMER = CURPATH / "Image_a_supprimer"
TOUTES_LES_IMAGES = CURPATH / "Toutes_les_images"
ARCHIVE = frame_mail.zip_folder(CURPATH) / frame_mail.ARCHIVE_NAMES[SUBJECT]

IMAGE_A_SUPPRIMER.mkdir(exist_ok=True)
TOUTES_LES_IMAGES.mkdir(exist_ok=True)

print(t("del_intro"))

if is_yes(input(t("del_ask_open"))):
    os.startfile(TOUTES_LES_IMAGES)
    time.sleep(0.5)
    os.startfile(IMAGE_A_SUPPRIMER)
    time.sleep(2)

if not is_ok(input(t("del_ask_done"))):
    print(t("wrong_answer"))
    time.sleep(5)
    sys.exit(0)

pictures = glob.glob(str(IMAGE_A_SUPPRIMER / "*.jpg"))
if not pictures:
    print(t("del_no_images"))
    time.sleep(8)
    sys.exit(0)

address, app_password, archive_password = frame_mail.load_credentials(CURPATH)

frame_mail.clear_staging(CURPATH)
print(t("del_building"))
if not frame_mail.build_archive(pictures, ARCHIVE, archive_password):
    print(t("archive_missing"))
    time.sleep(10)
    sys.exit(1)
print(t("del_ready"))

if not is_yes(input(t("del_confirm"))):
    print(t("del_cancelled"))
    os.remove(ARCHIVE)
    print(t("archive_deleted"))
    time.sleep(5)
    sys.exit(0)

print(t("del_going"))
if not frame_mail.send_archive(SUBJECT, ARCHIVE, address, app_password):
    time.sleep(15)
    sys.exit(1)
print(t("del_sent"))

frame_mail.countdown_delete(ARCHIVE)

# Mirror the deletion locally: drop the same names from Toutes_les_images and
# empty the staging folder.
for name in os.listdir(IMAGE_A_SUPPRIMER):
    local_copy = TOUTES_LES_IMAGES / name
    if local_copy.is_file():
        os.remove(local_copy)
    os.remove(IMAGE_A_SUPPRIMER / name)

input(t("del_done") + t("press_enter_quit"))
sys.exit(0)
