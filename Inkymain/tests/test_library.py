#!/usr/bin/env python3
"""Tests for the photo library and its manifest."""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from inky_net.library import Library, LibraryError, MODE_RANDOM, MODE_SEQUENTIAL

from PIL import Image
import io as _io


def jpeg(colour=(10, 20, 30), size=(600, 448)):
    buf = _io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return buf.getvalue()


class LibraryTestCase(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.lib = Library(self.home)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def fill(self, n=4):
        return [self.lib.add("p%d.jpg" % i, jpeg((i * 30, 0, 0))) for i in range(n)]


class TestAddAndRemove(LibraryTestCase):

    def test_add_stores_the_file_and_records_it(self):
        name = self.lib.add("holiday.jpg", jpeg())
        self.assertEqual(name, "holiday.jpg")
        self.assertTrue(os.path.exists(self.lib.path_of(name)))
        self.assertEqual(self.lib.names(), ["holiday.jpg"])
        self.assertEqual(self.lib.current, "holiday.jpg")

    def test_add_records_dimensions(self):
        self.lib.add("a.jpg", jpeg(size=(600, 448)))
        info = self.lib.describe_all()["photos"][0]
        self.assertEqual((info["w"], info["h"]), (600, 448))
        self.assertGreater(info["bytes"], 0)

    def test_duplicate_names_do_not_overwrite(self):
        a = self.lib.add("same.jpg", jpeg((255, 0, 0)))
        b = self.lib.add("same.jpg", jpeg((0, 255, 0)))
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.lib), 2)
        with open(self.lib.path_of(a), "rb") as h1, open(self.lib.path_of(b), "rb") as h2:
            self.assertNotEqual(h1.read(), h2.read())

    def test_add_at_a_position(self):
        self.fill(3)
        self.lib.add("jumped.jpg", jpeg(), position=1)
        self.assertEqual(self.lib.names()[1], "jumped.jpg")

    def test_remove_deletes_file_and_entry(self):
        names = self.fill(3)
        removed = self.lib.remove(names[1])
        self.assertEqual(removed, [names[1]])
        self.assertFalse(os.path.exists(os.path.join(self.lib.save, names[1])))
        self.assertEqual(len(self.lib), 2)

    def test_remove_many_at_once(self):
        names = self.fill(4)
        removed = self.lib.remove([names[0], names[3]])
        self.assertEqual(sorted(removed), sorted([names[0], names[3]]))
        self.assertEqual(self.lib.names(), [names[1], names[2]])

    def test_removing_the_displayed_photo_moves_current_on(self):
        names = self.fill(3)
        self.lib.set_current(names[1])
        self.lib.remove(names[1])
        self.assertIn(self.lib.current, self.lib.names())

    def test_removing_everything_leaves_current_none(self):
        names = self.fill(2)
        self.lib.remove(names)
        self.assertEqual(len(self.lib), 0)
        self.assertIsNone(self.lib.current)

    def test_removing_an_unknown_photo_is_harmless(self):
        self.fill(2)
        self.assertEqual(self.lib.remove("ghost.jpg"), [])
        self.assertEqual(len(self.lib), 2)


class TestOrdering(LibraryTestCase):

    def test_reorder_applies(self):
        names = self.fill(4)
        wanted = [names[3], names[0], names[2], names[1]]
        self.assertEqual(self.lib.reorder(wanted), wanted)
        self.assertEqual(self.lib.names(), wanted)

    def test_reorder_with_a_partial_list_keeps_the_rest(self):
        """A stale list from the phone must never silently lose photos."""
        names = self.fill(4)
        self.lib.reorder([names[2], names[0]])
        self.assertEqual(self.lib.names()[:2], [names[2], names[0]])
        self.assertEqual(sorted(self.lib.names()), sorted(names))

    def test_reorder_ignores_unknown_names(self):
        names = self.fill(3)
        self.lib.reorder(["nope.jpg", names[1]])
        self.assertEqual(sorted(self.lib.names()), sorted(names))
        self.assertEqual(self.lib.names()[0], names[1])

    def test_reorder_ignores_duplicates(self):
        names = self.fill(3)
        self.lib.reorder([names[0], names[0], names[1]])
        self.assertEqual(len(self.lib.names()), 3)
        self.assertEqual(len(set(self.lib.names())), 3)


