"""
rule_pages.py - one page per sigma-pack rule or query, at /rules/<name>.

Everything on a page comes from files that already exist: the rule file, its
row in the ATT&CK table (tools/sigma-pack/README.md), its claims in
../detections/claims/<name>.yml and research/articles.json. The claims give
the sections: what it catches, what sets it off by mistake, what it misses and
what it correctly ignores, each with the synthetic event the harness uses.

A claim's label is made from its id. tools/site-build/rule-pages.json holds
better wording where that reads badly: {"<rule>": {"<claim id>": "label"}}, or
{"label": ..., "text": ...} where the quoted explanation is only a fragment.

Pages are rendered only where the detections checkout sits next to this repo.
Each page carries a digest of everything on it except the claims, so CI, which
has no claims, can still tell that a page is missing or older than its rule.
"""

import hashlib
import html
import json
import re
import sys

PAGE_DIR = "rules"
SHOWN = 5          # claims shown per section before the rest fold away
MORE_EVENTS = 12   # extra events listed under one claim
LEAD_CAP = 330     # characters of the intro
DESC_CAP = 155

KINDS = {  # section id -> (heading, claim kinds, note for Sigma, note for KQL)
    "catches": ("What it catches", ("catches",),
                "Each point is a claim about the rule, with an event that is run against it.",
                "Each point is a claim about the query, with a row it should return."),
    "false-positives": ("What sets it off by mistake", ("false-positive",),
                        "These are harmless and still match. Baseline them before you alert.",
                        "These are harmless and still come back. Baseline them before you alert."),
    "misses": ("What it misses", ("blind-spot",),
               "These get past the rule, and the tests confirm that they do.",
               "These get past the query."),
    "ignores": ("What it correctly ignores", ("near-miss", "excluded"),
                "Close to a match, but not one.", "Close to a match, but not one."),
    "undocumented": ("Known oddities", ("undocumented",),
                     "Behaviour the rule's own notes do not mention.",
                     "Behaviour the query's own notes do not mention."),
}

# How the words of a claim id are written in a label.
WORDS = {w.lower(): w for w in (
    "Claude Codex Copilot Gemini Cursor Devin Kilo Windsurf PowerShell IIS WinSxS DLL AES RC4 SPN SPNs MCP CLI SDK "
    "CI SSH RDP MSP RMM PHP URI URL IDE VM VSS API GUI PE WinRAR AnyDesk ScreenConnect TeamViewer RustDesk "
    "SimpleHelp Linux Windows Amazon Microsoft Huntress MEGAsync WebAdmin GET BloodHound Explorer ACP SysWOW64 "
    "System32 BusyBox Kubernetes Python Win32 OOM GitHub Node Restic").split()}
WORDS.update({"gh": "GitHub", "qchat": "Amazon Q chat", "vscode": "VS Code", "csharp": "C#", "aspnet": "ASP.NET",
              "q": "Q", "poc": "proof-of-concept", "vb": "VB.NET", "ps": "PowerShell"})

# Commands keep their lower case at the start of a label or sentence.
COMMANDS = set("vssadmin wmic wbadmin bcdedit diskshadow reagentc curl irm iwr npx jq nc sed ls tee qchat zsh dash "
               "kubectl mcp litellm.dev".split())

SOURCES = {"process_creation": "process creation", "file_event": "file creation", "webserver": "web server",
           "proxy": "Web proxy", "security": "Security event", "system": "System event", "iis": "IIS"}

DIGEST_RE = re.compile(r"<!-- rule page source: ([0-9a-f]{16}) -->")
ARTICLE_RE = re.compile(r"https://umbrasec\.dev/research/([\w-]+)")
TECH_RE = re.compile(r"\[(T[\d.]+)\]\(([^)]+)\)\s*([^;]+)")
SAMPLE_ADDRESS_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def fail(msg):
    sys.exit(f"error: rule pages: {msg}")


def esc(s):
    """Escaped text. The site writes no en or em dashes, but an event may need one."""
    return html.escape(str(s).replace("\u2013", "\\u2013").replace("\u2014", "\\u2014"), quote=True)


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def cut(s, cap):
    """At most cap characters, ending on a word."""
    return s if len(s) <= cap else s[:cap - 3].rsplit(" ", 1)[0].rstrip(" ,;:-(") + "..."


