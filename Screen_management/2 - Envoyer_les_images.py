#!/usr/bin/env python3
"""Step 2 - mail the resized pictures to the frame.

Zips everything in ``Image_a_envoyer``, protects the archive with the password
from ``Fichiers_annexes/ID/maillogin.pwd`` and mails it to the frame under the
subject ``Image_add``. The frame adds those pictures to the ones it already
shows; use ``supprimer_tout_et_ajouter.py`` to replace its whole library
instead.

Sent pictures are copied to ``Toutes_les_images``, which is the local record of
what the frame currently holds.
"""

import glob
import os
import shutil
import sys
import time
import warnings
from pathlib import Path

import frame_mail
from messages import t, is_yes, is_ok

warnings.filterwarnings("ignore", category=DeprecationWarning)

SUBJECT = "Image_add"

CURPATH = Path(__file__).parent.resolve()
IMAGE_A_ENVOYER = CURPATH / "Image_a_envoyer"
TOUTES_LES_IMAGES = CURPATH / "Toutes_les_images"
ARCHIVE = frame_mail.zip_folder(CURPATH) / frame_mail.ARCHIVE_NAMES[SUBJECT]

IMAGE_A_ENVOYER.mkdir(exist_ok=True)
TOUTES_LES_IMAGES.mkdir(exist_ok=True)

if not is_ok(input(t("send_intro"))):
    print(t("wrong_answer"))
    time.sleep(10)
    sys.exit(0)
print(t("send_ok"))

pictures = glob.glob(str(IMAGE_A_ENVOYER / "*.jpg"))
if not pictures:
    print(t("send_no_images"))
    time.sleep(10)
    sys.exit(0)

address, app_password, archive_password = frame_mail.load_credentials(CURPATH)

frame_mail.clear_staging(CURPATH)
if not frame_mail.build_archive(pictures, ARCHIVE, archive_password):
    print(t("archive_missing"))
    time.sleep(10)
    sys.exit(1)
print(t("archive_ready"))

if not is_yes(input(t("send_confirm"))):
    print(t("send_cancelled"))
    os.remove(ARCHIVE)
    print(t("archive_deleted"))
    time.sleep(5)
    sys.exit(0)

print(t("send_sending"))
if not frame_mail.send_archive(SUBJECT, ARCHIVE, address, app_password):
    time.sleep(15)
    sys.exit(1)

frame_mail.countdown_delete(ARCHIVE)

# Keep a local copy so Supprimer_les_images.py knows what is on the frame.
for name in os.listdir(IMAGE_A_ENVOYER):
    source = IMAGE_A_ENVOYER / name
    if source.is_file():
        shutil.copy(source, TOUTES_LES_IMAGES / name)
        os.remove(source)

input(t("press_enter_quit"))
sys.exit(0)
