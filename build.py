#!/usr/bin/env python3
"""Build the site.

Reads   site.json, content/guides/*.md, content/pages/*.md, assets/
Writes  dist/            the live site (upload this folder to your host)
        preview.html     the whole site in one file, for checking on a phone
        shopify-export/  articles and pages ready to import into Shopify later
        TODO.md          every note left for the site owner inside the content

URLs copy Shopify's patterns so nothing moves when the site migrates:
    /blogs/guides                 guide hub
    /blogs/guides/<handle>        one guide
    /pages/<handle>               info page

Needs: pip install markdown pyyaml
"""
import csv
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import markdown
import yaml

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
SITE = json.loads((ROOT / "site.json").read_text())
BLOG = SITE["blog_handle"]
OWNER_NOTE = re.compile(r"<!--\s*OWNER:(.*?)-->", re.S)
AFF_FILE = ROOT / "affiliates.json"
AFFILIATES = json.loads(AFF_FILE.read_text()) if AFF_FILE.exists() else {}
AFF_CODE = re.compile(r"\[\[aff:([a-z0-9-]+)\|([^\]]+)\]\]")
REVIEWS_FILE = ROOT / "reviews.json"   # reader reviews we have checked and approved, keyed by guide handle
REVIEWS = json.loads(REVIEWS_FILE.read_text()) if REVIEWS_FILE.exists() else {}
AFF_NOTICE = "This guide contains affiliate links, marked where they appear. If you buy through one we may earn a commission, at no extra cost to you."


def affiliate_links(body, meta):
    """[[aff:key|link text]] becomes a labelled affiliate link, using the URL saved under
    that key in affiliates.json. Until the key has a URL, the text shows with no link."""
    def swap(m):
        entry = AFFILIATES.get(m.group(1)) or {}
        url = (entry.get("url") or "").strip()
        meta.setdefault("aff_keys", []).append(m.group(1))
        if not url:
            return m.group(2)
        meta["has_aff"] = True
        return (f'<a class="aff" href="{html.escape(url, quote=True)}" rel="sponsored nofollow noopener">{m.group(2)}</a>'
                f' <span class="aff-tag">(affiliate link)</span>')
    return AFF_CODE.sub(swap, body)

DISCLAIMERS = {
    "medical": "This guide is general information, not medical advice. Your hospital team, GP or dermatologist can advise on your own situation.",
    "tax": "This guide is general information, not tax advice. HMRC's rules decide who qualifies, and only you can declare that you do.",
    "costs": "NHS charges and rules change, usually each April. Check the official pages linked below before relying on a figure.",
}


def load(folder):
    items = []
    for path in sorted((ROOT / "content" / folder).glob("*.md")):
        raw = path.read_text()
        _, front, body = raw.split("---", 2)
        meta = yaml.safe_load(front)
        meta["notes"] = [n.strip() for n in OWNER_NOTE.findall(body)]
        body = OWNER_NOTE.sub("", body)
        body = affiliate_links(body, meta)
        meta["html"] = markdown.markdown(body, extensions=["tables", "toc", "attr_list", "def_list"])
        if meta.get("tool"):
            meta["tool_html"] = (ROOT / "tools" / f"{meta['tool']}.html").read_text()
        meta["words"] = len(re.sub(r"<[^>]+>", " ", meta["html"]).split())
        meta["file"] = path.name
        items.append(meta)
    return items


def esc(text):
    return html.escape(str(text), quote=True)


def guide_url(g):
    return f"/blogs/{BLOG}/{g['handle']}"


def page_url(p):
    return f"/pages/{p['handle']}"


def layout(title, description, canonical, main, extra_head=""):
    if len(title) > 62 and " | " in title:  # search results cut long titles, so drop the site name first
        title = title.rsplit(" | ", 1)[0]
    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{SITE['domain']}{canonical}">