# ---- reading a pack file (no YAML library: CI runs this part) --------------------

def yaml_blocks(doc):
    """{top-level key: its raw lines} of one YAML document."""
    out, key = {}, None
    for line in doc.splitlines():
        m = re.match(r"([\w-]+):", line)
        if m:
            key = m.group(1)
        if key and not line.startswith("#"):
            out[key] = out.get(key, "") + line + "\n"
    return out


def scalar(block):
    return block.split(":", 1)[1].strip().strip("'\"") if block else ""


def lead_of(text):
    """The first sentence, and the next ones while they fit."""
    out = ""
    for s in re.split(r"(?<=[\w)>\"']\.) (?=[A-Z\"])", text):
        if re.match(r"(Limitations?|Blind spots?)\b", s) or (out and len(out) + len(s) > LEAD_CAP):
            break
        out = f"{out} {s}".strip()
    return out or cut(text, LEAD_CAP)


def parse_sigma(text):
    docs = [yaml_blocks(d) for d in re.split(r"^---\s*$", text, flags=re.M)]
    first = docs[0]
    logs = []
    for d in docs:
        vals = dict(re.findall(r"^\s+(product|category|service):\s*(\S+)", d.get("logsource", ""), re.M))
        name = " ".join(SOURCES.get(vals[k], vals[k].capitalize()) for k in ("product", "service", "category") if k in vals)
        name = name[:1].upper() + name[1:]
        if name and name not in logs:
            logs.append(name)
    fps = [squash(x).strip("'\"") for x in
           re.split(r"^    - ", first.get("falsepositives", "").split("\n", 1)[-1], flags=re.M) if x.strip()]
    shown = "---\n".join("".join(d[k] for k in ("name", "correlation", "logsource", "detection") if k in d) for d in docs)
    return {
        "title": scalar(first["title"]), "lead": lead_of(squash(first["description"].split("\n", 1)[1])),
        "level": scalar(first.get("level", "")), "status": scalar(first.get("status", "")),
        "updated": scalar(first.get("modified") or first["date"]), "logs": ", ".join(logs), "fps": fps, "tuning": "",
        "refs": re.findall(r"^\s+- (https?://\S+)$", first.get("references", ""), re.M), "shown": shown,
    }


def parse_kql(text):
    """The header comment has a fixed shape: name, what it returns, writeup, then notes."""
    lines = text.splitlines()
    n = next(i for i, ln in enumerate(lines) if ln.strip() and not ln.startswith("//"))
    head = [ln[2:].strip() for ln in lines[:n]]
    title = re.sub(r"\s*\((T[\d./ T]+)\)$", "", head[0].split(" - ", 1)[1])
    lead = squash(head[1])
    series = re.match(r"(.*?)\s*\(T[\d.]+\), detection (\d) of (\d)$", head[0].split(" - ", 1)[1])
    if series:  # queries that share one name are told apart by what they return
        title, lead = lead, f"{series[1]}, query {series[2]} of {series[3]}."
    tuning, on = [], False
    for ln in head:
        if re.match(r"(False positive|Limitation):", ln):
            on = False
        elif ln.startswith("Tuning:"):
            on, ln = True, ln[len("Tuning:"):]
        if on:
            tuning.append(ln)
    tuning = squash(" ".join(tuning))
    return {"title": title, "lead": lead if lead.endswith(".") else lead + ".", "level": "", "status": "", "updated": "",
            "logs": "", "fps": [], "tuning": tuning[:1].upper() + tuning[1:], "refs": [],
            "shown": "\n".join(lines[n:]) + "\n"}


def load(rows, sigma_dir, articles):
    """One dict per pack file, in README order, from the pack alone."""
    titles = {a["slug"]: a["title"] for a in articles}
    out = []
    for row in rows:
        path = sigma_dir / row["path"]
        if not path.is_file():
            continue  # build_indexes reports the dangling row
        text = path.read_text(encoding="utf-8")
        kql = path.suffix == ".kql"
        r = parse_kql(text) if kql else parse_sigma(text)
        slugs = [s for s in dict.fromkeys(ARTICLE_RE.findall(text)) if s in titles]
        r.update({"name": path.stem, "file": row["path"], "kql": kql, "text": text,
                  "attack": [(a, u, squash(html.unescape(t))) for a, u, t in TECH_RE.findall(html.unescape(row["attack"]))],
                  "tactic": squash(html.unescape(row["tactic"])), "articles": [(s, titles[s]) for s in slugs]})
        out.append(r)
    names = [r["name"] for r in out]
    if len(set(names)) != len(names):
        fail("two pack files share a name, so their pages would collide")
    return out


