import unittest

from app.services.ordering import by_similarity

PLACES = {"a": 0, "b": 10, "c": 1, "d": 11, "e": 2}
PAIRS = {(x, y): -abs(PLACES[x] - PLACES[y]) / 100 for x in PLACES for y in PLACES if x < y}


class OrderingTest(unittest.TestCase):
    def test_alike_entries_are_neighbors(self):
        self.assertEqual(by_similarity(list("abcde"), PAIRS), list("acebd"))

    def test_a_detour_is_smoothed_out(self):
        # From the middle, the nearest first leaves the far one for a long step back.
        places = {"m": 0, "n": 1, "o": -1.2, "p": 5}
        pairs = {(x, y): -abs(places[x] - places[y]) for x in places for y in places if x < y}
        self.assertEqual(by_similarity(list("mnop"), pairs), list("monp"))

    def test_nothing_and_one(self):
        self.assertEqual(by_similarity([], {}), [])
        self.assertEqual(by_similarity(["a"], {}), ["a"])