<meta property="og:site_name" content="{esc(SITE['name'])}">
<meta property="og:type" content="{'article' if '/blogs/' in canonical and canonical.count('/') > 2 else 'website'}">
<meta property="og:title" content="{esc(title.split(' | ')[0])}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{SITE['domain']}{canonical}">
<meta property="og:image" content="{SITE['domain']}/assets/social.png">
<meta property="og:locale" content="en_GB">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/assets/style.css">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/favicon.ico" sizes="32x32">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
{'<meta name="robots" content="noindex, nofollow">' if SITE.get("noindex") else ""}
{f'<meta name="msvalidate.01" content="{SITE["bing_verification"]}">' if SITE.get("bing_verification") else ""}
{extra_head}
</head>
<body>
{header()}
<main>
{main}
</main>
{footer()}
</body>
</html>
"""


def header():
    return f"""<header class="site-header">
  <a class="brand" href="/">{esc(SITE['name'])}</a>
  <nav aria-label="Main">
    <a href="/blogs/{BLOG}">Guides</a>
    <a href="/pages/wig-finder-quiz">Wig finder</a>
    <a href="/pages/about">About</a>
    <a href="/pages/contact">Contact</a>
  </nav>
</header>"""


def footer():
    links = "".join(f'<a href="{page_url(p)}">{esc(p["title"])}</a>'
                    for p in sorted(PAGES, key=lambda p: p.get("group") != "tools"))
    return f"""<footer class="site-footer">
  <nav aria-label="Footer">{links}</nav>
  <p class="disclosure">{esc(SITE['footer_disclosure'])}</p>
  <p class="small">&copy; {date.today().year} {esc(SITE.get('legal_name', SITE['name']))}</p>
</footer>"""


def card(g):
    return f"""<a class="card" href="{guide_url(g)}">
  <span class="card-cat">{esc(CAT_TITLE[g['category']])}</span>
  <span class="card-title">{esc(g['title'])}</span>
  <span class="card-desc">{esc(g['description'])}</span>
</a>"""


def tool_card(p):
    return f"""<a class="card" href="{page_url(p)}">
  <span class="card-cat">Tool</span>
  <span class="card-title">{esc(p['title'])}</span>
  <span class="card-desc">{esc(p.get('description', ''))}</span>
</a>"""


def sources_block(g):
    rows = []
    for s in g.get("sources", []):
        if isinstance(s, dict):  # a source title containing ": " is read by YAML as a mapping
            s = ": ".join(f"{k}: {v}" if v is not None else str(k) for k, v in s.items()) if len(s) > 1 else "%s: %s" % next(iter(s.items()))
        label, url = [x.strip() for x in s.rsplit("|", 1)]
        rows.append(f'<li><a href="{esc(url)}" rel="noopener">{esc(label)}</a></li>')
    if not rows:
        return ""
    return f'<section class="sources"><h2 id="sources">Sources</h2><ul>{"".join(rows)}</ul></section>'


def nice_date(value):
    try:
        return date.fromisoformat(str(value)).strftime("%-d %B %Y")
    except ValueError:
        return str(value)


def stars(n):
    n = int(round(n))
    return f'<span class="stars" role="img" aria-label="{n} out of 5 stars">{"★" * n}<span class="stars-off">{"★" * (5 - n)}</span></span>'


def review_form(handle, product):
    """The form readers use to send us a review. It posts to /api/review, which holds it until we approve it."""
    which = "" if product else ('<label>Which wig is it? <span class="req">(needed)</span><input name="product" required maxlength="120" autocomplete="off" '
                                'placeholder="For example: Sky by Ellen Wille"></label>')
    hidden = f'<input type="hidden" name="product" value="{esc(product)}">' if product else ""
    radios = "".join(f'<input type="radio" id="rf-{handle}-{i}" name="rating" value="{i}" required><label for="rf-{handle}-{i}" title="{i} out of 5">★<span class="sr">{i} out of 5</span></label>' for i in range(5, 0, -1))
    return f"""<form class="review-form" data-review-form novalidate>
  <input type="hidden" name="handle" value="{esc(handle)}">{hidden}
  {which}
  <fieldset class="star-pick"><legend>Your rating <span class="req">(needed)</span></legend><div class="star-row">{radios}</div></fieldset>
  <label>Your review <span class="req">(needed)</span><textarea name="text" rows="6" required minlength="30" maxlength="3000" placeholder="How does it fit and feel? Does it look like the photos? Anything you wish you had known?"></textarea></label>
  <label>First name <span class="req">(needed)</span><input name="name" required maxlength="40" autocomplete="given-name"></label>
  <label>Town or county <span class="opt">(if you like)</span><input name="place" maxlength="60" autocomplete="address-level2"></label>
  <label>Colour you bought <span class="opt">(if you like)</span><input name="colour" maxlength="60" autocomplete="off"></label>
  <label>How long have you worn it?<select name="worn"><option value="">Choose one</option><option>Less than a month</option><option>1 to 3 months</option><option>3 to 6 months</option><option>6 to 12 months</option><option>More than a year</option></select></label>
  <label>Email <span class="opt">(if you like. Never shown. Only so we can ask you a question)</span><input type="email" name="email" maxlength="120" autocomplete="email"></label>
  <label class="hp" aria-hidden="true">Leave this empty<input name="website" tabindex="-1" autocomplete="off"></label>
  <label class="tick"><input type="checkbox" name="own" required> This is my own experience of this wig, and nobody paid me or gave me anything to write it.</label>
  <label class="tick"><input type="checkbox" name="consent" required> I'm happy for my first name, town and review to be shown on this site.</label>
  <button class="button" type="submit">Send my review</button>
  <p class="small">We read every review before it appears, and we publish critical ones too. <a href="/pages/reviews-policy">How reviews work here</a>.</p>
  <p class="review-msg" role="status" aria-live="polite"></p>
