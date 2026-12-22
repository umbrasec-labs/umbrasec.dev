"""Tests for rule_pages.py. Run: python3 -m unittest discover tools/site-build"""

import html
import tempfile
import unittest
from pathlib import Path

import rule_pages as rp

SIGMA = """title: Thing Runs
id: 00000000-0000-4000-8000-000000000001
status: experimental
description: >
    A thing ran & did
    <something>. Limitations: it misses the rest.
references:
    - https://umbrasec.dev/research/post
    - https://example.com/a
date: 2026-01-01
modified: 2026-02-03
logsource:
    category: process_creation
    product: windows
detection:
    selection:
        Image|endswith: '\\\\thing.exe'   # note
    condition: selection
falsepositives:
    - An admin who runs
      the thing.
level: high
"""
KQL = """// UMBRASEC sigma-pack - Thing in the cloud (T1000)
// Things that ran.
// Source writeup: https://umbrasec.dev/research/post
// Tuning: leave out
// the build host.
// Limitation: something else.
let Days = 7;
Table
// a comment
| where A == 1
"""
PACK = """<head><link rel="stylesheet" href="../../assets/umbra.css">
</head><a href="#main" class="skip-link">Skip</a><nav><a href="../">Tools</a><a href="../../about.html">About</a></nav>"""
ARTICLES = [{"slug": "post", "title": "A post"}]


def row(path):
    return {"path": path, "file": path, "attack": "[T1000](https://attack.mitre.org/techniques/T1000/) Thing &amp; Co", "tactic": "Impact"}


