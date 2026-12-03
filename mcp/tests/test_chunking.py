import unittest

from app.services.chunking import passages, sections, windows


class ChunkingTest(unittest.TestCase):
    def test_passages_carry_their_heading_path(self):
        text = "Intro\n## UPI\nA\n### NPCI\nB\n## Banks\nC"
        self.assertEqual(sections(text), [("", "Intro"), ("UPI", "A"), ("UPI > NPCI", "B"), ("Banks", "C")])

    def test_a_hash_in_code_is_not_a_heading(self):
        text = "## Code\n```sh\n# comment\n```\nafter"
        self.assertEqual(sections(text), [("Code", "```sh\n# comment\n```\nafter")])

    def test_long_text_splits_without_losing_words(self):
        text = " ".join(f"word{n}." for n in range(900))
        pieces = windows(text, 300)
        self.assertTrue(all(0 < len(piece) <= 300 for piece in pieces))
        self.assertEqual(" ".join(pieces).split(), text.split())

    def test_text_without_spaces_still_ends(self):
        self.assertEqual("".join(windows("x" * 1000, 300)), "x" * 1000)

    def test_summary_comes_first_and_headings_alone_are_kept(self):
        self.assertEqual(passages("S", "## H\nT", 100), [("Summary", "S"), ("H", "T")])
        self.assertEqual(passages("", "# Only", 100), [("", "# Only")])
