#!/usr/bin/env python3
"""The frame's photo library: what it holds, in what order, and what is showing.

The e-mail workflow had no concept of order — pictures were drawn at random from
a "not shown yet" folder that swapped with a "already shown" one each cycle. The
app needs something it can present as a list and let you rearrange, so the
library is now an explicit manifest:

``library.json``
    ``order``    filenames, in the sequence they should be displayed
    ``mode``     ``sequential`` to follow that order, ``random`` for the old feel
    ``current``  what is on the panel right now
    ``photos``   per-file metadata (size, dimensions, when it arrived)

The manifest is the single source of truth. ``savepic/`` still holds the actual
files, and a reconcile pass on load forgives the two drifting apart — a photo
copied in over SSH gets adopted, one deleted by hand gets dropped.

Writes are atomic: the manifest is written to a temporary file and renamed, so
losing power mid-write cannot leave a truncated file that bricks the frame.
"""

import json
import os
import random
import shutil
import tempfile
import time

MANIFEST_NAME = "library.json"
THUMB_DIRNAME = "thumbs"

MODE_SEQUENTIAL = "sequential"
MODE_RANDOM = "random"
MODES = (MODE_SEQUENTIAL, MODE_RANDOM)

# Thumbnails sent to the phone for the library grid. Small enough that a whole
# library fits in a couple of hundred KB over Bluetooth.
THUMB_MAX = (240, 180)
THUMB_QUALITY = 70

PANEL_SIZE = (600, 448)


class LibraryError(Exception):
    pass


def _safe_name(name):
    """Reject anything that is not a plain filename.

    Filenames arrive from the network, so a peer must not be able to write
    outside savepic/ by asking for '../../etc/cron.d/x'.
    """
    if not name or not isinstance(name, str):
        raise LibraryError("invalid photo name")
    if name != os.path.basename(name) or name in (".", ".."):
        raise LibraryError("invalid photo name: %r" % name)
    if name.startswith("."):
        raise LibraryError("invalid photo name: %r" % name)
    return name


def unique_name(folder, name):
    """Return a name that does not collide with anything already in folder."""
    name = _safe_name(name)
    stem, ext = os.path.splitext(name)
    candidate, n = name, 1
    while os.path.exists(os.path.join(folder, candidate)):
        candidate = "%s_%d%s" % (stem, n, ext)
        n += 1
    return candidate