# ---- claims ----------------------------------------------------------------------

def capital(s):
    return s if s.split(" ", 1)[0] in COMMANDS else s[0].upper() + s[1:]


def label_of(claim_id, over):
    if claim_id in over:
        return over[claim_id]["label"] if isinstance(over[claim_id], dict) else over[claim_id]
    text = " ".join(WORDS.get(w, w) for w in claim_id.split("/", 1)[1].split("-"))
    return capital(text)


def as_sentence(s):
    s = re.sub(r"^(or|and|so|but) ", "", squash(s))
    if s[0] == "(" and s[-1] == ")" and s.count("(") == 1:
        s = s[1:-1]
    s = capital(s)
    return s if s[-1] in ".!?" else s.rstrip(",;:") + "."


def claim_text(c, fps, over):
    if isinstance(over.get(c["id"]), dict):
        return over[c["id"]]["text"]
    quote = squash((c.get("quote") or {}).get("text") or "")
    if not quote:
        return as_sentence(c.get("rationale") or c.get("summary"))
    if c["kind"] == "false-positive":  # the whole bullet reads better than the quoted part
        quote = next((f for f in fps if quote in f), quote)
    return as_sentence(quote)


def value_html(v):
    v = json.dumps(v) if isinstance(v, (dict, list, bool)) else str(v)
    return esc(v.replace("\t", "\\t").replace("\n", "\\n")) or '<span class="f">(empty)</span>'


def event_html(ev):
    """An event's own fields. A lone command line needs no field name."""
    rows = [(k, v) for k, v in ev.items() if not k.startswith("_")]
    if [k for k, _ in rows] == ["CommandLine"]:
        return f'<code class="ev">{value_html(rows[0][1])}</code>'
    return '<code class="ev">' + "\n".join(f'<span class="f">{esc(k)}</span> {value_html(v)}' for k, v in rows) + "</code>"


def events_of(c, defaults):
    """(events to show, a note on how they are matched, the number the test runs)."""
    gen = c.get("generate")
    if gen:
        first, second = ({k: (v.format(i=i) if isinstance(v, str) else v) for k, v in gen["template"].items()} for i in (1, 2))
        gap = gen["step_seconds"]
        note = f"{gen['count']} of these, {gap} second{'' if gap == 1 else 's'} apart"
        varies = [k for k in first if first[k] != second[k]]
        if varies:
            note += f", each with a different {' and '.join(varies)}"
        return [{**defaults, **first}], note + ".", gen["count"]
    events = c.get("events") or []
    note = "Matched together, in order." if c.get("mode") == "sequence" and len(events) > 1 else ""
    return events, note, len(events)


def claim_html(c, data, r, over):
    defaults = data.get("event_defaults") or {}
    events, note, _ = events_of(c, defaults)
    # an event that adds nothing to the defaults is shown as the defaults
    shown = [event_html(e if any(not k.startswith("_") for k in e) else defaults) for e in events]
    out = [f'<li><h3>{esc(label_of(c["id"], over))}</h3>', f"<p>{esc(claim_text(c, r['fps'], over))}</p>"]
    if str(c.get("upstream", "")).startswith("https://"):  # it may also say "pending"
        out.append(f'<p><a href="{esc(c["upstream"])}">Open issue</a></p>')
    out += shown[:1]
    if note:
        out.append(f'<p class="how">{esc(note)}</p>')
    rest = shown[1:]
    if rest:
        word = "row" if r["kql"] else "event"
        left = len(rest) - MORE_EVENTS
        tail = f'<p class="how">And {left} more in the claims file.</p>' if left > 0 else ""
        out.append(f'<details><summary>{len(rest)} more {word}{"s" if len(rest) > 1 else ""}</summary>'
                   + "".join(rest[:MORE_EVENTS]) + tail + "</details>")
    return "".join(out) + "</li>"


