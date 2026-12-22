# site-build

One generator, one source of truth. Adding a research article used to mean
hand-editing seven places (the article, the research index card + count, the
homepage featured rows, `feed.xml`, `sitemap.xml`, the command palette, and the
prev/next nav on two articles). Every one of those was a chance to desync. This
removes that whole class of mistake.

It reads two manifests: `research/articles.json` for the articles, and the ATT&CK
coverage table in `tools/sigma-pack/README.md` for the sigma pack.

## How publishing works now

1. Write the article HTML in `research/<slug>.html` (copy an existing one; keep
   the standard footer nav block so the generator can find it).
2. Add one entry to `research/articles.json`, at the **top** of the `articles`
   array (newest first).
3. Run the generator:

   ```sh
   python3 tools/site-build/build_indexes.py
   ```

4. Commit. The `.githooks/pre-commit` hook runs `--check`. On drift it
   regenerates and stages the files it rewrote into the same commit, so a
   forgotten step can't ship. It stops first if one of those files, or
   `articles.json`, the sigma-pack README or the generator, has unstaged edits,
   so unrelated work never rides along: stage or stash them and commit again. It blocks the commit if regeneration fails, or for what it
   cannot fix: a research page missing from `research/articles.json`, or a
   sigma-pack rule file and the
   ATT&CK table in `tools/sigma-pack/README.md` that disagree (a file missing from
   the table, or a row with no file). It also scans the staged changes with
   gitleaks and refuses to commit if gitleaks is not installed. Enable it once per
   clone with `git config core.hooksPath .githooks` (needs python3 and gitleaks).

## What the generator owns

It rewrites only the regions fenced by `AUTO:*` markers, plus each article's
footer nav (located by its container class). Everything else - article bodies,
hand-written prose, channel boilerplate, the guide and tooling sitemap entries -
is never touched.

| File | Region | Marker |
| --- | --- | --- |
| `index.html` | hero "Read the latest research" button (latest 1) | `<!-- AUTO:hero ... -->` |
| `index.html` | homepage featured trio (latest 3) | `<!-- AUTO:featured ... -->` |
| `research/index.html` | category filter chips (only categories with articles) | `<!-- AUTO:filters ... -->` |
| `research/index.html` | article card grid | `<!-- AUTO:cards ... -->` |
| `research/index.html` | "N published so far" count | `<!-- AUTO:count ... -->` |
| `feed.xml` | `<lastBuildDate>` + every `<item>` | `<!-- AUTO:builddate ... -->`, `<!-- AUTO:items ... -->` |
| `sitemap.xml` | per-article research `<url>` entries | `<!-- AUTO:research ... -->` |
| `assets/umbra.js` | command-palette "Articles" entries | `/* AUTO:articles ... */` |
| `tools/sigma-pack/index.html` | ATT&CK coverage table (from the table in `tools/sigma-pack/README.md`) | `<!-- AUTO:sigmapack ... -->` |
| `index.html` | hero trace-to-rule reel and its counter (from the pack, the detections claims and `tools/site-build/hero-reel.json`) | `<!-- AUTO:reel ... -->`, `<!-- AUTO:reelhead ... -->` |
| `research/<slug>.html` | prev/next footer nav | located structurally (no marker) |
| `research/<slug>.html` | JSON-LD `dateModified` + `article:modified_time` meta, only when `updated` is set | the line after `datePublished` / `article:published_time` |
| standard site pages (see below) | shared site footer (depth-aware links) | the whole `<footer>` element is replaced (no marker) |

The count is computed, so "Three/Six published so far" can never go stale again.
Articles are sorted by date (newest first); equal dates keep manifest order.

The shared footer is defined once in `render_footer()` and written into every
standard site page (`index.html`, `about.html`, `tools/index.html`,
`tools/sigma-pack/index.html`, `guide/*.html` and `research/*.html`; `404.html`
keeps its own footer), with relative links adjusted for page depth. New pages just
need any `<footer>...</footer>` placeholder - the generator replaces it wholesale -
which you get for free by copying an existing page.

## Links

Internal links use the URLs Pages actually serves: `about`, `research/<slug>`,
`guide/`, `tools/sigma-pack/` and `./` for the home page from a root page.
Pages 308-redirects `x.html` to `x` and `dir/index.html` to `dir/`, so a `.html`
link still works but costs every visitor and crawler a redirect. The generator
emits the extensionless form; write hand-made links the same way. Preview with
`npx wrangler pages dev .`, which follows the same rules (a plain static file
server or `file://` does not). The feed `<guid>` keeps its `.html` form on
purpose (see `render_feed_items`).

## Manifest fields (`research/articles.json`)

Per article: `slug`, `title`, `nav_title` (short label for prev/next), `category`
(`threat` | `detection` | `ai` | `tooling`), `date` (`YYYY-MM-DD`), `read_min`,
`home_blurb` (homepage row), `card_blurb` (research index card, one or two sentences,
about 160 characters), `feed_desc` (RSS),
and a `palette` object (`label`, `hint`, `icon`, `keywords`).

Optional: `updated` (`YYYY-MM-DD`), the date of the article's latest dated
"Updated" note. The sitemap `<lastmod>` uses it instead of `date`, so search
engines recrawl changed articles, and the article gets a JSON-LD `dateModified` and an
`article:modified_time` meta with the same date (both are removed again if the field
goes). Set it whenever you add such a note; the feed
and the sort order still use `date`. The hand-written sitemap entries (home,
guide, research index, tools, about) are bumped by hand when those pages change
in substance; footer-only regenerations do not count.