</form>"""


REVIEW_SCRIPT = """<script>
document.querySelectorAll('[data-review-form]').forEach(function (f) {
  f.addEventListener('submit', function (e) {
    e.preventDefault();
    var msg = f.querySelector('.review-msg');
    if (!f.checkValidity()) { f.reportValidity(); msg.textContent = 'Please fill in the parts marked as needed, and tick both boxes.'; return; }
    var d = {}; new FormData(f).forEach(function (v, k) { d[k] = v; });
    var b = f.querySelector('button'); b.disabled = true; msg.textContent = 'Sending...';
    fetch('/api/review', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) })
      .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function () { f.innerHTML = '<p class="notice">Thank you. We have your review. We read each one before it appears, usually within a week.</p>'; })
      .catch(function () { b.disabled = false; msg.innerHTML = 'Sorry, that did not send. You can email your review to <a href="mailto:hello@ottolinewigs.co.uk">hello@ottolinewigs.co.uk</a> instead.'; });
  });
});
</script>"""


def reviews_block(g):
    """Reader reviews for a wig profile: the average, each review, and the form to add one."""
    product = g.get("product")
    if not product:
        return ""
    name = f'{product["name"]} by {product["brand"]}'
    items = sorted(REVIEWS.get(g["handle"], []), key=lambda r: str(r.get("date", "")), reverse=True)
    if items:
        avg = sum(r["rating"] for r in items) / len(items)
        bars = "".join(f'<li><span>{i} star</span><span class="bar"><span style="width:{100 * sum(1 for r in items if r["rating"] == i) // len(items)}%"></span></span>'
                       f'<span>{sum(1 for r in items if r["rating"] == i)}</span></li>' for i in range(5, 0, -1))
        summary = (f'<div class="review-summary"><p class="review-avg">{stars(avg)} <strong>{avg:.1f}</strong> out of 5</p>'
                   f'<p class="small">From {len(items)} reader review{"s" if len(items) != 1 else ""}, checked by us before publishing.</p><ul class="review-bars">{bars}</ul></div>')
        def one(r):
            bits = [esc(r["name"])] + [esc(r[k]) for k in ("place",) if r.get(k)]
            extra = " &middot; ".join(esc(x) for x in ([f'Colour: {r["colour"]}'] if r.get("colour") else []) + ([f'Worn for: {r["worn"].lower()}'] if r.get("worn") else []))
            return (f'<li class="review">{stars(r["rating"])}<p class="review-text">{esc(r["text"])}</p>'
                    f'<p class="small">{", ".join(bits)} &middot; {esc(nice_date(r.get("date", "")))}{" &middot; " + extra if extra else ""}</p></li>')
        listing = summary + f'<ul class="review-list">{"".join(one(r) for r in items)}</ul>'
    else:
        listing = '<p>No reader reviews yet. If you wear this wig, you could be the first.</p>'
    return (f'<section class="reviews" id="reader-reviews"><h2>Reader reviews</h2>{listing}'
            f'<details class="review-add"{"" if items else " open"}><summary>Write a review of the {esc(product["name"])}</summary>{review_form(g["handle"], name)}</details>{REVIEW_SCRIPT}</section>')


def review_prompt(g):
    """On buying and brand guides, invite readers who wear one of the wigs to review it."""
    if g["category"] not in ("buying-guides", "brands") or not any(p["handle"] == "review-your-wig" for p in PAGES):
        return ""
    return ('<aside class="buy-next review-ask"><p class="buy-next-label">Do you wear one of these?</p>'
            '<p><a href="/pages/review-your-wig">Tell other women what it\'s really like</a></p>'
            '<p class="small">It takes about three minutes. We publish critical reviews as readily as kind ones.</p></aside>')

def product_schema(g):
    """Star ratings for search engines, only when we hold real reader reviews for this wig."""
    product, items = g.get("product"), REVIEWS.get(g["handle"], [])
    if not product or not items:
        return ""
    data = {"@context": "https://schema.org", "@type": "Product", "name": f'{product["name"]} by {product["brand"]}',
            "brand": {"@type": "Brand", "name": product["brand"]}, "description": g["description"],
            "aggregateRating": {"@type": "AggregateRating", "ratingValue": round(sum(r["rating"] for r in items) / len(items), 1), "reviewCount": len(items)},
            "review": [{"@type": "Review", "author": {"@type": "Person", "name": r["name"]}, "datePublished": str(r.get("date", "")),
                        "reviewRating": {"@type": "Rating", "ratingValue": r["rating"]}, "reviewBody": r["text"]} for r in items]}
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def guide_main(g):
    minutes = max(1, round(g["words"] / 220))
    updated = g["updated"].strftime("%-d %B %Y")
    note = DISCLAIMERS.get(g.get("disclaimer", ""), "")
    note_html = f'<p class="notice">{esc(note)}</p>' if note else ""
    if g.get("has_aff"):
        note_html += f'<p class="notice aff-notice">{esc(AFF_NOTICE)} <a href="/pages/affiliate-disclosure">How this works</a>.</p>'
    related = [x for x in GUIDES if x["category"] == g["category"] and x is not g][:3]
    related_html = ""
    if related:
        related_html = f'<section class="related"><h2>Related guides</h2><div class="cards">{"".join(card(x) for x in related)}</div></section>'
    buy_html = ""
    pick = next((x for x in GUIDES if x["handle"] == g.get("buy")), None)  # only shown once that buying guide is live
    if pick:
        buy_html = (f'<aside class="buy-next"><p class="buy-next-label">Ready to choose?</p>'
                    f'<p><a href="{guide_url(pick)}">{esc(pick["title"])}</a></p><p class="small">{esc(pick["description"])}</p></aside>')
    return f"""<article class="guide">
  <p class="crumbs"><a href="/">Home</a> / <a href="/blogs/{BLOG}">Guides</a> / {esc(CAT_TITLE[g['category']])}</p>
  <h1>{esc(g['title'])}</h1>
  <p class="meta">Last reviewed {updated} &middot; {minutes} min read &middot; {esc(SITE['author'])}</p>
  <p class="lede">{esc(g['description'])}</p>
  {note_html}
  <div class="prose">{g['html']}</div>
  {reviews_block(g)}
  {review_prompt(g)}
  {buy_html}
  {sources_block(g)}
  {related_html}
