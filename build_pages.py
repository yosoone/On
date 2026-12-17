#!/usr/bin/env python3
"""Give On's pages what search engines and link previews need.

    python3 build_pages.py

On draws its issues in the browser, from assets/issues.js and assets/items.js.
Search engines read little of that, so this script:

  - makes a real page for every issue at  on.yoso.one/issue-<number>.html , a copy of
    issue.html with the issue's title and pieces already written in;
  - writes each page's head block (title, description, canonical address, link
    preview for social media, structured data), between <!-- seo --> marks;
  - writes the current issue into the front page and the list of issues into
    issues.html, between <!-- prerender --> marks, for readers without script;
  - writes sitemap.xml, with the pictures shown on each page.

The script in the browser draws the same things again on top, so nothing changes
for readers. build.py runs this after every gathering, so new issues and new work
appear by themselves. Never edit the issue-<number>.html pages or sitemap.xml by hand.
Needs Node (to read the two .js files).
"""
import html
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = "https://on.yoso.one/"
NAME = "On"
DESC = ("On is Yoso's magazine: each moon gathers new notes, photographs, paintings "
        "and short texts from his sites in Miyazaki, Japan.")
MARK = "images/yoso-mark.png"
PERSON = "https://hub.yoso.one/#yoso"
SOURCE_NAMES = {}


def load():
    js = r"""
      global.window = {};
      const vm = require("vm"), fs = require("fs");
      for (const f of ["assets/items.js", "assets/issues.js", "assets/moons.js"])
        vm.runInThisContext(fs.readFileSync(f, "utf8"));
      process.stdout.write(JSON.stringify({items: window.ON_ITEMS || [], sources: window.ON_SOURCES || [],
        issues: window.ON_ISSUES || [], moons: (window.ON_MOONS || {}).months || []}));
    """
    out = subprocess.run(["node", "-e", js], cwd=HERE, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def jst(s):
    if not s:
        return None
    if len(s) == 10:
        s += "T12:00:00+09:00"
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def issue_pieces(issue, items, key="pieces"):
    """The same choice as issuePieces() in assets/on.js."""
    by_link, by_uid = {}, {}
    for it in items:
        by_uid[it["uid"]] = it
        if it["link"] not in by_link or by_link[it["link"]].get("gone"):
            by_link[it["link"]] = it
    listed = []
    for ref in issue.get(key) or []:
        if isinstance(ref, dict) and ref.get("ref"):
            f = by_link.get(ref["ref"]) or by_uid.get(ref["ref"])
            if f:
                listed.append(f)
        elif isinstance(ref, dict):
            listed.append(dict(ref, inline=True))
        else:
            f = by_link.get(ref) or by_uid.get(ref)
            if f:
                listed.append(f)
    listed = [p for p in listed if p.get("inline") or (p.get("source") and True) or not p.get("gone")]
    if key != "pieces" or not issue.get("opens") or issue.get("number", 0) < 1:
        return listed
    have = {p.get("link") for p in listed if p.get("link")}
    start = jst(issue.get("since") or issue["opens"]).replace(hour=0, minute=0, second=0)
    end = jst(issue["closes"]).replace(hour=23, minute=59, second=59) if issue.get("closes") else None
    moon = []
    for it in items:
        t = jst(it.get("date"))
        if it.get("backlog") or it.get("source") == "vault" or not t or t < start or (end and t > end) or it["link"] in have:
            continue
        have.add(it["link"])
        moon.append(it)
    allp = listed + moon
    far = datetime(9999, 1, 1).astimezone()
    return sorted(allp, key=lambda p: -(jst(p.get("date")) or far).timestamp())


def e(s):
    return html.escape(str(s or ""), quote=True)


def fmt_date(s):
    d = jst(s)
    return f"{d.day} {d.strftime('%B %Y')}" if d else ""


def piece_html(p):
    if p.get("inline"):
        body = f'<h3 class="piece-title">{e(p.get("title"))}</h3>'
        for k in ("quote", "text"):
            if p.get(k):
                body += f'<p class="piece-summary">{e(p[k][:600])}</p>'
        return f'<li class="piece text"><div class="piece-body">{body}</div></li>'
    src = SOURCE_NAMES.get(p.get("source"), "")
    img = ""
    if p.get("image"):
        img = f'<div class="piece-img"><img src="{e(p["image"])}" alt="{e(p.get("alt") or p.get("title"))}" loading="lazy"></div>'
    meta = " · ".join(x for x in (src, fmt_date(p.get("date"))) if x)
    body = (f'<p class="piece-meta">{e(meta)}</p><h3 class="piece-title">{e(p.get("title"))}</h3>'
            + (f'<p class="piece-summary">{e(p.get("summary"))}</p>' if p.get("summary") and not p.get("image") else ""))
    inner = img + f'<div class="piece-body">{body}</div>'
    if p.get("gone") or not p.get("link"):
        return f'<li class="piece{"" if img else " text"}">{inner}</li>'
    return f'<li class="piece{"" if img else " text"}"><a href="{e(p["link"])}">{inner}</a></li>'


def image_size(f):
    """Width and height of a JPEG or PNG, read from its header (no extra modules)."""
    b = f.read_bytes()
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    i = 2
    while i < len(b) - 9 and b[:2] == b"\xff\xd8":
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    return None


def local_image(url):
    """A picture On keeps itself, with its real size, or None."""
    if not url:
        return None
    if url.startswith(SITE):
        f = HERE / url[len(SITE):]
    else:
        m = re.match(r"https://([^/]+)/(.+)$", url)
        if not m:
            return None
        hits = list((HERE / "data" / "kept").glob("*/" + (m.group(1) + "/" + m.group(2)).replace("/", "-")))
        f = hits[0] if hits else None
    if not f or not f.exists():
        return None
    size = image_size(f)
    return (url,) + size if size else None


def preview_image(pieces):
    for p in pieces:
        for u in (p.get("full"), p.get("image")):
            found = local_image(u)
            if found:
                return found + ((p.get("alt") or p.get("title") or ""),)
    return (SITE + MARK, 128, 128, "Yoso's gold kanji mark")


def head(title, desc, url, image, graph):
    img, w, h, alt = image
    card = "summary" if img.endswith(MARK) else "summary_large_image"
    ld = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=1)
    return f"""<!-- seo: written by build_pages.py -->
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<meta name="author" content="Yoso">
<meta name="theme-color" content="#ECEBE6" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#16181A" media="(prefers-color-scheme: dark)">
<link rel="canonical" href="{e(url)}">
<link rel="icon" type="image/png" href="{MARK}">
<link rel="apple-touch-icon" href="{MARK}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{NAME}">
<meta property="og:locale" content="en_GB">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(img)}">
<meta property="og:image:width" content="{w}">
<meta property="og:image:height" content="{h}">
<meta property="og:image:alt" content="{e(alt)}">
<meta name="twitter:card" content="{card}">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{e(img)}">
<script type="application/ld+json">
{ld}
</script>
<!-- /seo -->"""


