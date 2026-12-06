import copy
import unittest

import httpx

from app.integrations.web import PublicWeb
from app.services.chunking import sections
from app.services.workflow import EntryWorkflow

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20
OUTLINE = [{"title": "Rails", "subtopics": [{"title": "Flow", "questions": ["Who routes a payment?"]}]}]
POINTS = [f"Crucial point number {n} says how the payment is routed." for n in "123"]
SUBTOPIC = {
    "title": "Flow", "content": "## Own heading\n" + "The switch routes each payment between two banks. " * 20,
    "key_points": POINTS,
    "answers": [{"question": "who routes a payment", "answer": "The central switch routes it, " * 5}],
    "tables": [{"caption": "Roles", "columns": ["Who", "What"], "rows": [["NPCI", "a|b"]]}],
    "charts": [{"caption": "Volume", "type": "bar", "labels": ["1", "2"], "series": [{"name": "n", "values": [1, 2]}],
                "source_url": "https://a.example/data"}],
    "images": [{"url": "https://a.example/i.png", "alt": "A", "caption": "C", "source_url": "https://a.example/p"}],
    "references": [{"title": "Spec", "url": "https://a.example/spec_(v1)"}],
}


class FakeWeb:
    dead: list[str] = []

    def dead_links(self, urls):
        return [url for url in urls if url in self.dead]

    def images(self, urls):
        return {url: ("image/png", PNG) for url in urls}, []


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.web = FakeWeb()
        self.flow = EntryWorkflow(self.web)

    def send(self, recap=POINTS, **changes):
        subtopic = {**copy.deepcopy(SUBTOPIC), **changes}
        return self.flow.run({"title": "T", "outline": OUTLINE, "chapters": []}, {
            "number": 1, "recap": recap, "subtopics": [subtopic], "omitted": {}})

    def test_it_asks_for_the_outline_then_each_chapter(self):
        self.assertEqual(self.flow.run({"title": "T"})["request"]["call"], "submit_outline")
        state = self.flow.run({"title": "T"}, {"outline": OUTLINE})
        self.assertEqual((state["problems"], state["request"]["call"]), ([], "submit_chapter"))
        early = self.flow.run({"title": "T"}, {"number": 1, "recap": [], "subtopics": [], "omitted": {}})
        self.assertIn("outline first", early["problems"][0])

    def test_a_full_chapter_completes_the_entry(self):
        state = self.send()
        self.assertEqual((state["problems"], state["complete"]), ([], True))
        text = self.flow.assemble({**state, "images": {"https://a.example/i.png": "ID"}})
        for part in ("## Rails", "### Flow", "##### Own heading", "a\\|b", "```chart", "/api/images/ID", "#### Key points",
                     "### Recap", "**Who routes a payment?**", "## References", "spec_%28v1%29"):
            self.assertIn(part, text)
        self.assertIn("References", [heading for heading, _ in sections(text)])

    def test_anything_missing_is_sent_back(self):
        for changes in (
            {"answers": []}, {"references": []}, {"tables": []}, {"charts": []}, {"images": []}, {"content": "Short."},
            {"content": "What is it? Who made it? Why? " * 30},
            {"content": "The questions explored included many things. " * 20},
            {"key_points": ["Who designs the system and who governs it?", *POINTS]},
            {"recap": ["What roles do the institutions play in this?", *POINTS]},
            {"title": "Other"},
        ):
            with self.subTest(changes):
                state = self.send(**changes)
                self.assertTrue(state["problems"])
                self.assertEqual((state["complete"], state["request"]["number"]), (False, 1))

    def test_every_figure_is_checked(self):
        chart, steps = SUBTOPIC["charts"][0], [{"source": str(n), "target": str(n + 1), "label": "x"} for n in range(9)]
        for changes, said in (
            ({"tables": [{"caption": "R", "columns": ["a", "b"], "rows": [["1"]]}]}, "needs 2 cells"),
            ({"charts": [{**chart, "series": [{"name": "n", "values": [1]}]}]}, "needs 2 values"),
            ({"charts": [{**chart, "series": [{"name": "n", "values": [1, float("nan")]}]}]}, "not a number"),
            ({"diagrams": [{"caption": "D", "steps": steps}]}, "more than 8 participants"),
            ({"images": []}, "has no image"),
        ):
            with self.subTest(said):
                problems = self.send(**changes)["problems"]
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(said, problems[0])

    def test_a_dead_link_is_sent_back(self):
        self.web.dead = ["https://a.example/data"]
        self.assertIn("does not exist", self.send()["problems"][0])


class WebTest(unittest.TestCase):
    def web(self, handler, where=("93.184.216.34",)):
        return PublicWeb(lambda host, port: ["10.0.0.5"] if host == "home.example" else list(where), httpx.MockTransport(handler))

    def test_home_addresses_are_never_contacted(self):
        def never(request):
            raise AssertionError(request.url)
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:10.0.0.1", "100.64.0.1", "224.0.0.1"):
            self.assertIn("public web", self.web(never, (address,)).image("https://x.example/a.png"))
        for link in ("file:///etc/passwd", "http://x.example:8000/", "http://u:p@x.example/"):
            self.assertIn("plain web", self.web(never).image(link))

    def test_a_redirect_home_is_refused(self):
        web = self.web(lambda request: httpx.Response(302, headers={"location": "http://home.example/"}))
        self.assertIn("public web", web.image("https://x.example/a.png"))

    def test_it_connects_to_the_checked_address(self):
        seen = []
        def handler(request):
            seen.append((request.url.host, request.headers["host"], request.extensions["sni_hostname"]))
            return httpx.Response(200, content=PNG)
        self.assertEqual(self.web(handler).image("https://x.example/a"), ("image/png", PNG))
        self.assertEqual(seen, [("93.184.216.34", "x.example", "x.example")])

    def test_only_images_and_only_certainly_missing_pages(self):
        self.assertIn("is not a PNG", self.web(lambda r: httpx.Response(200, content=b"<svg/>")).image("https://x.example/a"))
        for status, dead in ((404, True), (403, False), (200, False), (500, False)):
            self.assertEqual(self.web(lambda r, s=status: httpx.Response(s)).dead("https://x.example/"), dead)


if __name__ == "__main__":
    unittest.main()