</article>"""


def hub_main():
    out = ['<section class="hub"><h1>Guides</h1><p class="lede">Everything we have written, grouped by where you are on the way to a wig you like wearing.</p>']
    for cat in SITE["categories"]:
        items = [g for g in GUIDES if g["category"] == cat["id"]]
        if not items:
            continue
        out.append(f'<h2 id="{cat["id"]}">{esc(cat["title"])}</h2><p class="cat-intro">{esc(cat["intro"])}</p><div class="cards">{"".join(card(g) for g in items)}</div>')
    out.append("</section>")
    return "".join(out)


def home_main():
    live = {g["handle"]: g for g in GUIDES}
    pages = {p["handle"]: p for p in PAGES}

    def G(handle, text):  # link to a guide only if it is live yet
        return f'<a href="{guide_url(live[handle])}">{text}</a>' if handle in live else text

    def Pg(handle, text):
        return f'<a href="{page_url(pages[handle])}">{text}</a>' if handle in pages else text

    starts = [
        ("chemo", "I'm about to have chemotherapy", "When to choose a wig, what to look for and the help you can get."),
        ("alopecia", "I have alopecia or long-term hair loss", "Soft caps, staying secure and wearing a wig every day."),
        ("thinning", "My hair is thinning", "Whether you need a wig or a topper, and which caps look most natural."),
        ("relative", "I'm buying for a relative", "How to measure, match the colour and choose for someone else."),
    ]
    start_cards = "".join(f'<a class="card start" href="#{i}"><span class="card-title">{esc(t)}</span><span class="card-desc">{esc(d)}</span></a>' for i, t, d in starts)
    if "wig-finder-quiz" in pages:
        start_cards += (f'<a class="card start" href="{page_url(pages["wig-finder-quiz"])}"><span class="card-title">I\'m not sure yet</span>'
                        '<span class="card-desc">Answer six questions and we\'ll point you to the right guides.</span></a>')
    steps = {
        "chemo": ("If you're about to have chemotherapy", [
            G("wigs-during-chemotherapy", "Read when to choose your wig") + ". If you can, it helps to do it before your hair goes.",
            G("nhs-wigs-who-qualifies-and-how-to-get-one", "Ask your hospital team about an NHS wig") + ". It may be free.",
            G("best-wigs-for-chemotherapy-hair-loss", "See six soft, light wigs") + " if you're buying your own."]),
        "alopecia": ("If you have alopecia or long-term hair loss", [
            G("wigs-for-alopecia", "Read our guide to wigs for alopecia") + ", including how to ask the NHS.",
            G("vat-relief-on-wigs", "Check whether you can buy without VAT") + ". You have to claim when you buy.",
            G("best-wigs-for-alopecia", "See six wigs chosen for comfort and all-day wear") + "."]),
        "thinning": ("If your hair is thinning", [
            G("thinning-hair-wig-or-topper", "Work out whether you need a wig or a topper") + ". It depends on where the thinning is.",
            G("best-hair-toppers-for-thinning-on-top", "See our topper picks") + ", if your hair is still strong at the sides and back.",
            G("best-wigs-for-older-women", "See our picks for a first full wig") + ", if it's thin all over."]),
        "relative": ("If you're buying for a relative", [
            G("buying-a-wig-for-an-elderly-parent-or-relative", "Read our guide to buying for someone else") + ".",
            G("how-to-measure-your-head-for-a-wig", "Measure her head") + ". It takes two minutes and avoids most returns.",
            Pg("first-wig-checklist", "Print the first wig checklist") + " and tick it off together."]),
    }
    steps_html = "".join(f'<div class="steps" id="{i}"><h3>{esc(t)}</h3><ol>{"".join(f"<li>{x}</li>" for x in items)}</ol></div>' for i, (t, items) in steps.items())
    cost = [live[h] for h in ("nhs-wigs-who-qualifies-and-how-to-get-one", "vat-relief-on-wigs", "how-much-do-wigs-cost-in-the-uk") if h in live]
    cost_cards = "".join(card(g) for g in cost) + (tool_card(pages["vat-relief-calculator"]) if "vat-relief-calculator" in pages else "")
    buying = [g for g in GUIDES if g["category"] == "buying-guides"]
    brands = [g for g in GUIDES if g["category"] == "brands"]
    profiles = [g for g in GUIDES if g["category"] == "wig-profiles"]
    profiles_html = f'<section><h2>Wig profiles</h2><p class="small">One wig at a time, with what buyers say.</p><div class="cards">{"".join(card(g) for g in profiles[:6])}</div></section>' if profiles else ""
    brands_html = f'<section><h2>Brand guides</h2><div class="cards">{"".join(card(g) for g in brands)}</div></section>' if brands else ""
    return f"""<section class="hero">
  <h1>{esc(SITE['tagline'])}</h1>
  <p class="lede">Buying a wig is confusing, whether it's your first or your fifteenth. We explain the choices in plain English, tell you what things cost in the UK, and show you where help with the cost is available.</p>