def set_head(page, block):
    if "<!-- seo:" in page:
        return re.sub(r"<!-- seo:.*?<!-- /seo -->", lambda m: block, page, flags=re.S)
    # first run: replace the old title, description and og lines
    page = re.sub(r'<title>.*?</title>\n(?:<meta name="description"[^>]*>\n)?(?:<meta property="og:[^"]+"[^>]*>\n)*',
                  lambda m: block + "\n", page, count=1, flags=re.S)
    return page


def set_block(page, name, content):
    start, end = f"<!-- prerender:{name} -->", f"<!-- /prerender:{name} -->"
    if start in page:
        return re.sub(re.escape(start) + r".*?" + re.escape(end), lambda m: start + content + end, page, flags=re.S)
    return page


BASE_GRAPH = [
    {"@type": "WebSite", "@id": SITE + "#website", "name": NAME, "url": SITE, "inLanguage": "en-GB",
     "publisher": {"@id": PERSON}},
    {"@type": "Person", "@id": PERSON, "name": "Yoso", "url": "https://hub.yoso.one/",
     "homeLocation": {"@type": "Place", "name": "Miyazaki, Japan"}},
    {"@type": "Periodical", "@id": SITE + "#periodical", "name": NAME, "url": SITE, "inLanguage": "en-GB",
     "description": DESC, "author": {"@id": PERSON}, "publisher": {"@id": PERSON}},
]


def issue_name(is_):
    return f"On, No. {is_['number']}" + (f": {is_['title']}" if is_.get("title") else "")


def issue_desc(is_, pieces):
    if is_.get("intro"):
        d = " ".join(is_["intro"].split())
    else:
        span = ""
        if is_.get("opens") and is_.get("closes"):
            span = f", the moon from {fmt_date(is_['opens'])} to {fmt_date(is_['closes'])}"
        d = f"Issue {is_['number']} of On, Yoso's magazine{span}: {len(pieces)} pieces of new work from his sites."
    return d if len(d) <= 160 else d[:157].rsplit(" ", 1)[0] + "…"


def issue_graph(is_, url, pieces):
    g = {"@type": "PublicationIssue", "@id": url + "#issue", "issueNumber": str(is_["number"]),
         "name": issue_name(is_), "url": url, "isPartOf": {"@id": SITE + "#periodical"},
         "author": {"@id": PERSON}, "inLanguage": "en-GB"}
    if is_.get("date"):
        g["datePublished"] = is_["date"]
    parts = [{"@type": "CreativeWork", "name": p.get("title"), "url": p.get("link")}
             for p in pieces if not p.get("inline") and p.get("link") and not p.get("gone")]
    if parts:
        g["hasPart"] = parts
    return g


def issue_static(is_, pieces):
    head_ = f'<h2 class="issue-title" id="issue-title">{e(is_.get("title") or "Issue " + str(is_["number"]))}</h2>'
    if is_.get("intro"):
        head_ += f'<p class="issue-intro">{e(is_["intro"])}</p>'
    return head_, "".join(piece_html(p) for p in pieces)