Use **raw** text: literal `&` and `"`. The generator escapes per output format
(HTML/XML entity-escaping for the pages and feed, JS-string escaping for the
palette). Do not pre-escape.

## Share images

Each article has its own 1200 x 630 card in `assets/og/<slug>.png`, drawn by
`og_cards.py` from its category, `nav_title` and `article:tag` metas (CVE and
ATT&CK ids first, three at most). `build_indexes.py` points the article's
`og:image`, `twitter:image` and JSON-LD `image` at it. After adding an article,
or changing its `nav_title`, category or tags, run
`python3 tools/site-build/og_cards.py` and `git add assets/og`. `--check` fails
while a card is missing or older than its article; it reads a digest stored in
the PNG, so CI needs no drawing libraries. Drawing needs pycairo and PyGObject
and uses the fonts cached by `tools/brand-video`. Bump `DESIGN` in the script
after changing the design. Every other page keeps `assets/og.png`.

## Rule pages

Each sigma-pack file has a page at `/rules/<name>`, written by `rule_pages.py`
from the rule file, its row in the pack README, its claims in
`../detections/claims/<name>.yml` and `research/articles.json`. The same run adds
the links to it: the pack table, the end of each article the rule names, the
sitemap, the command palette and the cards on `/exploited`.

- After changing a rule or its claims, run `build_indexes.py` and
  `git add rules`. Pages are only written where `../detections` sits next to this
  repo.
- `--check` fails on a page that is missing, older than its rule, or left over
  from a deleted rule. In CI there are no claims, so an edit to the claims alone
  is only caught by a local run.
- Labels come from the claim ids. Put better wording in `rule-pages.json`:
  `"<claim id>": "label"`, or `{"label": ..., "text": ...}` when the quoted
  explanation is only part of a sentence. An id that no longer exists stops the
  build.
- KQL pages say that their claims are not run, because CI has no Kusto engine.

## Commands

```sh
python3 tools/site-build/build_indexes.py          # regenerate (writes changes)
python3 tools/site-build/build_indexes.py --check   # hook guard: exit 1 on drift, writes nothing
python3 tools/site-build/build_indexes.py --list-drift  # print the files a regen would rewrite
```

`--check` also exits 1, even with no drift, when a `research/*.html` page is
missing from `articles.json`, when a site page lacks the "Skip to content" link
or the `<main id="main">` landmark, when a page has an internal link written as
`.html` (outside `<pre>` blocks), when a page does not have exactly one
`<meta name="description">` or its decoded text is over 160 characters (search
engines cut the snippet there; aim for about 155, and `og:description` and
`twitter:description` are not checked), when the sha256 of an inline script in
`404.html` is missing from the Content-Security-Policy lines in `_headers` (it
prints the new hash), when a sigma-pack `rules/**/*.yml` or
`queries/**/*.kql` file has no row in the ATT&CK table, or when a table row
points at a file that doesn't exist.

It also exits 1 when a sigma-pack rule's `detection` map, or one list item of
it, names the same field twice, such as `CommandLine|contains` next to
`CommandLine|endswith`. Sigma allows that and sigma-cli passes it, but Chainsaw
refuses to load the rule ("No valid detection rules were found"). Split it
instead: one list item per value with the shared string under `|contains|all`,
or two selections joined in the `condition`. The scan reads the `detection:`
block of each YAML document line by line, so it needs no YAML library. It sees
block-style, unquoted keys only: a quoted key (`'CommandLine|contains':`) or a
flow-style map (`{CommandLine|contains: a, CommandLine|endswith: b}`) is not
checked, so write detection maps in the pack's usual block style.

The homepage hero's trace-to-rule reel is generated too, by `hero_reel.py`:
one example per sigma-pack file, each with its ATT&CK technique (from the
README coverage table), one synthetic event from its claims in
`../detections/claims/<rule>.yml`, and the rule or query lines that catch it,
with the matching values highlighted on both sides. Nothing in it is typed by
hand, so a rule or claim edit shows up as drift in `index.html` and the hook
regenerates it. `tools/site-build/hero-reel.json` lists every pack file once,
in reel order, with optional overrides (technique, tactic, claim, event fields,
rule lines, highlighted fields; the fields are documented at the top of
`hero_reel.py`). A pack file missing from it, a claim that is gone or does not
expect a match, a rule line that is no longer in the file, or an excerpt that
leaves lines out without a `...` line stops the build. The claims live in the
detections repo, so the reel is rebuilt and checked only where that checkout
sits next to this one, as in the workspace (it also needs PyYAML); a lone clone
leaves it as committed. KQL claims are not executed yet (no Kusto engine in
CI), and their examples say so.

## KEV coverage

`kev-coverage.json` is hand-kept: one entry per CVE named in a pack rule, a pack
query or a research page, with a tier (`rule`, `partial`, `writeup`, `none`). The
tier is a judgement, because a rule that merely mentions a CVE is not coverage.
The generator turns it into `assets/kev-coverage.json`, which `/api/exploited`
reads, and the Detections shipped cards on `/exploited`. Claim counts come from
`../detections/claims`, so a claims edit drifts those files the way it drifts the
hero reel.

`--check` fails on a CVE with no entry, a tier without the rule or article behind
it, a rule or article that no longer names the CVE, and an ATT&CK id missing from
the rule's tags. Tests: `python3 -m unittest discover -s tools/site-build -p 'test_*.py'`.

The `kev` flag can only be checked online: `node tools/local-sync/sync-exploited.mjs`
reports any mapped CVE that has joined or left KEV. Run it when refreshing the KEV
snapshot.