</section>
<section><h2>What brings you here?</h2><div class="cards starts">{start_cards}</div></section>
<ul class="trust">
  <li>Written by Jon, who spent years buying wigs for his grandma. {Pg("about", "Our story")}.</li>
  <li>Facts checked against the NHS, HMRC and the cancer and alopecia charities. Sources are listed on every guide.</li>
  <li>Our picks aren't paid for. {Pg("affiliate-disclosure", "How the site earns money")}.</li>
  <li>{len(GUIDES)} guides, written for the UK.</li>
</ul>
<section><h2>Your first three steps</h2>{steps_html}</section>
<section><h2>Help with the cost</h2><div class="cards">{cost_cards}</div></section>
<section><h2>Buying guides</h2><p class="small">Our picks, with UK prices and who each wig won't suit.</p><div class="cards">{"".join(card(g) for g in buying[:6])}</div>
<p class="more"><a href="/blogs/{BLOG}">See all {len(buying)} buying guides</a></p></section>
{brands_html}
{profiles_html}
<section><h2>Tools</h2><div class="cards">{"".join(tool_card(p) for p in PAGES if p.get("group") == "tools")}</div></section>
<p class="more"><a href="/blogs/{BLOG}">See all {len(GUIDES)} guides</a></p>"""


def page_main(p):
    live_handles = {g["handle"] for g in GUIDES}
    body = unlink_unpublished(p["html"], live_handles)
    tool = p.get("tool_html", "").replace("/*LIVE_HANDLES*/[]", json.dumps(sorted(live_handles)))
    aff = f'<p class="notice aff-notice">{esc(AFF_NOTICE)}</p>' if p.get("has_aff") else ""
    return f'<article class="guide"><h1>{esc(p["title"])}</h1>{aff}<div class="prose">{body}</div>{tool}{(review_form("general", "") + REVIEW_SCRIPT) if p.get("review_form") else ""}{sources_block(p) if p.get("sources") else ""}</article>'


def strip_tags(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


def extra_schema(g):
    """Breadcrumbs for every guide, plus FAQ markup where the guide has a 'Questions people ask' section."""
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE["domain"] + "/"},
        {"@type": "ListItem", "position": 2, "name": "Guides", "item": SITE["domain"] + f"/blogs/{BLOG}"},
        {"@type": "ListItem", "position": 3, "name": g["title"], "item": SITE["domain"] + guide_url(g)}]}
    out = f'<script type="application/ld+json">{json.dumps(crumbs)}</script>'
    m = re.search(r"<h2[^>]*>Questions people ask</h2>(.*?)(?=<h2|$)", g["html"], re.S)
    if m:
        pairs = re.findall(r"<p><strong>(.*?)</strong></p>\s*<p>(.*?)</p>", m.group(1), re.S)
        if pairs:
            faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": strip_tags(q), "acceptedAnswer": {"@type": "Answer", "text": strip_tags(a)}} for q, a in pairs]}
            out += f'<script type="application/ld+json">{json.dumps(faq)}</script>'
    return out


def home_schema():
    data = [{"@context": "https://schema.org", "@type": "Organization", "name": SITE["name"], "url": SITE["domain"] + "/",
             "logo": SITE["domain"] + "/assets/apple-touch-icon.png", "email": SITE.get("contact_email", "")},
            {"@context": "https://schema.org", "@type": "WebSite", "name": SITE["name"], "url": SITE["domain"] + "/"}]
    return "".join(f'<script type="application/ld+json">{json.dumps(d)}</script>' for d in data)


def article_schema(g):
    data = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": g["title"],
        "description": g["description"],
        "dateModified": g["updated"].isoformat(),
        "author": {"@type": "Organization", "name": SITE["name"]},
        "mainEntityOfPage": SITE["domain"] + guide_url(g),
    }
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def write(rel, text):
    path = DIST / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def build_site():
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(ROOT / "assets", DIST / "assets")
    write("index.html", layout(f"{SITE['name']}: {SITE['tagline']}", SITE["description"], "/", home_main(), home_schema()))
    write(f"blogs/{BLOG}.html", layout(f"Guides | {SITE['name']}", "All of our wig guides in one place.", f"/blogs/{BLOG}", hub_main()))
    for g in GUIDES:
        write(f"blogs/{BLOG}/{g['handle']}.html",
              layout(f"{g['title']} | {SITE['name']}", g["description"], guide_url(g), guide_main(g), article_schema(g) + extra_schema(g) + product_schema(g)))
    for p in PAGES:
        write(f"pages/{p['handle']}.html", layout(f"{p['title']} | {SITE['name']}", p.get("description", p["title"]), page_url(p), page_main(p)))
    lastmod = {guide_url(g): f"<lastmod>{g['updated'].isoformat()}</lastmod>" for g in GUIDES}
    urls = ["/", f"/blogs/{BLOG}"] + [guide_url(g) for g in GUIDES] + [page_url(p) for p in PAGES]
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"  <url><loc>{SITE['domain']}{u}</loc>{lastmod.get(u, '')}</url>\n" for u in urls) + "</urlset>\n")
    if SITE.get("noindex"):
        # Soft launch: the site works for anyone with the address, but search engines are asked to stay out.
        write("robots.txt", "User-agent: *\nDisallow: /\n")
    else:
        bots = ["Googlebot", "Bingbot", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "PerplexityBot", "Google-Extended", "Applebot-Extended", "CCBot"]
        named = "".join(f"User-agent: {b}\nAllow: /\n\n" for b in bots)  # search engines and AI assistants, welcomed by name
        write("robots.txt", f"User-agent: *\nAllow: /\nDisallow: /cdn-cgi/\n\n{named}Sitemap: {SITE['domain']}/sitemap.xml\n")
    if SITE.get("indexnow_key"):  # lets Bing and other IndexNow engines confirm we own the site
        write(f"{SITE['indexnow_key']}.txt", SITE["indexnow_key"])
    shutil.copy(ROOT / "assets" / "favicon.ico", DIST / "favicon.ico")  # browsers look for this at the top level
    # A plain-text map of the site for AI assistants (the llms.txt convention).
    by_cat = "".join(f"\n## {c['title']}\n\n" + "".join(f"- [{g['title']}]({SITE['domain']}{guide_url(g)}): {g['description']}\n" for g in GUIDES if g["category"] == c["id"])
                     for c in SITE["categories"] if any(g["category"] == c["id"] for g in GUIDES))
    tools = "".join(f"- [{p['title']}]({SITE['domain']}{page_url(p)}): {p.get('description', '')}\n" for p in PAGES)
    write("llms.txt", f"# {SITE['name']}\n\n> Independent UK guides to choosing, buying and wearing a wig, written for women aged 60 and over and the people who help them. "
          f"Covers NHS wigs, VAT relief, cap types, sizing, colour and care, with buying guides that give UK prices.\n{by_cat}\n## Pages and tools\n\n{tools}")
    not_found = ('<article class="guide"><h1>Page not found</h1><p class="lede">Sorry, there is nothing at this address.</p>'
                 f'<p><a class="button" href="/blogs/{BLOG}">See all guides</a></p><p><a href="/">Back to the home page</a></p></article>')
    write("404.html", layout(f"Page not found | {SITE['name']}", "Page not found.", "/404", not_found))


def build_preview():
    """One self-contained file: every page is a section, shown by its #name."""
    def localise(fragment):
        fragment = re.sub(rf'href="/blogs/{BLOG}/([a-z0-9-]+)"', r'href="#\1"', fragment)
        fragment = re.sub(rf'href="/blogs/{BLOG}(#[a-z0-9-]+)?"', 'href="#guides"', fragment)
        fragment = re.sub(r'href="/pages/([a-z0-9-]+)"', r'href="#page-\1"', fragment)
        fragment = fragment.replace('href="/"', 'href="#home"')
        fragment = fragment.replace('var GUIDE_BASE = "/blogs/%s/";' % BLOG, 'var GUIDE_BASE = "#";')
        return fragment

    views = [("home", home_main()), ("guides", hub_main())]
    views += [(g["handle"], guide_main(g)) for g in GUIDES]
    views += [("page-" + p["handle"], page_main(p)) for p in PAGES]
    sections = "".join(f'<section class="view" data-view="{name}" hidden>{localise(body)}</section>' for name, body in views)
    css = (ROOT / "assets" / "style.css").read_text()
    script = """
function show(){var n=location.hash.slice(1)||'home',found=false;
document.querySelectorAll('.view').forEach(function(v){var on=v.dataset.view===n;v.hidden=!on;if(on)found=true;});
if(!found){document.querySelector('[data-view=home]').hidden=false;}
window.scrollTo(0,0);}
window.addEventListener('hashchange',show);show();
"""
    page = f"""<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(SITE['name'])} site preview</title>
<style>{css}
.preview-bar{{background:#2b2320;color:#faf6f1;font-size:.8rem;padding:.4rem 1rem;text-align:center}}</style></head>
<body><div class="preview-bar">Preview of all {len(GUIDES)} guides, including those not yet released. Not the live site.</div>
{localise(header())}<main>{sections}</main>{localise(footer())}
<script>{script}</script></body></html>"""
    (ROOT / "preview.html").write_text(page)


