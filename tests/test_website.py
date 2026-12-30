"""Run with: python -m unittest discover tests   (writes only to a temporary folder)"""
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from plugins.adapters.github_pages import GitHubPagesAdapter


class WebsiteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.docs = pathlib.Path(self.dir.name)
        self.site = GitHubPagesAdapter({"output_dir": self.dir.name, "site_title": "Clam Bake Santa",
                                        "site_base_url": "https://example.com"})

    def publish(self, date, haikus):
        self.assertTrue(self.site.publish(SimpleNamespace(
            metadata={"haikus": haikus}, event=SimpleNamespace(date_str=date))))

    def read(self, name):
        return (self.docs / name).read_text(encoding="utf-8")

    def test_every_page_and_the_feed(self):
        self.publish("2027-01-01", [{"theme": "Clams & <Beer> Day",
                                     "haiku": "one\ntwo\nthree\nHappy #ClamsBeerDay"}])
        for page in ("index.html", "daily.html", "archives/2027-01-01.html"):
            text = self.read(page)
            self.assertIn("Friday, January 1, 2027", text)
            self.assertIn("one\ntwo\nthree", text)
            self.assertIn("Clams &amp; &lt;Beer&gt; Day", text)
        self.assertIn('href="2027-01-01.html"', self.read("archives/index.html"))
        self.assertIn('href="../style.css"', self.read("archives/2027-01-01.html"))
        feed = self.read("feed.xml")
        self.assertIn("one<br>two<br>three", feed)

    def test_a_day_without_haikus(self):
        self.publish("2027-01-02", [])
        self.assertIn("No haikus were written", self.read("index.html"))


if __name__ == "__main__":
    unittest.main()