def main():
    data = load()
    items, issues = data["items"], sorted(data["issues"], key=lambda x: -x["number"])
    for s in data["sources"]:
        SOURCE_NAMES[s["key"]] = s["name"]
    sitemap = []  # (url, [(image, title)])

    def imgs(pieces):
        return [(p.get("full") or p["image"], p.get("alt") or p.get("title") or "") for p in pieces if p.get("image")]

    # one page per issue
    shell = (HERE / "issue.html").read_text(encoding="utf-8")
    shell = shell.replace('<meta name="robots" content="noindex, follow">\n', "")
    keep = set()
    for is_ in issues:
        n = is_["number"]
        url = f"{SITE}issue-{n}.html"
        pieces = issue_pieces(is_, items)
        page = shell.replace('<html lang="en" data-page="issue">', f'<html lang="en" data-page="issue" data-issue="{n}">')
        page = set_head(page, head(issue_name(is_) + " · Yoso", issue_desc(is_, pieces), url, preview_image(pieces),
                                   BASE_GRAPH + [issue_graph(is_, url, pieces)]))
        h, li = issue_static(is_, pieces)
        page = re.sub(r'(<div class="issue-feature" id="issue-head">).*?(</div>)', lambda m: m.group(1) + h + m.group(2), page, count=1, flags=re.S)
        page = page.replace('<ul class="stream" id="issue-pieces" style="margin-top:2rem"></ul>',
                            f'<ul class="stream" id="issue-pieces" style="margin-top:2rem">{li}</ul>', 1)
        (HERE / f"issue-{n}.html").write_text(page, encoding="utf-8")
        keep.add(f"issue-{n}.html")
        sitemap.append((url, imgs(pieces), is_.get("date")))
    for f in HERE.glob("issue-*.html"):
        if re.fullmatch(r"issue-\d+\.html", f.name) and f.name not in keep:
            f.unlink()

    # front page: the current issue
    cur = issues[0] if issues else None
    p = HERE / "index.html"
    page = p.read_text(encoding="utf-8")
    pieces = issue_pieces(cur, items) if cur else []
    page = set_head(page, head("On · Yoso's magazine, by the moon", DESC, SITE, preview_image(pieces),
                               BASE_GRAPH + ([issue_graph(cur, f"{SITE}issue-{cur['number']}.html", pieces)] if cur else [])))
    if cur:
        h, li = issue_static(cur, pieces)
        page = set_block(page, "head", h)
        page = set_block(page, "pieces", li)
    p.write_text(page, encoding="utf-8")
    sitemap.insert(0, (SITE, imgs(pieces), cur.get("date") if cur else None))

    # list of issues
    p = HERE / "issues.html"
    page = p.read_text(encoding="utf-8")
    graph = BASE_GRAPH[:2] + [dict(BASE_GRAPH[2], hasPart=[{"@id": f"{SITE}issue-{x['number']}.html#issue"} for x in issues])]
    page = set_head(page, head("On · All issues of Yoso's magazine", "Every issue of On, Yoso's magazine: one for each moon, "
                               "gathering new notes, photographs, paintings and short texts.", SITE + "issues.html",
                               preview_image([]), graph))
    lis = "".join(f'<li><a href="issue-{x["number"]}.html"><span class="no">No. {x["number"]}</span>'
                  f'<span class="t">{e(x.get("title") or "Issue " + str(x["number"]))}</span>'
                  f'<span class="d">{e(fmt_date(x.get("date")))}</span></a></li>' for x in issues)
    page = set_block(page, "issues", lis)
    p.write_text(page, encoding="utf-8")
    sitemap.insert(1, (SITE + "issues.html", [], issues[0].get("date") if issues else None))

    # the year of moons
    p = HERE / "moons.html"
    page = p.read_text(encoding="utf-8")
    page = set_head(page, head("On · The year of moons", "The old Japanese lunar year, month by month: each moon's "
                               "name, its nights, the 24 solar terms and the 72 seasons, from On, Yoso's magazine.",
                               SITE + "moons.html", preview_image([]),
                               BASE_GRAPH + [{"@type": "WebPage", "@id": SITE + "moons.html", "url": SITE + "moons.html",
                                              "name": "The year of moons", "isPartOf": {"@id": SITE + "#website"}}]))
    p.write_text(page, encoding="utf-8")
    sitemap.insert(2, (SITE + "moons.html", [], None))

    # sitemap.xml
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
         'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">']
    for url, ims, day in sitemap:
        x.append(f"  <url><loc>{e(url)}</loc>")
        for src, cap in ims:
            x.append(f"    <image:image><image:loc>{e(src)}</image:loc></image:image>")
        x.append("  </url>")
    x.append("</urlset>\n")
    (HERE / "sitemap.xml").write_text("\n".join(x), encoding="utf-8")
    print(f"Made {len(keep)} issue page(s) and sitemap.xml ({len(sitemap)} pages).")


if __name__ == "__main__":
    sys.exit(main())