class Library:
    """The manifest plus the files it describes."""

    def __init__(self, home, clock=time.time):
        self.home = home
        self.clock = clock
        self.save = os.path.join(home, "savepic")
        self.thumbs = os.path.join(home, THUMB_DIRNAME)
        self.path = os.path.join(home, MANIFEST_NAME)
        os.makedirs(self.save, exist_ok=True)
        os.makedirs(self.thumbs, exist_ok=True)
        self.order = []
        self.mode = MODE_SEQUENTIAL
        self.current = None
        self.photos = {}
        self.load()

    # --- persistence ------------------------------------------------------

    def load(self):
        data = {}
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
            except (ValueError, OSError):
                # A corrupt manifest must not stop the frame showing photos;
                # reconcile() below rebuilds it from what is on disk.
                data = {}
        self.order = [n for n in data.get("order", []) if isinstance(n, str)]
        self.mode = data.get("mode", MODE_SEQUENTIAL)
        if self.mode not in MODES:
            self.mode = MODE_SEQUENTIAL
        self.current = data.get("current")
        self.photos = data.get("photos", {}) or {}
        self.reconcile()

    def save_manifest(self):
        payload = {
            "version": 1,
            "order": self.order,
            "mode": self.mode,
            "current": self.current,
            "photos": self.photos,
        }
        directory = os.path.dirname(self.path) or "."
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".library-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=1, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    def reconcile(self):
        """Make the manifest agree with what is actually in savepic/."""
        on_disk = {f for f in os.listdir(self.save)
                   if os.path.isfile(os.path.join(self.save, f))
                   and not f.startswith(".")}

        # Drop entries whose file has gone.
        self.order = [n for n in self.order if n in on_disk]
        seen = set()
        deduped = []
        for name in self.order:
            if name not in seen:
                seen.add(name)
                deduped.append(name)
        self.order = deduped

        # Adopt files that appeared without going through the app.
        for name in sorted(on_disk - seen):
            self.order.append(name)

        self.photos = {n: self.photos.get(n) or self._describe(n) for n in self.order}

        if self.current not in self.order:
            self.current = self.order[0] if self.order else None

    def _describe(self, name):
        path = os.path.join(self.save, name)
        info = {"added": int(self.clock()), "bytes": 0, "w": 0, "h": 0}
        try:
            info["bytes"] = os.path.getsize(path)
        except OSError:
            pass
        try:
            from PIL import Image
            with Image.open(path) as img:
                info["w"], info["h"] = img.size
        except Exception:
            pass       # metadata is a nicety; never let it stop a photo loading
        return info

    # --- queries ----------------------------------------------------------

    def __len__(self):
        return len(self.order)

    def names(self):
        return list(self.order)

    def path_of(self, name):
        return os.path.join(self.save, _safe_name(name))

    def describe_all(self):
        """The library as the app displays it."""
        return {
            "mode": self.mode,
            "current": self.current,
            "count": len(self.order),
            "photos": [dict(self.photos.get(n, {}), name=n, index=i)
                       for i, n in enumerate(self.order)],
        }

    # --- mutation ---------------------------------------------------------

    def add(self, name, data, position=None):
        """Store a photo and put it in the order. Returns the name actually used."""
        stored = unique_name(self.save, name)
        path = os.path.join(self.save, stored)
        fd, tmp = tempfile.mkstemp(dir=self.save, prefix=".incoming-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

        if position is None or not 0 <= position <= len(self.order):
            self.order.append(stored)
        else:
            self.order.insert(position, stored)
        self.photos[stored] = self._describe(stored)
        if self.current is None:
            self.current = stored
        self.save_manifest()
        return stored

    def remove(self, names):
        """Delete photos. Returns the names that were actually removed."""
        if isinstance(names, str):
            names = [names]
        removed = []
        for name in names:
            name = _safe_name(name)
            if name not in self.photos and name not in self.order:
                continue
            for path in (os.path.join(self.save, name), self.thumb_path(name)):
                if os.path.exists(path):
                    os.remove(path)
            self.order = [n for n in self.order if n != name]
            self.photos.pop(name, None)
            removed.append(name)

        if self.current not in self.order:
            self.current = self.order[0] if self.order else None
        if removed:
            self.save_manifest()
        return removed

    def reorder(self, names):
        """Replace the display order.

        Any photo the caller forgot to mention keeps its place at the end rather
        than being silently dropped — losing a photo because the phone sent a
        stale list would be unforgivable.
        """
        wanted = []
        seen = set()
        for name in names:
            name = _safe_name(name)
            if name in self.photos and name not in seen:
                seen.add(name)
                wanted.append(name)
        wanted += [n for n in self.order if n not in seen]
        self.order = wanted
        self.save_manifest()
        return self.order

    def set_mode(self, mode):
        if mode not in MODES:
            raise LibraryError("unknown mode %r" % mode)
        self.mode = mode
        self.save_manifest()
        return self.mode

    def set_current(self, name):
        name = _safe_name(name)
        if name not in self.photos:
            raise LibraryError("no such photo: %r" % name)
        self.current = name
        self.save_manifest()
        return name

    # --- traversal --------------------------------------------------------

    def _index(self):
        if self.current in self.order:
            return self.order.index(self.current)
        return -1

    def advance(self, step=1):
        """Move ``step`` places and return the new current photo, or None.

        In random mode a step forward picks any other photo; stepping back still
        follows the list, because "the previous random photo" is not something
        the frame remembers.
        """
        if not self.order:
            self.current = None
            return None
        if len(self.order) == 1:
            self.current = self.order[0]
            self.save_manifest()
            return self.current

        if self.mode == MODE_RANDOM and step > 0:
            choices = [n for n in self.order if n != self.current]
            self.current = random.choice(choices)
        else:
            self.current = self.order[(self._index() + step) % len(self.order)]
        self.save_manifest()
        return self.current

    def next(self):
        return self.advance(1)

    def previous(self):
        return self.advance(-1)

    # --- thumbnails -------------------------------------------------------

    def thumb_path(self, name):
        return os.path.join(self.thumbs, _safe_name(name) + ".thumb.jpg")

    def thumbnail(self, name):
        """Return thumbnail bytes, generating and caching them on first use."""
        name = _safe_name(name)
        if name not in self.photos:
            raise LibraryError("no such photo: %r" % name)
        source = os.path.join(self.save, name)
        cached = self.thumb_path(name)
        if (os.path.exists(cached)
                and os.path.getmtime(cached) >= os.path.getmtime(source)):
            with open(cached, "rb") as handle:
                return handle.read()

        from PIL import Image
        with Image.open(source) as img:
            img = img.convert("RGB")
            img.thumbnail(THUMB_MAX)
            fd, tmp = tempfile.mkstemp(dir=self.thumbs, prefix=".thumb-", suffix=".tmp")
            os.close(fd)
            img.save(tmp, "JPEG", quality=THUMB_QUALITY, optimize=True)
        os.replace(tmp, cached)
        with open(cached, "rb") as handle:
            return handle.read()

    def free_space(self):
        usage = shutil.disk_usage(self.save)
        return {"total": usage.total, "used": usage.used, "free": usage.free}
