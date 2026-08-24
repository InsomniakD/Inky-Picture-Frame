#!/usr/bin/env python3
"""Poll the frame's mailbox and act on the commands it finds.

Runs once at every boot, before the slideshow starts. It logs into the frame's
own Gmail account over IMAP and looks for unread messages sent either by the
frame itself or by the authorised address. The *subject* selects the action, and
the attached password protected ZIP carries the payload:

===================  =====================  ===================================
Subject              Archive                Effect
===================  =====================  ===================================
``Remove_PIC``       ``Image_to_del.zip``   Delete the listed pictures
``Image_add``        ``Image_add.zip``      Add pictures to the library
``Delete_&_add``     ``Image_add.zip``      Replace the whole library
``Program_Update``   ``Prog_Update.zip``    Drop in new .py files and reboot
===================  =====================  ===================================

The archive names must stay in step with ``ARCHIVE_NAMES`` in
``Screen_management/frame_mail.py``, which is what produces them.
"""

import glob
import os
import shutil
import ssl
import subprocess
import time
import traceback
import warnings
from os.path import join

import pyminizip
import requests
from imbox import Imbox
from PIL import Image
from inky.inky_uc8159 import Inky

warnings.filterwarnings("ignore", category=DeprecationWarning)

INKY_HOME = "/home/pi/Inky"

DOWNLOAD_FOLDER = f"{INKY_HOME}/DownloadFMail"  # attachments land here, briefly
REMOVE_PIC_FOLD = f"{INKY_HOME}/Remove_pic"     # names of pictures to delete
SAVE_PICFOLD = f"{INKY_HOME}/savepic"           # every picture the frame holds
DIAPFOLD = f"{INKY_HOME}/diapo"                 # not shown yet this cycle
RECENT_PIC = f"{INKY_HOME}/recent"              # already shown this cycle
UPDATE_FOLD = f"{INKY_HOME}/update"             # staging for program updates
PWFILE = f"{INKY_HOME}/ID/maillogin.pwd"        # addresses and passwords
ORDER_FILE = f"{INKY_HOME}/order.txt"           # display history, newest last

IMAP_HOST = "imap.gmail.com"

# The panel needs a moment to finish a refresh before another process drives it.
PANEL_SETTLE_SECONDS = 15


def check_internet():
    """True when the Pi can reach the network."""
    try:
        requests.get("https://www.google.com/", timeout=2)
        return True
    except requests.ConnectionError:
        return False


def wait_for_internet(attempts=20, delay=10):
    """Give the Wi-Fi time to associate after boot. True once it is up."""
    for _ in range(attempts):
        if check_internet():
            return True
        time.sleep(delay)
    return check_internet()


def save_attachments(message, folder):
    """Write every attachment of ``message`` into ``folder``.

    Names collide when several messages carry the same archive, so each batch is
    prefixed with the current file count.
    """
    count = len(os.listdir(folder))
    prefix = "" if count == 0 else f"{count}_"
    for attachment in message.attachments:
        try:
            filename = attachment.get("filename")
            with open(f"{folder}/{prefix}{filename}", "wb") as handle:
                handle.write(attachment.get("content").read())
        except Exception:               # noqa: BLE001 - one bad attachment must
            traceback.print_exc()       # not stop the others from arriving


def collect(mailbox, queries, folder):
    """Mark every message in ``queries`` as read and save its attachments."""
    for query in queries:
        for uid, message in query:
            mailbox.mark_seen(uid)
            save_attachments(message, folder)


def drop_from_order(names):
    """Remove ``names`` from the display history file."""
    with open(ORDER_FILE, "r") as handle:
        lines = handle.readlines()
    with open(ORDER_FILE, "w") as handle:
        for line in lines:
            if line.strip("\n") not in names:
                handle.write(line)


def stop_display_programs(include_button=False):
    """Stop whatever is currently driving the panel, so we can take it over."""
    for program in ("diapo_eink.py", "clean.py", "clear.py"):
        os.system(f"sudo pkill -f {INKY_HOME}/{program}")
    if include_button:
        os.system(f"sudo pkill -f {INKY_HOME}/fonction_button.py")


def show(path):
    """Display a single picture and hand the buttons back to fonction_button."""
    inky = Inky()
    inky.set_image(Image.open(path), saturation=0.5)
    inky.show()
    subprocess.Popen(["sudo", "python3", f"{INKY_HOME}/fonction_button.py"])


os.umask(0)
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
os.makedirs(REMOVE_PIC_FOLD, exist_ok=True)

# Line order matters - see ID/README.md.
with open(PWFILE, "r") as pf:
    pw_lines = [line.rstrip("\n") for line in pf]
    username = pw_lines[0]           # the frame's own address
    authorised_sender = pw_lines[1]  # the only other address allowed to command it
    password = pw_lines[2]           # Gmail app password for the frame account
    passw = pw_lines[3]              # password protecting the ZIP archives