class TestTraversal(LibraryTestCase):

    def test_sequential_next_follows_the_order(self):
        names = self.fill(3)
        self.lib.set_current(names[0])
        self.assertEqual(self.lib.next(), names[1])
        self.assertEqual(self.lib.next(), names[2])

    def test_sequential_next_wraps(self):
        names = self.fill(3)
        self.lib.set_current(names[2])
        self.assertEqual(self.lib.next(), names[0])

    def test_previous_walks_back_and_wraps(self):
        names = self.fill(3)
        self.lib.set_current(names[0])
        self.assertEqual(self.lib.previous(), names[2])
        self.assertEqual(self.lib.previous(), names[1])

    def test_random_mode_never_repeats_the_current_photo(self):
        names = self.fill(4)
        self.lib.set_mode(MODE_RANDOM)
        for _ in range(40):
            before = self.lib.current
            self.assertNotEqual(self.lib.next(), before)

    def test_random_mode_previous_still_follows_the_list(self):
        names = self.fill(3)
        self.lib.set_mode(MODE_RANDOM)
        self.lib.set_current(names[1])
        self.assertEqual(self.lib.previous(), names[0])

    def test_traversal_on_an_empty_library_is_safe(self):
        self.assertIsNone(self.lib.next())
        self.assertIsNone(self.lib.previous())

    def test_single_photo_library_stays_put(self):
        name = self.lib.add("only.jpg", jpeg())
        self.assertEqual(self.lib.next(), name)
        self.assertEqual(self.lib.previous(), name)


class TestPersistence(LibraryTestCase):

    def test_state_survives_a_restart(self):
        names = self.fill(3)
        self.lib.reorder([names[2], names[1], names[0]])
        self.lib.set_current(names[1])
        self.lib.set_mode(MODE_RANDOM)

        reopened = Library(self.home)
        self.assertEqual(reopened.names(), [names[2], names[1], names[0]])
        self.assertEqual(reopened.current, names[1])
        self.assertEqual(reopened.mode, MODE_RANDOM)

    def test_a_corrupt_manifest_does_not_lose_the_photos(self):
        names = self.fill(3)
        with open(os.path.join(self.home, "library.json"), "w") as handle:
            handle.write("{ this is not json")
        reopened = Library(self.home)
        self.assertEqual(sorted(reopened.names()), sorted(names))

    def test_a_photo_copied_in_by_hand_is_adopted(self):
        self.fill(2)
        with open(os.path.join(self.lib.save, "sneaked_in.jpg"), "wb") as handle:
            handle.write(jpeg())
        reopened = Library(self.home)
        self.assertIn("sneaked_in.jpg", reopened.names())

    def test_a_photo_deleted_by_hand_is_forgotten(self):
        names = self.fill(3)
        os.remove(os.path.join(self.lib.save, names[1]))
        reopened = Library(self.home)
        self.assertNotIn(names[1], reopened.names())
        self.assertEqual(len(reopened), 2)

    def test_manifest_is_valid_json_on_disk(self):
        self.fill(2)
        with open(os.path.join(self.home, "library.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["order"]), 2)


class TestSafety(LibraryTestCase):

    def test_path_traversal_in_add_is_refused(self):
        for evil in ("../../etc/passwd", "/etc/passwd", "..", ".",
                     "sub/dir.jpg", ".hidden"):
            with self.assertRaises(LibraryError, msg=evil):
                self.lib.add(evil, jpeg())

    def test_path_traversal_in_remove_is_refused(self):
        with self.assertRaises(LibraryError):
            self.lib.remove("../../../etc/passwd")

    def test_path_traversal_in_set_current_is_refused(self):
        with self.assertRaises(LibraryError):
            self.lib.set_current("../secrets.jpg")

    def test_set_current_rejects_unknown_photo(self):
        self.fill(2)
        with self.assertRaises(LibraryError):
            self.lib.set_current("not_here.jpg")

    def test_unknown_mode_is_refused(self):
        with self.assertRaises(LibraryError):
            self.lib.set_mode("interpretive-dance")

    def test_nothing_escaped_the_save_folder(self):
        self.fill(3)
        for entry in os.listdir(self.lib.save):
            self.assertEqual(entry, os.path.basename(entry))


class TestThumbnails(LibraryTestCase):

    def test_thumbnail_is_generated_and_is_smaller(self):
        name = self.lib.add("big.jpg", jpeg(size=(600, 448)))
        thumb = self.lib.thumbnail(name)
        self.assertGreater(len(thumb), 0)
        with Image.open(_io.BytesIO(thumb)) as img:
            self.assertLessEqual(img.width, 240)
            self.assertLessEqual(img.height, 180)
        self.assertLess(len(thumb), os.path.getsize(self.lib.path_of(name)))

    def test_thumbnail_is_cached(self):
        name = self.lib.add("x.jpg", jpeg())
        self.lib.thumbnail(name)
        cached = self.lib.thumb_path(name)
        self.assertTrue(os.path.exists(cached))
        stamp = os.path.getmtime(cached)
        self.lib.thumbnail(name)
        self.assertEqual(os.path.getmtime(cached), stamp)

    def test_thumbnail_of_unknown_photo_is_refused(self):
        with self.assertRaises(LibraryError):
            self.lib.thumbnail("nope.jpg")

    def test_deleting_a_photo_removes_its_thumbnail(self):
        name = self.lib.add("x.jpg", jpeg())
        self.lib.thumbnail(name)
        cached = self.lib.thumb_path(name)
        self.assertTrue(os.path.exists(cached))
        self.lib.remove(name)
        self.assertFalse(os.path.exists(cached))


if __name__ == "__main__":
    unittest.main(verbosity=2)