def pick(claims, kinds):
    """Claims of these kinds. The ledger may state one point twice, once per
    source ("x" with "x-rule" or "writeup-x"); the page shows it once."""
    ids = {c["id"] for c in claims}

    def twin(cid):
        kind, name = cid.split("/", 1)
        return ((name.endswith("-rule") and f"{kind}/{name[:-5]}" in ids)
                or (name.startswith("writeup-") and f"{kind}/{name[8:]}" in ids))
    return [c for c in claims if c["kind"] in kinds and not twin(c["id"])]


def section(sid, r, data, over):
    head, kinds, sigma_note, kql_note = KINDS[sid]
    claims = pick(data["claims"], kinds)
    if not claims:
        if sid == "misses":
            return (f'<div class="s" id="{sid}"><h2>{head}</h2><p class="n">None recorded yet. That is a gap in the '
                    f'notes, not a sign that this {"query" if r["kql"] else "rule"} sees everything.</p></div>')
        return ""
    items = [claim_html(c, data, r, over) for c in claims]
    more = ""
    if len(items) > SHOWN + 1:
        more = (f'<details class="rest"><summary>Show {len(items) - SHOWN} more</summary>'
                f'<ul class="cl">{"".join(items[SHOWN:])}</ul></details>')
        items = items[:SHOWN]
    return (f'<div class="s" id="{sid}"><h2>{head}</h2><p class="n">{kql_note if r["kql"] else sigma_note}</p>'
            f'<ul class="cl">{"".join(items)}</ul>{more}</div>')


# ---- the page ---------------------------------------------------------------------

def paint(text, kql):
    text = esc(text)
    if kql:
        return re.sub(r"^(\s*//.*)$", r'<span class="f">\1</span>', text, flags=re.M)
    return re.sub(r"^(\s*(?:- )?)([\w|-]+)(:)(?=\s|$)", r'\1<span class="k">\2</span>\3', text, flags=re.M)


def shell_parts(pack_page):
    """(head links, nav) of the pack page, with links moved from tools/sigma-pack/ to rules/."""
    def move(t):
        return t.replace("../../", "@@").replace('href="../"', 'href="../tools/"').replace("@@", "../")
    links = re.search(r'<link rel="stylesheet".*?(?=</head>)', pack_page, re.S).group(0).rstrip()
    nav = re.search(r'<a href="#main" class="skip-link">.*?</nav>', pack_page, re.S).group(0)
    return move(links), move(nav)


def fact_rows(r, data):
    kind = "KQL query" if r["kql"] else "Sigma rule"
    rows = []
    if data:
        n, events = len(data["claims"]), sum(events_of(c, {})[2] for c in data["claims"])
        if r["kql"]:
            rows.append(("Tests", f"<b>Not run</b><br>{n} claims are written, but CI has no Kusto engine yet."))
        else:
            rows.append(("Tests", f"<b>{n} claims, {events:,} events</b><br><a href=\"https://github.com/umbrasec-labs/"
                                  'detections/actions/workflows/claims.yml">Latest results</a>'))
    rows.append(("ATT&amp;CK", "<br>".join(f'<a href="{esc(u)}">{a}</a> {esc(t)}' for a, u, t in r["attack"])))
    rows.append(("Tactic", esc(r["tactic"])))
    rows.append(("Type", kind))
    for name, value in (("Logs", r["logs"]), ("Level", r["level"].capitalize()), ("Status", r["status"].capitalize())):
        if value:
            rows.append((name, esc(value)))
    if data:
        day = data["reviewed"]
        rows.append(("Claims reviewed", f"{day.day} {day:%b %Y}"))
    rows.append(("Source", f'<a href="https://github.com/umbrasec-labs/detections/blob/main/claims/{r["name"]}.yml">Claims file</a>'))
    return "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows)


