#!/usr/bin/env python3
"""Keep the buttons responsive after the slideshow program has finished.

``Check_mail.py`` restarts this whenever it has taken the panel over to show a
status screen, and ``diapo_eink.py`` is killed in the process. Without it the
frame would display its picture but ignore every button until the next wake-up.

The button behaviour itself lives in frame_buttons.py, shared with the
slideshow; this program only wires it up to the GPIO pins and waits.
"""

import os
import shutil
import signal
import subprocess
import time
from threading import Thread

import RPi.GPIO as GPIO
from inky.inky_uc8159 import Inky

from frame_buttons import BUTTONS, INKY_HOME, Slideshow

SCHEDULES = f"{INKY_HOME}/schedules"

os.umask(0)

subprocess.Popen(f"{SCHEDULES}/add_startup_shutdown_3min_15min.sh")
current_hour = int(time.strftime("%H", time.localtime()))

save = f"{INKY_HOME}/savepic"
diapo = f"{INKY_HOME}/diapo"
recent = f"{INKY_HOME}/recent"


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

inky = Inky()
GPIO.setmode(GPIO.BCM)
GPIO.setup(BUTTONS, GPIO.IN, pull_up_down=GPIO.PUD_UP)

slideshow = Slideshow(inky, GPIO, home=INKY_HOME)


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
