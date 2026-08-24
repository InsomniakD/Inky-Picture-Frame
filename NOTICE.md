# Copyright, attribution and third-party code

## This project

Copyright (c) 2022-2026 InsomniakD.

Licensed under **Creative Commons Attribution-NonCommercial 4.0 International**
(CC BY-NC 4.0) — see [LICENSE](LICENSE).

In short: you may copy, build, modify and share this project **as long as you**

- **credit InsomniakD**, link back to this repository, and say if you changed
  anything, and
- **do not use it commercially** — no selling it, no selling devices built from
  it, no bundling it into a paid product or service.

For commercial use, ask first.

### Suggested attribution

> Based on [Inky-Picture-Frame](https://github.com/InsomniakD/Inky-Picture-Frame)
> by InsomniakD, licensed under CC BY-NC 4.0.

## Third-party code — NOT covered by the licence above

CC BY-NC 4.0 applies only to the parts of this repository authored by
InsomniakD. The following are other people's work, redistributed here under
their own terms, and this project's licence cannot and does not relicense them:

| Path | Origin | Notes |
|------|--------|-------|
| `Inkymain/schedules/utilities.sh` | [Witty Pi](https://www.uugear.com/) by UUGear | RTC and scheduled power-off helpers. Trimmed copy of the vendor script. |
| `Inkymain/schedules/*.sh` (others) | Derived from the same Witty Pi scripts | Wake/shutdown time arithmetic built on UUGear's helper functions. |

Dependencies installed at build or run time — `inky`, `Pillow`, `requests`,
`RPi.GPIO`, and on the Android side AndroidX and Jetpack Compose — are **not**
redistributed here and remain under their own licences.

## A note on the licence choice

CC BY-NC 4.0 is a Creative Commons licence. Creative Commons themselves
recommend against using CC licences for software, because they carry no patent
grant and say nothing about source distribution. It was chosen deliberately
here because its attribution and non-commercial terms are the clearest match for
the author's intent. Be aware that:

- this repository is **source-available, not open-source** — it does not meet the
  OSI definition, and GitHub will not display a recognised licence badge;
- "non-commercial" is not sharply defined in the licence text, and its boundary
  is ultimately a matter for the author to decide;
- CC BY-NC 4.0 is **not** compatible with GPL, MIT or Apache-2.0, so this code
  cannot be merged into projects under those licences.

If any of that becomes a problem, the PolyForm Noncommercial 1.0.0 licence
expresses much the same intent in terms written for software.