if not wait_for_internet():
    raise SystemExit(0)

# Trust the system CA store rather than a checked-in bundle, so the frame keeps
# working as Google rotates its certificates.
context = ssl.create_default_context()

mailS = Imbox(IMAP_HOST, username=username, password=password, ssl=True,
              ssl_context=context, starttls=False)


def unread(subject):
    """Unread messages with ``subject``, from the frame or the authorised sender."""
    return [mailS.messages(unread=True, sent_from=sender, subject=subject)
            for sender in (username, authorised_sender)]


# --- Remove pictures -------------------------------------------------------
collect(mailS, unread("Remove_PIC"), DOWNLOAD_FOLDER)

for archive in glob.glob(f"{DOWNLOAD_FOLDER}/*Image_to_del.zip"):
    pyminizip.uncompress(archive, passw, REMOVE_PIC_FOLD, 0)
    os.remove(archive)

image_to_r = [f for f in os.listdir(REMOVE_PIC_FOLD)
              if os.path.isfile(join(REMOVE_PIC_FOLD, f))]

if image_to_r:
    drop_from_order(set(image_to_r))
    for name in image_to_r:
        for folder in (SAVE_PICFOLD, DIAPFOLD, RECENT_PIC):
            if os.path.isfile(f"{folder}/{name}"):
                os.remove(f"{folder}/{name}")
        os.remove(join(REMOVE_PIC_FOLD, name))

    stop_display_programs()
    time.sleep(PANEL_SETTLE_SECONDS)
    show(f"{INKY_HOME}/img/images_supr.jpg")

# --- Add pictures ----------------------------------------------------------
collect(mailS, unread("Image_add"), DOWNLOAD_FOLDER)

last_added = None
for archive in glob.glob(f"{DOWNLOAD_FOLDER}/*Image_add.zip"):
    pyminizip.uncompress(archive, passw, DOWNLOAD_FOLDER, 0)
    for jpg in glob.iglob(join(DOWNLOAD_FOLDER, "*.jpg")):
        last_added = os.path.basename(jpg)
        shutil.copy(jpg, join(SAVE_PICFOLD, last_added))
        shutil.move(jpg, join(DIAPFOLD, last_added))
    os.remove(archive)

if last_added:
    stop_display_programs(include_button=True)
    time.sleep(PANEL_SETTLE_SECONDS)
    show(join(SAVE_PICFOLD, last_added))

# --- Program update --------------------------------------------------------
collect(mailS, unread("Program_Update"), DOWNLOAD_FOLDER)

update_archives = glob.glob(f"{DOWNLOAD_FOLDER}/*Prog_Update.zip")
if update_archives:
    mailS.logout()
    os.makedirs(UPDATE_FOLD, exist_ok=True)
    pyminizip.uncompress(update_archives[0], passw, UPDATE_FOLD, 0)

    os.system(f"sudo pkill -f {INKY_HOME}/clean.py")
    os.system(f"sudo pkill -f {INKY_HOME}/diapo_eink.py")

    for script in glob.iglob(join(UPDATE_FOLD, "*.py")):
        shutil.move(script, join(INKY_HOME, os.path.basename(script)))
    os.remove(update_archives[0])

    os.system(f"sudo chmod +x {INKY_HOME}/clean.py")
    os.system(f"sudo chmod +x {INKY_HOME}/diapo_eink.py")

    # An update may ship a one-shot update.py for migrations; run it once.
    if os.path.exists(f"{INKY_HOME}/update.py"):
        os.system(f"sudo chmod +x {INKY_HOME}/update.py")
        exec(open(f"{INKY_HOME}/update.py").read())

    os.system("sudo reboot")
    raise SystemExit(0)

# --- Replace the whole library ---------------------------------------------
collect(mailS, unread("Delete_&_add"), DOWNLOAD_FOLDER)

replacement_archives = glob.glob(f"{DOWNLOAD_FOLDER}/*Image_add.zip")
if replacement_archives:
    os.system(f"sudo pkill -f {INKY_HOME}/diapo_eink.py")

    # Wipe the library before unpacking, so only the new pictures survive.
    for folder in (RECENT_PIC, DIAPFOLD, SAVE_PICFOLD):
        if os.path.exists(folder):
            shutil.rmtree(folder)
        os.mkdir(folder)

    last_added = None
    for archive in replacement_archives:
        pyminizip.uncompress(archive, passw, DOWNLOAD_FOLDER, 0)
        for jpg in glob.iglob(join(DOWNLOAD_FOLDER, "*.jpg")):
            last_added = os.path.basename(jpg)
            shutil.copy(jpg, join(SAVE_PICFOLD, last_added))
            shutil.move(jpg, join(DIAPFOLD, last_added))
        os.remove(archive)

    if last_added:
        stop_display_programs(include_button=True)
        time.sleep(PANEL_SETTLE_SECONDS)
        show(join(SAVE_PICFOLD, last_added))

mailS.logout()
