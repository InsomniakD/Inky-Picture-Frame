#!/usr/bin/env python3
"""Clear ghosting from the e-paper panel.

E-paper retains a faint trace of the previous image. Cycling the panel through
solid red, black and white a couple of times flushes the particles and leaves it
clean. Called by diapo_eink.py every few cycles and by the C button.
"""

import time

from PIL import Image
from inky.inky_uc8159 import Inky

INKY_HOME = "/home/pi/Inky"

inky = Inky()

# Border colour indexes understood by the Inky library: 1 = white, 4 = red.
for _ in range(2):
    inky.set_border(4)
    inky.set_image(Image.open(f"{INKY_HOME}/img/redC.jpg"))
    inky.show()
    time.sleep(3)

    inky.set_border(0)
    inky.set_image(Image.open(f"{INKY_HOME}/img/blackC.jpg"))
    inky.show()
    time.sleep(3)

    inky.set_border(1)
    inky.set_image(Image.open(f"{INKY_HOME}/img/whiteC.jpg"))
    inky.show()
    time.sleep(2)
