#!/usr/bin/env python3
"""Boot program: show one picture, then hand the buttons over.

Runs once each time the Witty Pi wakes the board. It syncs the clock, books the
next wake-up/shutdown pair, shows a picture, and then blocks on ``signal.pause()``
so the buttons stay live until the board powers down.

The frame is asleep most of the time, so almost all of its "runtime" is really
this program starting up, drawing once, and waiting.
"""

import os
import shutil
import signal
import subprocess
import time
from threading import Thread

import RPi.GPIO as GPIO
from PIL import Image
from inky.inky_uc8159 import Inky

from frame_buttons import BUTTONS, INKY_HOME, Slideshow

SCHEDULES = f"{INKY_HOME}/schedules"

# Before this hour the frame goes back to sleep until morning instead of
# continuing its short wake/sleep cycle.
NIGHT_HOUR = 5

# order.txt is trimmed once it passes this many lines, to keep the history file
# from growing without bound on a frame that runs for years.
ORDER_MAX_LINES = 25
ORDER_KEEP_LINES = 15

os.umask(0)

subprocess.call(f"{SCHEDULES}/syncTime.sh")
current_hour = int(time.strftime("%H", time.localtime()))

if current_hour < NIGHT_HOUR:
    # Middle of the night: sleep until morning and clear the panel first, so it
    # does not sit on one image for hours and ghost.
    subprocess.Popen(f"{SCHEDULES}/add_startup_shutdown_night.sh")
    exec(open(f"{INKY_HOME}/clean.py").read())
else:
    subprocess.Popen(f"{SCHEDULES}/add_startup_shutdown_3min_15min.sh")

# An "image_spe" folder overrides the slideshow entirely: used for one-off
# messages (birthdays and the like) dropped in by a program update.
if os.path.isdir(f"{INKY_HOME}/image_spe"):
    exec(open(f"{INKY_HOME}/image_spe/message_spe.py").read())
    raise SystemExit(0)

# Every sixth wake-up, blank the panel to stop ghosting building up.
with open(f"{INKY_HOME}/cycle.txt", "r") as handle:
    raw_cycle = handle.readline().strip()

cycle = int(raw_cycle) if raw_cycle else 0
with open(f"{INKY_HOME}/cycle.txt", "w") as handle:
    if cycle < 5:
        handle.write(str(cycle + 1))
    else:
        if cycle == 5:
            exec(open(f"{INKY_HOME}/clear.py").read())
        handle.write("0")

inky = Inky()
GPIO.setmode(GPIO.BCM)
GPIO.setup(BUTTONS, GPIO.IN, pull_up_down=GPIO.PUD_UP)

save = f"{INKY_HOME}/savepic"
diapo = f"{INKY_HOME}/diapo"
recent = f"{INKY_HOME}/recent"

if len(os.listdir(save)) == 0:
    with Image.open(f"{INKY_HOME}/img/no_image.jpg") as blank:
        inky.set_image(blank, saturation=0.5)
        inky.show()
    raise SystemExit(0)


def rebuild_cycle_folders():
    """Recreate diapo/recent from savepic after a folder went missing."""
    for folder in (diapo, recent):
        if os.path.exists(folder):
            shutil.rmtree(folder)
        os.mkdir(folder)
    for name in os.listdir(save):
        source = os.path.join(save, name)
        if os.path.isfile(source):
            shutil.copy(source, diapo)


if not os.path.exists(diapo) or not os.path.exists(recent):
    rebuild_cycle_folders()

slideshow = Slideshow(inky, GPIO, home=INKY_HOME)
slideshow.show_new_picture()

# Trim the history once it grows too long, keeping the most recent entries.
if slideshow.line_count >= ORDER_MAX_LINES:
    keep = slideshow.order_lines[-ORDER_KEEP_LINES:]
    with open(slideshow.order_file, "w") as handle:
        handle.writelines(line + "\n" for line in keep)
    slideshow.reload_order()


def on_button(pin):
    """Book a later shutdown so a press keeps the frame awake, then act.

    The action runs on its own thread: delete_pic waits up to 20 seconds for a
    confirmation, and the GPIO callback must not be blocked for that long.
    """
    action = slideshow.handle_button(pin)
    if action is None:
        return
    if current_hour < 6:
        subprocess.Popen(f"{SCHEDULES}/add_shutdown_night.sh")
    else:
        subprocess.Popen(f"{SCHEDULES}/add_startup_shutdown_4min_14min.sh")
    Thread(target=action).start()


for pin in BUTTONS:
    GPIO.add_event_detect(pin, GPIO.FALLING, on_button, bouncetime=200)

signal.pause()
