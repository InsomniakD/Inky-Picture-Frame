#!/usr/bin/env python3
"""Blank the e-paper panel to plain white.

Lighter than clean.py: no red/black cycle, just two white refreshes. Used
between slideshow cycles to stop ghosting from building up.
"""

import time

from PIL import Image
from inky.inky_uc8159 import Inky

INKY_HOME = "/home/pi/Inky"

inky = Inky()

for _ in range(2):
    inky.set_border(1)  # 1 = white border
    inky.set_image(Image.open(f"{INKY_HOME}/img/whiteC.jpg"))
    inky.show()
    time.sleep(2)
