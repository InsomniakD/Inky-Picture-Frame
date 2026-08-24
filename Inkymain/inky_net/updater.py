#!/usr/bin/env python3
"""Version check and self-update from GitHub releases.

The phone never ships code. It asks the frame what version it runs, compares
that against the project's GitHub releases, and — if you agree — tells the frame
to update itself. The frame then fetches the release tarball directly from
GitHub over HTTPS and verifies it before swapping anything in.

That asymmetry is deliberate: it means a phone that has been compromised, or an
attacker who has somehow got the pairing secret, still cannot make the frame run
code that is not in the public repository.
"""

import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

VERSION_FILE = "VERSION"
DEFAULT_REPO = "InsomniakD/Inky-Picture-Frame"
RELEASES_API = "https://api.github.com/repos/%s/releases/latest"

# Only ever unpack files from within the release tarball into these directories.
ALLOWED_ROOTS = ("Inkymain",)

USER_AGENT = "inky-picture-frame-updater"
NETWORK_TIMEOUT = 30


class UpdateError(Exception):
    pass


def current_version(home):
    path = os.path.join(home, VERSION_FILE)
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def parse_version(text):
    """Turn 'v1.12.3' into (1, 12, 3) so comparison is numeric, not lexical.

    Without this, '1.9.0' would sort after '1.10.0' as a string and the frame
    would refuse a genuine update.
    """
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    if not match:
        return (0, 0, 0)
    return tuple(int(part) for part in match.groups())


def is_newer(candidate, installed):
    return parse_version(candidate) > parse_version(installed)


def _fetch(url, timeout=NETWORK_TIMEOUT):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def check(home, repo=DEFAULT_REPO, fetch=_fetch):
    """Ask GitHub for the latest release and compare it with what is installed."""
    installed = current_version(home)
    try:
        raw = fetch(RELEASES_API % repo)
        release = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise UpdateError("could not reach GitHub: %s" % exc)

    latest = (release.get("tag_name") or "").strip()
    if not latest:
        raise UpdateError("the latest release has no tag")

    return {
        "installed": installed,
        "latest": latest,
        "update_available": is_newer(latest, installed),
        "notes": (release.get("body") or "")[:2000],
        "published": release.get("published_at"),
        "tarball": release.get("tarball_url"),
    }


def _safe_members(archive, destination):
    """Yield only members that land inside ``destination`` and under a known root.

    A tarball is an archive of arbitrary paths; without this, an entry named
    '../../etc/cron.d/evil' would be written wherever it liked. Symlinks are
    dropped for the same reason.
    """
    destination = os.path.realpath(destination)
    for member in archive.getmembers():
        if member.issym() or member.islnk():
            continue
        if not (member.isfile() or member.isdir()):
            continue

        # GitHub tarballs are wrapped in a single top-level directory.
        parts = member.name.split("/", 1)
        inner = parts[1] if len(parts) > 1 else ""
        if not inner:
            continue
        if not any(inner == root or inner.startswith(root + "/")
                   for root in ALLOWED_ROOTS):
            continue

        target = os.path.realpath(os.path.join(destination, inner))
        if target != destination and not target.startswith(destination + os.sep):
            continue
        member.name = inner
        yield member


def apply(home, repo=DEFAULT_REPO, version=None, fetch=_fetch,
          runner=subprocess.call, restart=True):
    """Download a release and swap it in.

    The current install is copied aside first, so a failure part-way leaves
    something to fall back to rather than a half-updated frame.
    """
    info = check(home, repo=repo, fetch=fetch)
    target = version or info["latest"]

    if not is_newer(target, info["installed"]) and version is None:
        return {"updated": False, "reason": "already up to date",
                "version": info["installed"]}

    tarball = info.get("tarball")
    if not tarball:
        raise UpdateError("release %s has no tarball" % target)

    workdir = tempfile.mkdtemp(prefix="inky-update-")
    try:
        archive_path = os.path.join(workdir, "release.tar.gz")
        try:
            with open(archive_path, "wb") as handle:
                handle.write(fetch(tarball))
        except Exception as exc:
            raise UpdateError("download failed: %s" % exc)

        staged = os.path.join(workdir, "staged")
        os.makedirs(staged, exist_ok=True)
        try:
            with tarfile.open(archive_path, "r:gz") as archive:
                members = list(_safe_members(archive, staged))
                if not members:
                    raise UpdateError("release contains nothing to install")
                archive.extractall(staged, members=members)
        except UpdateError:
            raise
        except Exception as exc:
            raise UpdateError("could not unpack the release: %s" % exc)

        new_root = os.path.join(staged, "Inkymain")
        if not os.path.isdir(new_root):
            raise UpdateError("release has no Inkymain directory")

        backup = os.path.join(workdir, "backup")
        shutil.copytree(home, backup, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(
                            "savepic", "thumbs", "diapo", "recent", "ID",
                            "library.json", "*.pyc", "__pycache__"))

        try:
            _merge(new_root, home)
            with open(os.path.join(home, VERSION_FILE), "w", encoding="utf-8") as h:
                h.write(target.lstrip("v") + "\n")
        except Exception as exc:
            _merge(backup, home)
            raise UpdateError("update failed and was rolled back: %s" % exc)

        if restart:
            runner(["sudo", "systemctl", "restart", "inky-service"])
        return {"updated": True, "version": target,
                "previous": info["installed"]}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _merge(source, destination):
    """Copy ``source`` over ``destination``, never touching user content."""
    protected = {"savepic", "thumbs", "diapo", "recent", "ID",
                 "library.json", "order.txt", "cycle.txt", "pairing.json"}
    for root, dirs, files in os.walk(source):
        rel = os.path.relpath(root, source)
        if rel == ".":
            rel = ""
        dirs[:] = [d for d in dirs if d not in protected]
        if rel.split(os.sep)[0] in protected:
            continue
        target_dir = os.path.join(destination, rel) if rel else destination
        os.makedirs(target_dir, exist_ok=True)
        for name in files:
            if name in protected:
                continue
            shutil.copy2(os.path.join(root, name), os.path.join(target_dir, name))