class Pages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "rules").mkdir()
        (self.root / "thing.yml").write_text(SIGMA)
        (self.root / "cloud.kql").write_text(KQL)
        self.rules = rp.load([row("thing.yml"), row("cloud.kql")], self.root, ARTICLES)
        self.sigma, self.kql = self.rules

    def page(self, r, claims, over=None, **data):
        import datetime
        data = {"claims": claims, "reviewed": datetime.date(2026, 2, 4), **data}
        return rp.render(r, self.rules, PACK, "<footer></footer>", over or {}, data)

    def test_sigma_fields(self):
        r = self.sigma
        self.assertEqual((r["title"], r["level"], r["updated"]), ("Thing Runs", "high", "2026-02-03"))
        self.assertEqual(r["lead"], "A thing ran & did <something>.")
        self.assertEqual(r["fps"], ["An admin who runs the thing."])
        self.assertEqual(r["logs"], "Windows process creation")
        self.assertEqual(r["attack"][0][2], "Thing & Co")
        self.assertNotIn("falsepositives", r["shown"])

    def test_kql_fields(self):
        r = self.kql
        self.assertEqual((r["title"], r["lead"]), ("Thing in the cloud", "Things that ran."))
        self.assertEqual(r["tuning"], "Leave out the build host.")
        self.assertTrue(r["shown"].startswith("let Days"))

    def test_series_queries_are_told_apart(self):
        r = rp.parse_kql(KQL.replace("(T1000)", "(T1000), detection 2 of 3"))
        self.assertEqual((r["title"], r["lead"]), ("Things that ran.", "Thing in the cloud, query 2 of 3."))

    def test_page_text_is_escaped(self):
        page = self.page(self.sigma, [{"id": "catches/a-b", "kind": "catches", "rationale": "a <b>", "events": [{"CommandLine": "x <y> \u2013"}]}])
        self.assertIn("did &lt;something&gt;.", page)
        self.assertIn("x &lt;y&gt; \\u2013", page)
        self.assertNotIn("\u2013", page)

    def test_links_move_to_rules_depth(self):
        page = self.page(self.sigma, [])
        self.assertIn('href="../assets/umbra.css"', page)
        self.assertIn('<a href="../tools/">Tools</a><a href="../about.html">', page)
        self.assertIn('<a href="cloud">', page)

    def test_no_blind_spot_is_said_out_loud(self):
        self.assertIn("None recorded yet", self.page(self.sigma, []))

    def test_only_sigma_claims_have_results(self):
        self.assertIn("Latest results", self.page(self.sigma, []))
        page = self.page(self.kql, [])
        self.assertIn("Not run", page)
        self.assertNotIn("Latest results", page)

    def test_overrides(self):
        c = {"id": "catches/npm-x", "kind": "catches", "rationale": "why"}
        self.assertEqual(rp.label_of("catches/iis-rmm", {}), "IIS RMM")
        self.assertEqual(rp.label_of("catches/vssadmin-x", {}), "vssadmin x")
        self.assertEqual(rp.label_of(c["id"], {c["id"]: "Better"}), "Better")
        over = {c["id"]: {"label": "Better", "text": "Said well."}}
        self.assertEqual((rp.label_of(c["id"], over), rp.claim_text(c, [], over)), ("Better", "Said well."))

    def test_false_positive_shows_the_whole_bullet(self):
        c = {"id": "false-positive/a", "kind": "false-positive", "quote": {"text": "An admin who"}}
        self.assertEqual(rp.claim_text(c, self.sigma["fps"], {}), "An admin who runs the thing.")

    def test_only_a_real_issue_is_linked(self):
        c = {"id": "catches/a", "kind": "catches", "rationale": "r", "upstream": "pending"}
        self.assertNotIn("Open issue", self.page(self.sigma, [c]))
        self.assertIn('<a href="https://x.example/1">Open issue</a>', self.page(self.sigma, [{**c, "upstream": "https://x.example/1"}]))

    def test_generated_events(self):
        c = {"generate": {"count": 15, "start": "x", "step_seconds": 1, "template": {"n": "a{i:02d}", "m": 4}}}
        events, note, n = rp.events_of(c, {"path": "/x"})
        self.assertEqual(events, [{"path": "/x", "n": "a01", "m": 4}])
        self.assertEqual((note, n), ("15 of these, 1 second apart, each with a different n.", 15))

    def test_same_point_from_two_sources_shows_once(self):
        claims = [{"id": f"blind-spot/{n}", "kind": "blind-spot"} for n in ("x", "x-rule", "writeup-x", "writeup-y")]
        self.assertEqual([c["id"] for c in rp.pick(claims, ("blind-spot",))], ["blind-spot/x", "blind-spot/writeup-y"])

    def test_sample_address_is_kept_from_cloudflare(self):
        c = {"id": "catches/a", "kind": "catches", "rationale": "r", "events": [{"User": "alice" + "@" + "corp.example"}]}
        self.assertIn("<!--email_off-->", self.page(self.sigma, [c]))
        self.assertNotIn("<!--email_off-->", self.page(self.sigma, []))

    def test_problems(self):
        args = (self.rules, PACK, "", {})
        digests = {r["name"]: rp.digest(r, *args) for r in self.rules}
        write = lambda name, d: (self.root / "rules" / f"{name}.html").write_text(f"<!-- rule page source: {d} -->")
        write("thing", digests["thing"])
        write("gone", "0" * 16)
        self.assertEqual(rp.problems(self.rules, digests, self.root),
                         [("rules/cloud.html", "missing"), ("rules/gone.html", "no pack file with this name")])
        write("cloud", "0" * 16)
        (self.root / "rules" / "gone.html").unlink()
        self.assertEqual(rp.problems(self.rules, digests, self.root), [("rules/cloud.html", "older than its rule")])

    def test_digest_follows_the_rule(self):
        before = rp.digest(self.sigma, self.rules, PACK, "", {})
        self.assertNotEqual(before, rp.digest({**self.sigma, "text": "new"}, self.rules, PACK, "", {}))
        self.assertNotEqual(before, rp.digest(self.sigma, self.rules, PACK, "", {"catches/a": "x"}))

    def test_article_list_is_added_once_and_removed(self):
        plain = f"<p>x</p>\n{rp.ARTICLE_END}<div></div>"
        once = rp.rewrite_article(plain, "post", self.rules, "p")
        self.assertIn('<a href="../rules/thing">Thing Runs</a> <span>Sigma</span>', once)
        self.assertEqual(rp.rewrite_article(once, "post", self.rules, "p"), once)
        self.assertEqual(rp.rewrite_article(once, "post", [], "p"), plain)

    def test_sitemap_and_palette(self):
        self.assertIn("<lastmod>2026-02-03</lastmod>", rp.sitemap([self.sigma]))
        self.assertNotIn("lastmod", rp.sitemap([self.kql]))
        self.assertIn('label: "Thing Runs", hint: "T1000"', html.unescape(rp.palette([self.sigma], lambda s: s)))


if __name__ == "__main__":
    unittest.main()
