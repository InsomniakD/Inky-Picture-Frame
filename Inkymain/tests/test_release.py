#!/usr/bin/env python3
"""Run the release rehearsal as part of the ordinary test suite.

check_release.py is what the release workflow runs before publishing. Running it
here too means a change that breaks self-update fails on the branch, rather than
at the moment you try to cut a release.
"""

import contextlib
import io
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INKYMAIN = os.path.dirname(HERE)
sys.path.insert(0, INKYMAIN)
sys.path.insert(0, os.path.join(INKYMAIN, "tools"))

import check_release  # noqa: E402


class TestReleaseRehearsal(unittest.TestCase):

    def test_a_release_tarball_installs_cleanly(self):
        """Photos, pairing secret and manifest survive; hostile entries do not."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_release.main_with_args(["--version", "9.9.9"])
        report = out.getvalue()
        self.assertEqual(code, 0, report)
        for expected in ("photos survived", "pairing secret survived",
                         "library manifest survived",
                         "hostile tarball entries were rejected"):
            self.assertIn(expected, report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
