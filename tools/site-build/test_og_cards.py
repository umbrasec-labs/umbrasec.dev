"""Guard for the article share images: the digest check and the tag rewrite."""

import tempfile
import unittest
from pathlib import Path

import build_indexes as bi
import og_cards as og

PNG = og.PNG_SIG + og._chunk(b"IHDR", b"\0" * 13) + og._chunk(b"IEND", b"")
INPUTS = {"design": 1, "label": "TOOLING", "title": "A title", "chips": []}


class OgCardsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = self.root / og.CARD_DIR
        self.dir.mkdir(parents=True)

    def test_committed_cards_are_current(self):
        self.assertEqual(og.outdated(bi.og_card_inputs(bi.load_articles())), [])

    def test_stamped_digest_reads_back(self):
        (self.dir / "a.png").write_bytes(og.stamp(PNG, og.digest(INPUTS)))
        self.assertEqual(og.read_digest(self.dir / "a.png"), og.digest(INPUTS))
        self.assertEqual(og.outdated({"a": INPUTS}, self.root), [])

    def test_missing_old_unstamped_and_unused_cards_are_reported(self):
        (self.dir / "old.png").write_bytes(og.stamp(PNG, og.digest({**INPUTS, "title": "Before"})))
        (self.dir / "plain.png").write_bytes(PNG)
        (self.dir / "gone.png").write_bytes(PNG)
        cards = {"new": INPUTS, "old": INPUTS, "plain": INPUTS}
        self.assertEqual([(Path(rel).stem, why) for rel, why in og.outdated(cards, self.root)],
                         [("new", "missing"), ("old", "older than its article"),
                          ("plain", "older than its article"), ("gone", "no article with this slug")])

    def test_chips_put_ids_first_and_stop_at_three(self):
        page = "".join(f'<meta property="article:tag" content="{t}">' for t in
                       ("IIS", "CVE-2026-1", "Sigma", "MITRE ATT&amp;CK T1558.003", "KQL"))
        self.assertEqual(og.chips(page), ["CVE-2026-1", "ATT&CK T1558.003", "IIS"])

    def test_rewrite_escapes_the_alt_text(self):
        page = ('<meta property="og:image" content="x">\n<meta property="og:image:alt" content="x">\n'
                '<meta name="twitter:image" content="x">\n      "image": "x",\n')
        out = bi.rewrite_og(page, {"slug": "s", "nav_title": 'A & "B"'}, "page")
        self.assertEqual(out.count("https://umbrasec.dev/assets/og/s.png"), 3)
        self.assertIn('content="UMBRASEC - A &amp; &quot;B&quot;"', out)


if __name__ == "__main__":
    unittest.main()
