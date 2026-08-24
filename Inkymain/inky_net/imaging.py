#!/usr/bin/env python3
"""Validating and fitting incoming photos to the panel.

The app resizes before sending, because pushing a 4 MB phone photo over
Bluetooth to then throw 97% of it away would be absurd. The Pi still checks and
refits whatever arrives: the app is not the only thing that can talk to this
service, and a corrupt or wrongly-sized image should be rejected here rather
than crash the slideshow at display time.
"""

import io

PANEL_SIZE = (600, 448)

# Below this fraction of the panel in either direction, a photo is centred on a
# neutral background instead of being stretched to fill.
FILL_THRESHOLD = 0.95

BACKGROUND_COLOUR = (255, 255, 255)

# A decoded image larger than this is refused before it is rendered: a small
# file can decompress to something enormous, and this Pi has 512 MB.
MAX_PIXELS = 50_000_000


class ImageError(Exception):
    """The uploaded bytes are not a usable photo."""


def prepare(data, size=PANEL_SIZE):
    """Return ``data`` as a panel-sized JPEG.

    Raises :class:`ImageError` if it is not a decodable image. Already-correct
    photos are re-encoded rather than passed through, so exactly one code path
    produces what lands on disk.
    """
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()               # cheap structural check, no full decode
    except Exception as exc:
        raise ImageError("not a readable image: %s" % exc)

    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.width * img.height > MAX_PIXELS:
                raise ImageError("image is implausibly large (%dx%d)"
                                 % (img.width, img.height))
            img = _apply_exif_rotation(img)
            img = img.convert("RGB")
            fitted = _fit(img, size)
            out = io.BytesIO()
            fitted.save(out, "JPEG", quality=92, optimize=True)
            return out.getvalue()
    except ImageError:
        raise
    except Exception as exc:
        raise ImageError("could not process the image: %s" % exc)


def _apply_exif_rotation(img):
    """Honour the EXIF orientation tag, so phone photos are not sideways."""
    try:
        from PIL import ImageOps
        return ImageOps.exif_transpose(img)
    except Exception:
        return img


def _fit(img, size):
    """Scale to the panel, padding when the aspect ratio does not match."""
    from PIL import Image

    target_w, target_h = size
    if (img.width, img.height) == size:
        return img

    scaled = img.copy()
    scaled.thumbnail(size, Image.LANCZOS)

    close_enough = (scaled.width >= target_w * FILL_THRESHOLD
                    and scaled.height >= target_h * FILL_THRESHOLD)
    if close_enough:
        return img.resize(size, Image.LANCZOS)

    canvas = Image.new("RGB", size, BACKGROUND_COLOUR)
    canvas.paste(scaled, ((target_w - scaled.width) // 2,
                          (target_h - scaled.height) // 2))
    return canvas