def read_more(r, rules):
    mine = {s for s, _ in r["articles"]}
    if mine:
        related = [o for o in rules if o is not r and mine & {s for s, _ in o["articles"]}]
    else:  # no writeup: the other rules without one that share a technique or a name
        related = [o for o in rules if o is not r and not o["articles"]]
    read = "".join(f'<li><a href="../research/{s}">{esc(t)}</a></li>' for s, t in r["articles"])
    outside = [u for u in r["refs"] if "umbrasec.dev" not in u]
    out = '<div class="s" id="more"><h2>Read more</h2>'
    out += f'<ul class="ln">{read}</ul>' if read else '<p class="n">No writeup yet.</p>'
    if related:
        out += '<h3>Related rules</h3><ul class="ln">'
        out += "".join(f'<li><a href="{o["name"]}">{esc(o["title"])}</a></li>' for o in related) + "</ul>"
    if outside:
        out += f'<details><summary>{len(outside)} outside source{"s" if len(outside) > 1 else ""}</summary><ul class="ln">'
        out += "".join(f'<li><a href="{esc(u)}">{esc(u)}</a></li>' for u in outside) + "</ul></details>"
    return out + "</div>"


def render(r, rules, pack_page, footer, over, data):
    """The page, or (data=None) the page without its claims, which is what the digest covers."""
    links, nav = shell_parts(pack_page)
    word, kind = ("query", "KQL query") if r["kql"] else ("rule", "Sigma rule")
    url = f"https://umbrasec.dev/{PAGE_DIR}/{r['name']}"
    title, desc = esc(r["title"]), esc(cut(f"{kind}: {r['lead']}", DESC_CAP))
    if not r["kql"]:
        use = ('Convert it for your SIEM with <a href="https://github.com/SigmaHQ/sigma-cli">sigma-cli</a>, '
               "and try it on your own logs first.")
    elif re.search(r"^let ", r["shown"], re.M):
        use = "Set the values at the top for your environment, and try it on your own data first."
    else:
        use = "Try it on your own data first."
    pre = '<pre tabindex="0" role="region" aria-label="{}"><code>{}</code></pre>'
    body = [f'<div class="s" id="rule"><h2>The {word}</h2><p class="n">{use}</p>'
            + pre.format(f"The {word}", paint(r["shown"], r["kql"]))
            + "<details><summary>Show the full file</summary>" + pre.format("The full file", paint(r["text"], r["kql"]))
            + "</details></div>"]
    sections = (lambda *ids: [section(s, r, data, over) for s in ids]) if data else (lambda *ids: [])
    body += sections("catches", "false-positives", "misses")
    if r["tuning"]:
        body.append(f'<div class="s" id="tuning"><h2>Tuning</h2><p>{esc(r["tuning"])}</p></div>')
    body += sections("ignores", "undocumented")
    body.append(read_more(r, rules))
    body = "\n".join(b for b in body if b)

    main = f"""<div class="rulepage max-w-[1280px] mx-auto px-8">
        <div class="crumb"><a href="../">home</a> / <a href="../tools/sigma-pack/">rules</a> / {r["name"]}</div>
        <h1>{title}</h1>
        <p class="lead">{esc(r["lead"])}</p>
        <div class="cols">
            <div class="body">
{body}
            </div>
            <aside aria-label="Facts about this {word}"><dl>{fact_rows(r, data)}</dl><a class="get" href="../tools/sigma-pack/{r["file"]}">Get the {word} file</a></aside>
        </div>
    </div>"""
    if SAMPLE_ADDRESS_RE.search(main):  # Cloudflare would rewrite an address in a sample event
        main = f"<!--email_off-->{main}<!--/email_off-->"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title} - {kind} - UMBRASEC</title>
    <meta name="description" content="{desc}">
    <link rel="canonical" href="{url}">
    <meta property="og:type" content="article">
    <meta property="og:site_name" content="UMBRASEC">
    <meta property="og:url" content="{url}">
    <meta property="og:title" content="{title}">
    <meta property="og:description" content="{desc}">
    <meta property="og:image" content="https://umbrasec.dev/assets/og.png">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta property="og:image:alt" content="UMBRASEC - Trace the technique. Forge the rule.">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{title}">
    <meta name="twitter:description" content="{desc}">
    <meta name="twitter:image" content="https://umbrasec.dev/assets/og.png">
    <link rel="alternate" type="application/rss+xml" title="UMBRASEC Research" href="https://umbrasec.dev/feed.xml">
    {links}
