# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""/live/surfaces: the surfaces of web/surface.html kept in the set, with
Song.set_data under liveoscquery.surfaces, so that they go from one browser
to another with the set. A JSON text, read and written; each write is sent
to the other clients that listen. No listener of Live tells a set_data: it is
polled while a client listens, and read only when its address is asked for.

On tools/fake_set.py's set, whose song keeps set_data in a dict.

    .venv/bin/python -m unittest tests.test_surfaces_in_set
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402

from app import lom  # noqa: E402

SURFACES = "/live/surfaces"
ONE = json.dumps({"format": 1, "surfaces": [{"format": 1, "id": "0123456789abcdef", "name": "<b>Mine</b>", "pages": []}]})


class SurfacesInTheSet(unittest.TestCase):
    def setUp(self):
        self.d = Device()

    def test_none_at_first_and_reading_writes_nothing(self):
        self.assertEqual(self.d.value(SURFACES), "")
        self.d.connect("c")
        self.d.listen("c", SURFACES)
        self.d.get("/live")
        self.assertEqual(self.d.song.data, {})

    def test_in_the_tree_read_and_written_its_value_read_on_demand(self):
        leaf = self.d.get("/live")["CONTENTS"]["surfaces"]
        self.assertEqual((leaf["TYPE"], leaf["ACCESS"]), ("s", 3))
        self.assertNotIn("VALUE", leaf)

    def test_a_write_is_kept_in_the_set(self):
        self.d.connect("w")
        self.d.send("w", SURFACES, ONE)
        self.assertEqual(self.d.song.data, {lom.SURFACES_KEY: ONE})
        self.assertEqual(self.d.value(SURFACES), ONE)

    def test_each_write_goes_to_the_others_not_back_to_the_writer(self):
        for who in ("mac", "ipad"):
            self.d.connect(who)
            self.d.listen(who, SURFACES)
            self.d.take(who)
        self.d.send("mac", SURFACES, ONE)
        self.d.settle()
        self.assertEqual([v for a, v in self.d.take("ipad") if a == SURFACES], [(ONE,)])
        self.assertEqual([v for a, v in self.d.take("mac") if a == SURFACES], [])

    def test_a_change_made_elsewhere_reaches_the_clients(self):
        """Another script, or Live putting back what it saved: polled."""
        self.d.connect("c")
        self.d.listen("c", SURFACES)
        self.d.take("c")
        self.d.song.set_data(lom.SURFACES_KEY, ONE)
        self.d.settle()
        self.assertEqual([v for a, v in self.d.take("c") if a == SURFACES], [(ONE,)])
        self.d.listen("c", SURFACES, command="IGNORE")
        self.assertEqual(self.d.live.polling, 0)

    def test_what_is_not_a_json_object_is_refused_and_the_set_keeps_what_it_had(self):
        self.d.connect("w")
        self.d.send("w", SURFACES, ONE)
        for wrong in ("{not json", "[1, 2]", "3", "x" * (lom.SURFACES_MOST + 1)):
            with self.subTest(wrong[:20]):
                self.d.send("w", SURFACES, wrong)
                self.assertEqual(self.d.song.data[lom.SURFACES_KEY], ONE)
        self.assertEqual(len(self.d.said("write /live/surfaces")), 4)
        self.d.send("w", SURFACES, "")
        self.assertEqual(self.d.song.data[lom.SURFACES_KEY], "")

    def test_a_value_that_is_not_text_reads_as_none(self):
        self.d.song.set_data(lom.SURFACES_KEY, 12)
        self.assertEqual(self.d.value(SURFACES), "")


if __name__ == "__main__":
    unittest.main()
