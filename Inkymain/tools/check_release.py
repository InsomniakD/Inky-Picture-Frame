#!/usr/bin/env python3
"""Rehearse a self-update against a GitHub-shaped release tarball.

The frame updates itself by downloading a release tarball from GitHub and
unpacking it over its own installation. That path is easy to get subtly wrong —
GitHub wraps everything in a commit-hash directory, the frame must not overwrite
the photos, and a failure half way through must not leave an unbootable frame.

This builds a tarball with the same shape GitHub produces, from the working
tree, and runs the real ``updater.apply()`` over a throwaway installation. Run
by the release workflow, so a release that could not actually be installed never
gets published.

    python3 Inkymain/tools/check_release.py --version 1.3.0
"""

import argparse
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
INKYMAIN = os.path.dirname(HERE)
REPO = os.path.dirname(INKYMAIN)
sys.path.insert(0, INKYMAIN)

from inky_net import updater  # noqa: E402

# GitHub names the top directory owner-repo-<sha>.
FAKE_PREFIX = "InsomniakD-Inky-Picture-Frame-0a1b2c3"


def build_tarball(version, destination):
    """Package Inkymain/ the way GitHub packages a release."""
    path = os.path.join(destination, "release.tar.gz")
    with tarfile.open(path, "w:gz") as archive:
        for root, dirs, files in os.walk(INKYMAIN):
            dirs[:] = [d for d in dirs
                       if d not in ("__pycache__", ".venv", "savepic", "thumbs",
                                    "diapo", "recent", "tests")]
            for name in files:
                if name.endswith((".pyc", ".log")):
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, REPO).replace(os.sep, "/")
                archive.add(full, arcname="%s/%s" % (FAKE_PREFIX, rel))

        # Overwrite VERSION with the version being released.
        info = tarfile.TarInfo("%s/Inkymain/VERSION" % FAKE_PREFIX)
        payload = (version + "\n").encode("utf-8")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))

        # Something that must never escape Inkymain/, to prove it does not.
        for hostile in ("%s/../../etc/cron.d/evil" % FAKE_PREFIX,
                        "%s/Inkymain_evil/x.py" % FAKE_PREFIX,
                        "%s/.github/workflows/pwn.yml" % FAKE_PREFIX):
            info = tarfile.TarInfo(hostile)
            info.size = 3
            archive.addfile(info, io.BytesIO(b"pwn"))
    return path


def make_installation(destination, current_version="0.9.0"):
    """A throwaway frame install, with photos and a pairing secret to protect."""
    home = os.path.join(destination, "frame")
    os.makedirs(os.path.join(home, "savepic"))
    os.makedirs(os.path.join(home, "inky_net"))
    with open(os.path.join(home, "VERSION"), "w") as handle:
        handle.write(current_version + "\n")
    with open(os.path.join(home, "savepic", "holiday.jpg"), "wb") as handle:
        handle.write(b"pretend this is a photo")
    with open(os.path.join(home, "library.json"), "w") as handle:
        json.dump({"version": 1, "order": ["holiday.jpg"], "mode": "sequential",
                   "current": "holiday.jpg", "photos": {}}, handle)
    with open(os.path.join(home, "pairing.json"), "w") as handle:
        json.dump({"secret": "DO-NOT-CLOBBER", "name": "test"}, handle)
    with open(os.path.join(home, "inky_service.py"), "w") as handle:
        handle.write("# the old version\n")
    return home


def main_with_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="version being released")
    args = parser.parse_args(argv)

    workdir = tempfile.mkdtemp(prefix="inky-release-check-")
    failures = []
    try:
        tarball = build_tarball(args.version, workdir)
        size = os.path.getsize(tarball)
        print("built a GitHub-shaped tarball: %.1f KB" % (size / 1024.0))

        home = make_installation(workdir)

        release = {
            "tag_name": "v" + args.version,
            "body": "release notes",
            "published_at": "2026-01-01T00:00:00Z",
            "tarball_url": "https://example.invalid/release.tar.gz",
        }

        def fake_fetch(url, timeout=None):
            if url.endswith(".tar.gz"):
                with open(tarball, "rb") as handle:
                    return handle.read()
            return json.dumps(release).encode("utf-8")

        calls = []
        result = updater.apply(home, version=None, fetch=fake_fetch,
                               runner=lambda cmd: calls.append(cmd), restart=True)

        print()
        if not result.get("updated"):
            failures.append("the updater refused the release: %r" % result)
        else:
            print("  updated %s -> %s" % (result["previous"], result["version"]))

        installed = updater.current_version(home)
        if installed != args.version:
            failures.append("VERSION is %r after updating, expected %r"
                            % (installed, args.version))
        else:
            print("  VERSION now reads %s" % installed)

        if not os.path.exists(os.path.join(home, "inky_net", "protocol.py")):
            failures.append("protocol.py was not installed")
        else:
            print("  program files were replaced")

        # The things a bad update would destroy.
        if not os.path.exists(os.path.join(home, "savepic", "holiday.jpg")):
            failures.append("the update deleted a photo")
        else:
            print("  photos survived")

        with open(os.path.join(home, "pairing.json"), encoding="utf-8") as handle:
            if json.load(handle).get("secret") != "DO-NOT-CLOBBER":
                failures.append("the update overwrote the pairing secret")
            else:
                print("  pairing secret survived")

        with open(os.path.join(home, "library.json"), encoding="utf-8") as handle:
            if json.load(handle).get("current") != "holiday.jpg":
                failures.append("the update overwrote library.json")
            else:
                print("  library manifest survived")

        # Nothing hostile escaped.
        for escaped in ("Inkymain_evil", ".github"):
            if os.path.exists(os.path.join(home, escaped)):
                failures.append("a tarball entry escaped into %s" % escaped)
        outside = os.path.join(os.path.dirname(home), "etc")
        if os.path.exists(outside):
            failures.append("a tarball entry escaped the installation directory")
        if not failures:
            print("  hostile tarball entries were rejected")

        if not any("systemctl" in " ".join(c) for c in calls):
            failures.append("the service was not restarted after updating")
        else:
            print("  service restart was requested")

        # A second run must be a no-op, not a repeat install.
        again = updater.apply(home, version=None, fetch=fake_fetch,
                              runner=lambda cmd: None, restart=False)
        if again.get("updated"):
            failures.append("re-running the update installed it a second time")
        else:
            print("  re-running is correctly a no-op (%s)" % again.get("reason"))

    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    print()
    if failures:
        for failure in failures:
            print("FAIL: %s" % failure, file=sys.stderr)
        print("\n%d problem(s) - do not publish this release." % len(failures),
              file=sys.stderr)
        return 1
    print("This release installs cleanly.")
    return 0


def main():
    return main_with_args()


if __name__ == "__main__":
    sys.exit(main())