def build_shopify_export():
    out = ROOT / "shopify-export"
    out.mkdir(exist_ok=True)
    articles = []
    for g in GUIDES:
        body = g["html"] + sources_block(g)
        articles.append({
            "blog_handle": BLOG, "handle": g["handle"], "title": g["title"], "author": SITE["author"],
            "body_html": body, "summary_html": g["description"], "tags": CAT_TITLE[g["category"]],
            "seo_title": g["title"], "seo_description": g["description"],
            "published_at": (g.get("publish") or g["updated"]).isoformat(),
        })
    all_handles = json.dumps(sorted(g["handle"] for g in ALL_GUIDES))
    pages = [{"handle": p["handle"], "title": p["title"],
              "body_html": p["html"] + p.get("tool_html", "").replace("/*LIVE_HANDLES*/[]", all_handles)} for p in PAGES]
    (out / "articles.json").write_text(json.dumps(articles, indent=2))
    (out / "pages.json").write_text(json.dumps(pages, indent=2))
    with open(out / "articles.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(articles[0].keys()))
        w.writeheader()
        w.writerows(articles)


def build_todo():
    lines = ["# Notes for the site owner", "", "Generated by build.py from the OWNER comments inside each content file.", ""]
    for item in GUIDES + PAGES:
        if item["notes"]:
            lines.append(f"## {item['title']}  ({item['file']})")
            lines += [f"- {n}" for n in item["notes"]]
            lines.append("")
    (ROOT / "TODO.md").write_text("\n".join(lines))


def unlink_unpublished(fragment, live_handles):
    """On the live site, turn links to guides that are not out yet into plain text."""
    def swap(m):
        return m.group(0) if m.group(1) in live_handles else m.group(2)
    return re.sub(rf'<a href="/blogs/{BLOG}/([a-z0-9-]+)">(.*?)</a>', swap, fragment, flags=re.S)


ALL_GUIDES = sorted(load("guides"), key=lambda g: g["order"])
PAGES = load("pages")
CAT_TITLE = {c["id"]: c["title"] for c in SITE["categories"]}
GUIDES = ALL_GUIDES

if __name__ == "__main__":
    # A guide with a `publish:` date in its header stays off the live site until that day.
    # Run with --all to put everything live at once, or --date YYYY-MM-DD to build as of a day.
    today = date.today()
    if "--date" in sys.argv:
        today = date.fromisoformat(sys.argv[sys.argv.index("--date") + 1])
    everything = "--all" in sys.argv
    live = [g for g in ALL_GUIDES if everything or not g.get("publish") or g["publish"] <= today]
    waiting = [g for g in ALL_GUIDES if g not in live]

    # The live site: published guides only, with links to unpublished guides removed.
    live_handles = {g["handle"] for g in live}
    originals = {g["handle"]: g["html"] for g in ALL_GUIDES}
    for g in live:
        g["html"] = unlink_unpublished(g["html"], live_handles)
    GUIDES = live
    build_site()
    for g in ALL_GUIDES:
        g["html"] = originals[g["handle"]]

    # The preview, the Shopify export and the to-do list cover every guide.
    GUIDES = ALL_GUIDES
    build_preview()
    build_shopify_export()
    build_todo()

    print(f"Live site: {len(live)} guides and {len(PAGES)} pages in dist/ (as of {today})")
    for g in sorted(waiting, key=lambda g: g["publish"]):
        print(f"  waiting until {g['publish']}: {g['title']}")
    print(f"Preview and Shopify export: all {len(ALL_GUIDES)} guides")
    used = sorted({k for i in ALL_GUIDES + PAGES for k in i.get("aff_keys", [])})
    empty = [k for k in used if not (AFFILIATES.get(k) or {}).get("url")]
    print(f"Affiliate links: {len(used) - len(empty)} active, {len(empty)} waiting for a URL in affiliates.json" + (f" ({', '.join(empty)})" if empty else ""))
    print(f"Owner notes: {sum(len(i['notes']) for i in ALL_GUIDES + PAGES)} (see TODO.md)")