</head>
<body class="bg-[#171717] text-[#ccd0cf]" data-base="../">
    <!-- Generated by tools/site-build/rule_pages.py; do not edit by hand. -->
    <!-- rule page source: DIGEST -->
    {nav}

    <main id="main">
    {main}
    </main>

    {footer}

    <script src="../assets/umbra.js" defer></script>
</body>
</html>
"""


def digest(r, rules, pack_page, footer, over):
    page = render(r, rules, pack_page, footer, over, None)
    return hashlib.sha256((page + json.dumps(over, sort_keys=True)).encode()).hexdigest()[:16]


def build(r, rules, pack_page, footer, over, claims_dir):
    import yaml  # only the workspace build needs it

    path = claims_dir / f"{r['name']}.yml"
    if not path.is_file():
        fail(f"no claims file for {r['name']} in ../detections/claims")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    unknown = set(over) - {c["id"] for c in data["claims"]}
    if unknown:
        fail(f"rule-pages.json labels claims that {path.name} does not have: {', '.join(sorted(unknown))}")
    args = (r, rules, pack_page, footer, over)
    return render(*args, data).replace("rule page source: DIGEST", f"rule page source: {digest(*args)}", 1)


def problems(rules, digests, root):
    """[(page, reason)] for pages that are missing, older than their rule, or left over."""
    found = []
    for r in rules:
        rel = f"{PAGE_DIR}/{r['name']}.html"
        if not (root / rel).is_file():
            found.append((rel, "missing"))
            continue
        m = DIGEST_RE.search((root / rel).read_text(encoding="utf-8"))
        if not m or m.group(1) != digests[r["name"]]:
            found.append((rel, "older than its rule"))
    names = {r["name"] for r in rules}
    for p in sorted((root / PAGE_DIR).glob("*.html")):
        if p.stem not in names:
            found.append((f"{PAGE_DIR}/{p.name}", "no pack file with this name"))
    return found


# ---- links from the rest of the site ------------------------------------------------

ARTICLE_END = "        <!-- end-of-article: share + nav -->\n"
ARTICLE_BLOCK_RE = re.compile(r"        <!-- AUTO:rules START -->.*?<!-- AUTO:rules END -->\n\n", re.S)


def rewrite_article(text, slug, rules, path):
    """List the rules that came out of an article above its share row, or drop the
    list when there are none. New articles need no marker of their own."""
    text = ARTICLE_BLOCK_RE.sub("", text)
    if text.count(ARTICLE_END) != 1:
        fail(f"expected exactly one end-of-article comment in {path}")
    mine = [r for r in rules if slug in {s for s, _ in r["articles"]}]
    if not mine:
        return text
    items = "\n".join(
        f'                <li><a href="../{PAGE_DIR}/{r["name"]}">{esc(r["title"])}</a> <span>{"KQL" if r["kql"] else "Sigma"}</span></li>'
        for r in mine)
    block = f"""        <!-- AUTO:rules START -->
        <div class="article-rules mx-auto">
            <h2>Rules from this article</h2>
            <p>Each page shows what the rule catches, what it misses and how it is tested.</p>
            <ul>
{items}
            </ul>
        </div>
        <!-- AUTO:rules END -->

"""
    return text.replace(ARTICLE_END, block + ARTICLE_END)


def sitemap(rules):
    out = []
    for r in rules:
        mod = f"\n    <lastmod>{r['updated']}</lastmod>" if r["updated"] else ""
        out.append(f"  <url>\n    <loc>https://umbrasec.dev/{PAGE_DIR}/{r['name']}</loc>{mod}\n    <priority>0.7</priority>\n  </url>")
    return "\n" + "\n".join(out) + "\n  "


def palette(rules, js):
    out = []
    for r in rules:
        words = f"{r['name']} {r['name'].replace('-', ' ')} {r['tactic']} " + " ".join(f"{a} {t}" for a, _, t in r["attack"])
        keys = " ".join(dict.fromkeys(words.lower().split()))
        out.append(f'    {{ group: "Rules", label: "{js(r["title"])}", hint: "{r["attack"][0][0]}", '
                   f'icon: "fa-filter", href: "{PAGE_DIR}/{r["name"]}", keywords: "{js(keys)}" }},')
    return "\n" + "\n".join(out) + "\n    "
