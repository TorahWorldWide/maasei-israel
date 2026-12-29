#!/usr/bin/env python3
"""Download image candidates with free licences for the new Maasei Israel pages.

Version 3 (27.12.2026): several pages at the same time, several picture sources side by side.
Runs on a computer where Wikimedia is reachable (the cloud can't reach it).
Standard library only. Python 3.8+. It only reads the sites below, writes under image-candidates/,
and commits and pushes that folder to one branch.

Work list: WEEKEND-BATCH-NN-READY.txt at the repository root + company-scripts/weekend/batch-NN.json.
Results:   image-candidates/weekend-2026-12-25/batch-NN/<slug>/ (previews + candidates.json),
           SUMMARY.md and, when the batch is finished, DONE.txt.

Why it is faster than version 2:
  * 10 pages are open at once, so a page that waits for one site doesn't hold up the others.
  * Wikipedia articles, Wikidata and Commons categories are asked about 50 pages in one request.
  * The Commons search, which is often too busy, is asked only for words that no article or
    category answered, and a busy answer pauses the search alone.
  * After a "slow down" answer the pace recovers step by step.
How it stays polite: every site has one lane with its own pace and its own limit of open requests
(Wikimedia: 1 for the API, 1 for the search, 2 for pictures). 429, 503 and Retry-After are obeyed in
full for the whole lane. Nothing is spread over other addresses. The User-Agent says what this is.

Usage:
  python company-scripts/image_candidates.py            # every ready batch, then push
  python company-scripts/image_candidates.py --no-push  # don't commit or push
  python company-scripts/image_candidates.py --only SLUG [SLUG ...]
"""

import argparse
import datetime
import email.utils
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WK = os.path.join(ROOT, "image-candidates", "weekend-2026-12-25")
BATCH_DIR = os.path.join(ROOT, "company-scripts", "weekend")
BRANCH = "image-candidates-weekend-2026-12-25"

UA = "MaaseiIsraelImageCandidates/3.0 (research script; python-urllib)"
COMMONS = "https://commons.wikimedia.org/w/api.php"
WIKIDATA = "https://www.wikidata.org/w/api.php"
WIKI = "https://%s.wikipedia.org/w/api.php"

PAGES_AT_ONCE = 10
MAX_COMMONS = 32        # Commons candidates kept per page
MAX_OTHER = 12          # candidates from all the other sources together, per page
THUMB_WIDTH = 330       # a standard Wikimedia preview width
MIN_SIDE = 300          # skip pictures smaller than this on the long side
SEARCH_LIMIT = 15       # results per Commons search
SEARCH_PATIENCE = 300   # seconds a page waits for the busy Commons search before going on without it
PUSH_EVERY = 10         # pages between uploads
LANGS = ["he", "de", "fr", "ru", "es", "it", "pl", "nl", "hu"]

SKIP_WORDS = re.compile(
    r"(flag[ _]of|coat[ _]of[ _]arms|logo|icon|symbol|wiki|commons-|"
    r"edit-clear|question[ _]book|ambox|padlock|portal|stub|signature|"
    r"locator|location[ _]map|blank[ _]map|disambig|nuvola|crystal[ _]clear|"
    r"emblem|seal[ _]of|red[ _]pencil|folder|increase2|decrease|steady)", re.I)
SKIP_CATS = re.compile(r"(signature|audio|video|logo|coats? of arms|maps? of|categor|books? by|texts?\b)", re.I)
SKIP_MIME = {"image/svg+xml", "application/pdf", "image/vnd.djvu", "video/webm",
             "video/ogg", "audio/ogg", "application/ogg", "image/x-xcf", "audio/wav", "audio/mpeg"}
OK_LIC = re.compile(r"(public domain|^pd\b|pd-|cc0|cc[- ]by(?![- ]?n[cd])|attribution|copyrighted free use|"
                    r"no (known )?(copyright )?restrictions)", re.I)
BAD_LIC = re.compile(r"(\bnc\b|non-?commercial|\bnd\b|no ?deriv|fair use|non-free)", re.I)

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

print_lock = threading.Lock()
fail_lock = threading.Lock()
failures = []   # (slug, what, reason)
sleep = time.sleep


def log(msg):
    with print_lock:
        print(msg, flush=True)


def failed(slug, what, reason):
    with fail_lock:
        failures.append((slug, what, str(reason)[:200]))


class SourceOff(RuntimeError):
    """This site asked us to stop for now, or keeps refusing. It is left alone for the rest of the run."""


class Busy(RuntimeError):
    """The site is busy; the lane is already waiting."""


class Lane:
    """One site: how many requests may be open, and the pause between two starts."""

    def __init__(self, name, at_once, pause, slowest, patience=900):
        self.name, self.sem = name, threading.BoundedSemaphore(at_once)
        self.pause = self.fastest = pause
        self.slowest, self.patience = slowest, patience
        self.next_start, self.lock = 0.0, threading.Lock()
        self.off, self.bad, self.streak = "", 0, 0
        self.stats = {"requests": 0, "slow_down": 0, "waited": 0.0, "errors": 0}

    def turn(self):
        while True:
            with self.lock:
                if self.off:
                    raise SourceOff(self.off)
                now = time.time()
                wait = self.next_start - now
                if wait <= 0:
                    self.next_start = now + self.pause
                    self.stats["requests"] += 1
                    return
            sleep(min(wait, 5))

    def good(self):
        with self.lock:
            self.bad = 0
            self.pause = max(self.fastest, self.pause * 0.95)

    def slow_down(self, seconds):
        """429, 503 or 'busy': the whole lane waits, then goes on at a slower pace."""
        with self.lock:
            self.stats["slow_down"] += 1
            self.stats["waited"] += seconds
            self.pause = min(self.slowest, max(self.pause * 1.5, self.fastest))
            self.next_start = max(self.next_start, time.time() + seconds)
            if seconds > self.patience:
                self.off = "asked us to wait %d seconds" % seconds

    def busy(self):
        with self.lock:
            self.streak += 1
            n = self.streak
        self.slow_down(min(10 * 2 ** (n - 1), 90))

    def answered(self):
        with self.lock:
            self.streak = 0

    def error(self, reason, limit):
        with self.lock:
            self.stats["errors"] += 1
            self.bad += 1
            if limit and self.bad >= limit:
                self.off = "refused %d times in a row: %s" % (self.bad, reason)


def new_lanes():
    forever = 10 ** 9
    return {
        "wm": Lane("Wikimedia API", 1, 0.25, 5.0, forever),
        "wmsearch": Lane("Commons search", 1, 2.0, 10.0, forever),
        "wmfiles": Lane("Wikimedia pictures", 2, 0.6, 8.0, forever),
        "openverse": Lane("Openverse", 1, 4.0, 20.0),
        "loc": Lane("Library of Congress", 1, 4.0, 30.0),
        "met": Lane("The Met", 1, 0.5, 10.0),
        "artic": Lane("Art Institute of Chicago", 1, 1.5, 15.0),
        "cleveland": Lane("Cleveland Museum of Art", 1, 1.0, 15.0),
        "nasa": Lane("NASA", 1, 1.5, 15.0),
        "wellcome": Lane("Wellcome Collection", 1, 1.0, 15.0),
        # picture servers of the sources above
        "f-openverse": Lane("Openverse pictures", 1, 1.0, 15.0),
        "f-loc": Lane("Library of Congress pictures", 1, 1.0, 15.0),
        "f-met": Lane("The Met pictures", 1, 0.7, 15.0),
        "f-artic": Lane("Art Institute pictures", 1, 1.0, 15.0),
        "f-cleveland": Lane("Cleveland pictures", 1, 1.0, 15.0),
        "f-nasa": Lane("NASA pictures", 1, 1.0, 15.0),
        "f-wellcome": Lane("Wellcome pictures", 1, 1.0, 15.0),
    }


LANES = new_lanes()


def retry_after(headers, default):
    v = (headers.get("Retry-After") or "").strip() if headers else ""
    if not v:
        return default
    try:
        return max(1, int(v))
    except ValueError:
        try:
            return max(1, email.utils.parsedate_to_datetime(v).timestamp() - time.time())
        except Exception:  # noqa: BLE001
            return default


def raw_open(url, data, timeout):
    """The only place that touches the network (tests replace it)."""
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers


def fetch(lane_key, url, data=None, tries=4, timeout=60):
    lane = LANES[lane_key]
    main_source = lane_key.startswith("wm")
    limit = 0 if main_source else 4
    last, i = "unknown error", 0
    while i < tries:
        with lane.sem:
            lane.turn()
            try:
                body, headers = raw_open(url, data, timeout)
                lane.good()
                return body, headers
            except urllib.error.HTTPError as e:
                last = "HTTP %d" % e.code
                if e.code in (429, 503):
                    lane.slow_down(retry_after(e.headers, 20 * (i + 1)))
                    if main_source:
                        tries = 8       # the main source: wait as told, don't drop the file at once
                elif e.code == 404:
                    raise RuntimeError(last)
                else:
                    lane.error(last, limit)
                    if e.code in (400, 401, 403, 410, 414):
                        raise RuntimeError(last)
            except Exception as e:  # noqa: BLE001 - network trouble: try again
                last = str(e) or type(e).__name__
                lane.error(last, limit)
        i += 1
        if i < tries:
            sleep(2 * i)
    raise RuntimeError(last)


def get_json(lane_key, url, params=None):
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    return json.loads(fetch(lane_key, full)[0].decode("utf-8"))


def wm(url, params, lane_key="wm"):
    """One Wikimedia API request. 'Busy' answers pause the lane."""
    q = urllib.parse.urlencode(dict(params, format="json", formatversion="2", maxlag="5"))
    code = ""
    for _ in range(8):
        if len(q) > 5000:
            body, headers = fetch(lane_key, url, q.encode("ascii"))
        else:
            body, headers = fetch(lane_key, url + "?" + q)
        data = json.loads(body.decode("utf-8"))
        code = (data.get("error") or {}).get("code", "")
        if not code:
            LANES[lane_key].answered()
            return data
        if code == "cirrussearch-too-busy-error":
            LANES[lane_key].busy()
            raise Busy(code)
        if code in ("maxlag", "ratelimited"):
            LANES[lane_key].slow_down(retry_after(headers, 10))
            continue
        raise RuntimeError("API error: " + code)
    raise RuntimeError("API kept answering: " + code)


def strip_html(s):
    if not s:
        return ""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s)))).strip()


def lic_ok(s):
    return bool(s) and bool(OK_LIC.search(s)) and not BAD_LIC.search(s)


def chunks(seq, n):
    seq = list(seq)
    return [seq[i:i + n] for i in range(0, len(seq), n)]


# ---------------------------------------------------------------- Wikimedia

INFO = {"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": str(THUMB_WIDTH),
        "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|Credit|ImageDescription|"
                               "DateTimeOriginal|AttributionRequired|UsageTerms|Restrictions"}


def follower(data):
    """Maps the title we asked for to the title that was answered (spelling, redirects)."""
    q, step = data.get("query") or {}, {}
    for key in ("normalized", "converted", "redirects"):
        for n in q.get(key) or []:
            step[n["from"]] = n["to"]

    def follow(t):
        for _ in range(5):
            if step.get(t, t) == t:
                break
            t = step[t]
        return t
    return follow


def articles(lang, titles, with_images=True):
    """{asked title: {"title", "qid", "images"}} for the articles that exist, 50 to a request."""
    out = {}
    for part in chunks(dict.fromkeys(titles), 50):
        base = {"action": "query", "titles": "|".join(part), "redirects": "1",
                "prop": "pageprops|images" if with_images else "pageprops",
                "ppprop": "wikibase_item|disambiguation"}
        if with_images:
            base["imlimit"] = "max"
        cont, pages, follow = {}, {}, None
        for _ in range(15):
            data = wm(WIKI % lang, dict(base, **cont))
            follow = follow or follower(data)
            for p in (data.get("query") or {}).get("pages") or []:
                if p.get("missing") or p.get("invalid"):
                    continue
                rec = pages.setdefault(p["title"], {"title": p["title"], "qid": "", "images": [], "dis": False})
                pp = p.get("pageprops") or {}
                rec["qid"] = pp.get("wikibase_item", rec["qid"])
                rec["dis"] = rec["dis"] or "disambiguation" in pp
                rec["images"] += [im["title"] for im in p.get("images") or []]
            cont = data.get("continue")
            if not cont:
                break
        for t in part:
            rec = pages.get(follow(t)) or pages.get(follow(t[:1].upper() + t[1:]))
            if rec and not rec["dis"]:
                out[t] = rec
    return out


def wikidata(qids):
    """{qid: {"cat": Commons category, "image": file, "links": {lang: title}}}"""
    out = {}
    for part in chunks(dict.fromkeys(q for q in qids if q), 50):
        data = wm(WIKIDATA, {"action": "wbgetentities", "ids": "|".join(part), "props": "claims|sitelinks",
                             "sitefilter": "|".join([la + "wiki" for la in LANGS] + ["commonswiki"])})
        for qid, e in (data.get("entities") or {}).items():
            claims, sites = e.get("claims") or {}, e.get("sitelinks") or {}

            def first(prop, claims=claims):
                for c in claims.get(prop) or []:
                    v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
                    if isinstance(v, str):
                        return v
                return ""
            links = {k[:-4]: v["title"] for k, v in sites.items()} if isinstance(sites, dict) else {}
            common, cat = links.pop("commons", ""), first("P373")
            if not cat and common.startswith("Category:"):
                cat = common[9:]
            out[qid] = {"cat": cat, "image": first("P18"), "links": links}
    return out


def existing_categories(names):
    """{asked name: (real name, files, subcategories)} for Commons categories that hold something."""
    out = {}
    for part in chunks(dict.fromkeys(n for n in names if n and not re.search(r"[#<>\[\]{}|]", n)), 50):
        data = wm(COMMONS, {"action": "query", "titles": "|".join("Category:" + n for n in part),
                            "prop": "categoryinfo"})
        follow = follower(data)
        pages = {p.get("title"): p.get("categoryinfo") or {} for p in (data.get("query") or {}).get("pages") or []}
        for n in part:
            t = follow("Category:" + n)
            ci = pages.get(t)
            if ci and (ci.get("files") or ci.get("subcats")):
                out[n] = (t[9:], ci.get("files") or 0, ci.get("subcats") or 0)
    return out


def infos_of(data):
    """[(title, imageinfo)] of an answer, in the site's own order."""
    pages = [p for p in (data.get("query") or {}).get("pages") or [] if p.get("imageinfo")]
    pages.sort(key=lambda p: p.get("index", 0))
    return [(p["title"], p["imageinfo"][0]) for p in pages]


def category_files(name, limit):
    return infos_of(wm(COMMONS, dict(INFO, action="query", generator="categorymembers",
                                     gcmtitle="Category:" + name, gcmtype="file", gcmlimit=str(limit))))


def subcategories(name):
    data = wm(COMMONS, {"action": "query", "list": "categorymembers", "cmtitle": "Category:" + name,
                        "cmtype": "subcat", "cmlimit": "30"})
    names = [m["title"][9:] for m in (data.get("query") or {}).get("categorymembers") or []]
    return [n for n in names if not SKIP_CATS.search(n)]


def file_details(titles):
    out = {}
    for part in chunks(dict.fromkeys(titles), 50):
        data = wm(COMMONS, dict(INFO, action="query", titles="|".join(part)))
        got, follow = dict(infos_of(data)), follower(data)
        for t in part:
            if got.get(follow(t)):
                out[t] = (follow(t), got[follow(t)])
    return out


def commons_search(words):
    return infos_of(wm(COMMONS, dict(INFO, action="query", generator="search", gsrnamespace="6",
                                     gsrsearch=words + " filetype:bitmap", gsrlimit=str(SEARCH_LIMIT)),
                       "wmsearch"))


def variants(words):
    """'Moses Montefiore portrait' -> itself, then 'Moses Montefiore' (never cut to a single word)."""
    w = words.replace("|", " ").split()
    return [" ".join(w[:n]) for n in range(len(w), max(1, len(w) - 3), -1)] or [" ".join(w)]


def commons_record(title, where, info):
    em = info.get("extmetadata")
    em = em if isinstance(em, dict) else {}
    val = lambda k: strip_html((em.get(k) or {}).get("value", ""))  # noqa: E731
    if SKIP_WORDS.search(title) or info.get("mime") in SKIP_MIME:
        return None
    if max(info.get("width") or 0, info.get("height") or 0) < MIN_SIDE:
        return None
    if not lic_ok(val("LicenseShortName")):
        return None
    return {
        "source": "commons", "commons_title": title, "found_via": where,
        "source_page": info.get("descriptionurl", ""), "original_url": info.get("url", ""),
        "thumb_url": info.get("thumburl") or info.get("url", ""),
        "width": info.get("width"), "height": info.get("height"), "mime": info.get("mime"),
        "licence": val("LicenseShortName"), "licence_url": val("LicenseUrl"),
        "author": val("Artist")[:300], "credit": val("Credit")[:300],
        "attribution_required": val("AttributionRequired"), "restrictions": val("Restrictions"),
        "date": val("DateTimeOriginal")[:60], "description": val("ImageDescription")[:700],
        "lane": "wmfiles", "downloaded": False,
    }


def prepare(specs):
    """Asks Wikipedia, Wikidata and Commons once about all the pages of a batch."""
    facts = {}
    mains = {s: (sp.get("wiki") or [""])[0] for s, sp in specs.items()}
    every = [t for sp in specs.values() for t in sp.get("wiki", []) if t]
    words = {s: [variants(q) for q in sp.get("commons", []) if q.strip()] for s, sp in specs.items()}
    art = articles("en", every)
    art_q = articles("en", [v for vs in words.values() for q in vs for v in q if v not in art], with_images=False)
    art_q.update(art)
    wd = wikidata([a["qid"] for a in art_q.values()])

    lang_titles = {}
    for s, sp in specs.items():
        a = art.get(mains[s])
        links = dict(wd.get(a["qid"], {}).get("links", {})) if a else {}
        for t in sp.get("hewiki", []):
            links.setdefault("he", t)
        for la, t in sp.get("wikis", []):
            links.setdefault(la, t)
        lang_titles[s] = links
    lang_art = {}
    for la in sorted({la for li in lang_titles.values() for la in li}):
        try:
            lang_art[la] = articles(la, [li[la] for li in lang_titles.values() if la in li])
        except Exception as e:  # noqa: BLE001
            failed("(batch)", "articles in " + la, e)

    def cat_of(title):
        a = art_q.get(title)
        return wd.get(a["qid"], {}).get("cat", "") if a else ""

    def image_of(title):
        a = art_q.get(title)
        return wd.get(a["qid"], {}).get("image", "") if a else ""

    own = {s: [c.split(":", 1)[-1] for c in sp.get("categories", [])] + [cat_of(mains[s]), mains[s]]
           for s, sp in specs.items()}
    want = [c for cs in own.values() for c in cs]
    want += [x for vs in words.values() for q in vs for v in q for x in (cat_of(v), v)]
    cats = existing_categories(want)

    for s, sp in specs.items():
        main_cats = {cats[c][0]: cats[c][1] for c in own[s] if c in cats}
        by_words, search = [], []
        for q in words[s]:
            hit = next((cats[x][0] for v in q for x in (cat_of(v), v) if x in cats), "")
            pic = next((image_of(v) for v in q if image_of(v)), "")
            if hit and hit not in main_cats:
                by_words.append((q[0], hit, pic))
            elif hit and sum(main_cats.values()) >= 8:
                continue                # more words about the same subject: its category has plenty
            else:
                search.append(q[0])
                if pic:
                    by_words.append((q[0], "", pic))
        imgs = [("en.wikipedia: " + t, art[t]["images"]) for t in sp.get("wiki", []) if t in art]
        for la, t in lang_titles[s].items():
            a = lang_art.get(la, {}).get(t)
            if a:
                imgs.append(("%s.wikipedia: %s" % (la, t), a["images"]))
        facts[s] = {"images": imgs, "cats": list(main_cats), "by_words": by_words, "search": search,
                    "p18": image_of(mains[s])}
        for t in sp.get("wiki", []):
            if t and t not in art:
                failed(s, "article en:" + t, "article not found")
    return facts


def file_title(t):
    """The local name of the File namespace (Datei:, Fichier: ...) becomes File:."""
    return "File:" + t.split(":", 1)[-1].replace("_", " ")


def from_commons(slug, spec, facts):
    """Commons candidates of one page, best groups first."""
    groups = []     # (cap in the first round, [records])
    seen = set(spec.get("exclude", []))

    def add(cap, where, pairs):
        rows = []
        for title, info in pairs or []:
            if title not in seen:
                seen.add(title)
                r = commons_record(title, where, info)
                if r:
                    rows.append(r)
        groups.append((cap, rows))

    def safely(what, fn, *args):
        try:
            return fn(*args)
        except Exception as e:  # noqa: BLE001
            failed(slug, what, e)
            return None

    order = [("named file", spec.get("files", [])[:30])] if spec.get("files") else []
    order += [("wikidata picture", ["File:" + facts["p18"]])] if facts["p18"] else []
    order += facts["images"]
    order += [("wikidata picture for: " + q, ["File:" + pic]) for q, _, pic in facts["by_words"] if pic]
    order = [(w, [file_title(t) for t in ts if not SKIP_WORDS.search(t)]) for w, ts in order]
    details = safely("file details", file_details, [t for _, ts in order for t in ts][:300]) or {}
    named = [x for x in order if x[0] == "named file"]
    for where, ts in named:
        add(30, where, [details[t] for t in ts if t in details])
    for c in spec.get("top", [])[:10]:      # exact category names, chosen by a reader; a name that doesn't exist gives nothing
        add(6, "commons category: " + c, safely("category " + c, category_files, c, 30))
    for where, ts in order[len(named):]:
        add((4 if spec.get("top") else 14) if where.startswith("en.") else 4, where, [details[t] for t in ts if t in details])
    for c in facts["cats"][:3]:
        add(14, "commons category: " + c, safely("category " + c, category_files, c, 40))
        for sc in (safely("subcategories of " + c, subcategories, c) or [])[:5]:
            add(4, "commons category: " + sc, safely("category " + sc, category_files, sc, 12))
    for q, c, _ in facts["by_words"]:
        if c:
            add(4, "commons category: %s (for: %s)" % (c, q), safely("category " + c, category_files, c, 12))

    # the search, only while the page is short of candidates
    deadline, waiting = time.time() + SEARCH_PATIENCE, list(facts["search"])
    while waiting and sum(min(cap, len(rs)) for cap, rs in groups) < MAX_COMMONS + 6:
        q = waiting[0]
        try:
            add(5, "commons search: " + q, commons_search(q))
            waiting.pop(0)
        except Busy as e:
            if time.time() > deadline:
                for w in waiting:
                    failed(slug, "search '" + w + "'", e)
                break
        except Exception as e:  # noqa: BLE001
            failed(slug, "search '" + q + "'", e)
            waiting.pop(0)

    most = MAX_COMMONS + 13 * bool(spec.get("top"))
    picked = [r for cap, rs in groups for r in rs[:cap]][:most]
    left = [r for cap, rs in groups for r in rs[cap:]]
    return picked + left[:MAX_COMMONS - len(picked)] if len(picked) < MAX_COMMONS else picked


# ---------------------------------------------------------------- the other free sources

def name_of(spec):
    """The words that a result must mention: the subject's name, without the brackets."""
    main = (spec.get("wiki") or [""])[0] or (spec.get("commons") or [""])[0]
    return re.sub(r"\s*\(.*?\)", "", main).strip()


def mentions(name, *texts):
    """True when the text names the subject: the first and the last word of the name."""
    words = [w for w in re.findall(r"\w+", name.lower()) if len(w) > 2]
    have = set(re.findall(r"\w+", " ".join(strip_html(t).lower() for t in texts if t)))
    return bool(words) and words[0] in have and words[-1] in have


def other(source, name, title, page, original, thumb, licence, author="", date="", desc="",
          licence_url="", width=None, height=None, credit=""):
    return {"source": source, "source_name": name, "commons_title": strip_html(title)[:200], "found_via": name,
            "source_page": page, "original_url": original, "thumb_url": thumb, "width": width, "height": height,
            "mime": "image/jpeg", "licence": licence, "licence_url": licence_url, "author": strip_html(author)[:300],
            "credit": strip_html(credit)[:300], "attribution_required": "", "restrictions": "",
            "date": strip_html(date)[:60], "description": strip_html(desc)[:700],
            "lane": "f-" + source, "downloaded": False}


def as_text(v):
    if isinstance(v, (list, tuple)):
        return "; ".join(as_text(x) for x in v)
    if isinstance(v, dict):
        return "; ".join(as_text(x) for x in v.values())
    return "" if v is None else str(v)


CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"


def openverse(name):
    data = get_json("openverse", "https://api.openverse.org/v1/images/", {
        "q": '"%s"' % name, "license": "by,by-sa,cc0,pdm", "excluded_source": "wikimedia", "page_size": "20"})
    out = []
    for r in data.get("results") or []:
        tags = " ".join(t.get("name", "") for t in r.get("tags") or [])
        lic = {"by": "CC BY", "by-sa": "CC BY-SA", "cc0": "CC0", "pdm": "Public domain"}.get(r.get("license"))
        if not lic or not r.get("foreign_landing_url") or not mentions(name, r.get("title"), tags):
            continue
        if lic.startswith("CC BY"):
            lic += " " + (r.get("license_version") or "")
        out.append(other("openverse", "%s (Openverse)" % (r.get("source") or r.get("provider") or ""), r.get("title"),
                         r["foreign_landing_url"], r.get("url"), r.get("thumbnail") or r.get("url"), lic.strip(),
                         r.get("creator"), "", "tags: " + tags, r.get("license_url") or "",
                         r.get("width"), r.get("height")))
    return out[:8]


def loc(name):
    data = get_json("loc", "https://www.loc.gov/photos/", {
        "q": '"%s"' % name, "fo": "json", "c": "15", "at": "results"})
    hits = [r for r in data.get("results") or [] if r.get("image_url") and not r.get("access_restricted")
            and "/item/" in as_text(r.get("id")) and mentions(name, as_text(r.get("title")), as_text(r.get("description")))]
    out = []
    for r in hits[:5]:
        page = as_text(r["id"]).replace("http://", "https://").split("?")[0]
        item = get_json("loc", page, {"fo": "json", "at": "item"})
        item = item.get("item") or item
        rights = strip_html(" ".join(as_text(item.get(k)) for k in ("rights_information", "rights_advisory", "rights")))
        if not re.search(r"no known (copyright )?restrictions|public domain", rights, re.I):
            continue
        urls = r["image_url"] if isinstance(r["image_url"], list) else [r["image_url"]]
        pics = [u.split("#")[0] for u in urls if re.search(r"\.jpe?g", u, re.I)]
        pics = ["https:" + u if u.startswith("//") else u for u in pics]
        if pics:
            out.append(other("loc", "Library of Congress", as_text(r.get("title")), page, pics[-1],
                             pics[min(1, len(pics) - 1)], "No known restrictions on publication",
                             as_text(item.get("contributor_names") or r.get("contributor")), as_text(r.get("date")),
                             as_text(r.get("description")), page))
    return out


def met(name):
    api = "https://collectionapi.metmuseum.org/public/collection/v1/"
    data = get_json("met", api + "search", {"hasImages": "true", "q": '"%s"' % name})
    out = []
    for oid in (data.get("objectIDs") or [])[:12]:
        try:
            o = get_json("met", api + "objects/%d" % int(oid))
        except SourceOff:
            raise
        except Exception:  # noqa: BLE001
            continue
        if not o.get("isPublicDomain") or not o.get("primaryImage") or not mentions(
                name, o.get("title"), o.get("artistDisplayName"), o.get("creditLine")):
            continue
        out.append(other("met", "The Metropolitan Museum of Art", o.get("title"), o.get("objectURL"),
                         o["primaryImage"], o.get("primaryImageSmall") or o["primaryImage"], "CC0",
                         o.get("artistDisplayName"), o.get("objectDate"),
                         "%s. %s. %s" % (o.get("objectName", ""), o.get("medium", ""), o.get("creditLine", "")),
                         CC0, credit=o.get("creditLine")))
        if len(out) >= 6:
            break
    return out


def artic(name):
    data = get_json("artic", "https://api.artic.edu/api/v1/artworks/search", {
        "q": name, "query[term][is_public_domain]": "true", "limit": "12",
        "fields": "id,title,image_id,artist_display,date_display,credit_line,is_public_domain"})
    iiif, out = "https://www.artic.edu/iiif/2/%s/full/%s,/0/default.jpg", []
    for r in data.get("data") or []:
        if r.get("image_id") and r.get("is_public_domain") and mentions(
                name, r.get("title"), r.get("artist_display"), r.get("credit_line")):
            out.append(other("artic", "Art Institute of Chicago", r.get("title"),
                             "https://www.artic.edu/artworks/%s" % r["id"], iiif % (r["image_id"], 843),
                             iiif % (r["image_id"], 400), "CC0", r.get("artist_display"), r.get("date_display"),
                             r.get("credit_line"), CC0))
    return out[:6]


def cleveland(name):
    data = get_json("cleveland", "https://openaccess-api.clevelandart.org/api/artworks/", {
        "q": name, "cc0": "1", "has_image": "1", "limit": "12"})
    out = []
    for r in data.get("data") or []:
        who = "; ".join(c.get("description") or "" for c in r.get("creators") or [])
        web = (r.get("images") or {}).get("web") or {}
        if r.get("share_license_status") == "CC0" and web.get("url") and mentions(name, r.get("title"), who, r.get("creditline")):
            out.append(other("cleveland", "Cleveland Museum of Art", r.get("title"), r.get("url"), web["url"], web["url"],
                             "CC0", who, r.get("creation_date"),
                             "%s. %s" % (r.get("technique") or "", r.get("creditline") or ""), CC0))
    return out[:6]


def nasa(name):
    data = get_json("nasa", "https://images-api.nasa.gov/search", {"q": name, "media_type": "image", "page_size": "15"})
    out = []
    for it in (data.get("collection") or {}).get("items") or []:
        d = (it.get("data") or [{}])[0]
        thumb = next((x["href"] for x in it.get("links") or [] if x.get("href")), "")
        text = "%s %s" % (d.get("title", ""), d.get("description", ""))
        if not thumb or not mentions(name, text) or re.search(r"copyright|\u00a9", text, re.I):
            continue
        out.append(other("nasa", "NASA", d.get("title"),
                         "https://images.nasa.gov/details/" + urllib.parse.quote(d.get("nasa_id", "")),
                         thumb.replace("~thumb", "~medium"), thumb, "Public domain (NASA)",
                         d.get("photographer") or d.get("secondary_creator") or "NASA/" + (d.get("center") or ""),
                         d.get("date_created"), d.get("description"),
                         "https://www.nasa.gov/nasa-brand-center/images-and-media/"))
    return out[:8]


def wellcome(name):
    data = get_json("wellcome", "https://api.wellcomecollection.org/catalogue/v2/images", {
        "query": name, "locations.license": "pdm,cc-0,cc-by", "pageSize": "12", "include": "source.contributors"})
    out = []
    for r in data.get("results") or []:
        th, src = r.get("thumbnail") or {}, r.get("source") or {}
        lic = {"pdm": "Public domain", "cc-0": "CC0", "cc-by": "CC BY 4.0"}.get((th.get("license") or {}).get("id"))
        base = re.sub(r"/info\.json$", "", th.get("url") or "")
        if not lic or not base.startswith("https://iiif.wellcomecollection.org/") or not mentions(name, src.get("title")):
            continue
        who = "; ".join(as_text((c.get("agent") or {}).get("label")) for c in src.get("contributors") or [])
        out.append(other("wellcome", "Wellcome Collection", src.get("title"),
                         "https://wellcomecollection.org/works/%s/images?id=%s" % (src.get("id"), r.get("id")),
                         base + "/full/1200,/0/default.jpg", base + "/full/400,/0/default.jpg", lic, who, "",
                         src.get("title"), (th.get("license") or {}).get("url") or ""))
    return out[:6]


OTHERS = {"openverse": openverse, "loc": loc, "met": met, "artic": artic,
          "cleveland": cleveland, "nasa": nasa, "wellcome": wellcome}


# ---------------------------------------------------------------- one page

def safe_name(n, rec):
    ext, base = ".jpg", rec["commons_title"]
    if rec["source"] == "commons":
        base = base.split(":", 1)[-1].rsplit(".", 1)[0]
        if rec.get("mime") in ("image/png", "image/gif"):
            ext = ".png"
    base = re.sub(r"[^A-Za-z0-9]+", "-", base)
    return "%02d-%s%s" % (n, base[:50].strip("-").lower() or "image", ext)


def done_count(out, slug):
    """Pages finished in an earlier run are skipped."""
    try:
        with open(os.path.join(out, slug, "candidates.json"), encoding="utf-8") as f:
            return sum(1 for r in json.load(f) if r.get("downloaded"))
    except Exception:  # noqa: BLE001
        return None


def do_page(out, slug, spec, facts):
    started = time.time()
    folder = os.path.join(out, slug)
    os.makedirs(folder, exist_ok=True)
    name, extra = name_of(spec), {}

    def ask(key):
        try:
            extra[key] = OTHERS[key](name)
        except SourceOff:
            pass                      # said once, in the table of sites
        except Exception as e:  # noqa: BLE001
            failed(slug, LANES[key].name, e)

    threads = [threading.Thread(target=ask, args=(k,), daemon=True) for k in OTHERS if name and not LANES[k].off]
    for t in threads:
        t.start()
    records = from_commons(slug, spec, facts)
    for t in threads:
        t.join(600)
    # take turns between the other sources, so that one doesn't fill all the places
    rows, others = [list(extra.get(k) or []) for k in OTHERS], []
    while any(rows) and len(others) < MAX_OTHER:
        for r in rows:
            if r and len(others) < MAX_OTHER:
                others.append(r.pop(0))
    records += others

    hashes, hash_lock = set(), threading.Lock()

    def save(job):
        n, rec = job
        rec["file"] = safe_name(n, rec)
        path = os.path.join(folder, rec["file"])
        lane = rec.pop("lane")
        try:
            body, _ = fetch(lane, rec["thumb_url"], tries=3)
            if len(body) < 500 or body[:1] in (b"<", b"{"):
                raise RuntimeError("not a picture")
            h = hashlib.md5(body).hexdigest()
            with hash_lock:
                if h in hashes:
                    rec["error"] = "same picture as another one"
                    return
                hashes.add(h)
            with open(path + ".part", "wb") as f:
                f.write(body)
            os.replace(path + ".part", path)
            rec["downloaded"] = True
        except SourceOff:
            rec["error"] = "source off"
        except Exception as e:  # noqa: BLE001
            rec["error"] = str(e)[:200]
            failed(slug, "picture " + rec["commons_title"], e)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(save, enumerate(records, 1)))
    keep = {r["file"] for r in records if r["downloaded"]}
    for f in os.listdir(folder):    # leftovers of a run that was stopped in the middle of this page
        if f not in keep and re.search(r"^\d\d-.*\.(jpg|png|part)$", f):
            os.remove(os.path.join(folder, f))
    tmp = os.path.join(folder, "candidates.json.part")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(folder, "candidates.json"))
    return {"images": len(keep), "commons": sum(1 for r in records if r["downloaded"] and r["source"] == "commons"),
            "seconds": round(time.time() - started)}


# ---------------------------------------------------------------- batches and upload

def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def ready_batches():
    out = []
    for name in sorted(os.listdir(ROOT)):
        m = re.fullmatch(r"WEEKEND-BATCH-(\d+)-READY\.txt", name)
        if not m:
            continue
        nn = m.group(1)
        qf = os.path.join(BATCH_DIR, "batch-%s.json" % nn)
        if os.path.exists(qf) and not os.path.exists(os.path.join(WK, "batch-%s" % nn, "DONE.txt")):
            out.append((nn, qf))
    return out


def sync_push(message, paths, no_push):
    """Commit only finished work and push it, pulling first."""
    if no_push:
        return "not pushed (--no-push)"
    paths = [os.path.relpath(p, ROOT).replace(os.sep, "/") for p in paths if os.path.exists(p)]
    for part in chunks(paths, 20):
        git("add", "--", *part)
    ident = []
    if not git("config", "user.email").stdout.strip():
        ident = ["-c", "user.name=Maasei image script",
                 "-c", "user.email=image-script@users.noreply.github.com"]
    if git("diff", "--cached", "--quiet").returncode != 0:
        c = git(*ident, "commit", "-m", message)
        if c.returncode != 0:
            return "COMMIT FAILED: " + (c.stderr or c.stdout).strip()[:300]
    last = ""
    for _ in range(3):
        git(*ident, "pull", "--rebase", "--autostash", "origin", BRANCH)
        p = git("push", "origin", "HEAD:" + BRANCH)
        if p.returncode == 0:
            return "pushed to branch " + BRANCH
        last = (p.stderr or p.stdout).strip()[:300]
        sleep(10)
    return "PUSH FAILED: " + last


def write_summary(out, nn, total_pages, results, started):
    new = [r for r in results.values() if not r.get("earlier")]
    with fail_lock:
        fails = list(failures)
    lines = ["# Weekend batch %s, run of %s" % (nn, datetime.datetime.now().strftime("%Y-%m-%d %H:%M")), "",
             "Pages: %d of %d. Images: %d. Pages this run: %d in %.1f minutes. Failures this run: %d." % (
                 len(results), total_pages, sum(r["images"] for r in results.values()), len(new),
                 (time.time() - started) / 60, len(fails)),
             "", "| page | images | from Commons | seconds |", "|---|---|---|---|"]
    lines += ["| %s | %d | %s | %s |" % (s, r["images"], r.get("commons", ""), r.get("seconds", ""))
              for s, r in results.items()]
    lines += ["", "## Sites", "", "| site | requests | told to slow down | seconds told to wait | errors | off |",
              "|---|---|---|---|---|---|"]
    lines += ["| %s | %d | %d | %.0f | %d | %s |" % (
        la.name, la.stats["requests"], la.stats["slow_down"], la.stats["waited"], la.stats["errors"], la.off)
        for la in LANES.values()]
    lines += ["", "## Failures", ""] + (["- %s: %s: %s" % f for f in fails] or ["None."])
    path = os.path.join(out, "SUMMARY.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def run_batch(nn, qf, no_push, only):
    out = os.path.join(WK, "batch-%s" % nn)
    os.makedirs(out, exist_ok=True)
    with open(qf, encoding="utf-8") as f:
        specs = json.load(f)
    slugs = [s for s in (only or specs) if s in specs]
    del failures[:]
    started, results, todo = time.time(), {}, []
    for s in slugs:
        prev = done_count(out, s)
        if prev is None:
            todo.append(s)
        else:
            results[s] = {"images": prev, "earlier": True}
    log("[batch %s] %d pages, %d done earlier" % (nn, len(slugs), len(results)))
    if todo:
        facts = prepare({s: specs[s] for s in todo})
        log("[batch %s] articles and categories read in %.0f seconds" % (nn, time.time() - started))
        fresh = []
        with ThreadPoolExecutor(PAGES_AT_ONCE) as pool:
            jobs = {pool.submit(do_page, out, s, specs[s], facts[s]): s for s in todo}
            for n, job in enumerate(as_completed(jobs), 1):
                s = jobs[job]
                try:
                    results[s] = job.result()
                    fresh.append(os.path.join(out, s))
                except Exception as e:  # noqa: BLE001
                    results[s] = {"images": 0, "seconds": 0}
                    failed(s, "whole page", e)
                log("[batch %s %d/%d] %s: %d images, %.1f minutes in all" % (
                    nn, n, len(todo), s, results[s]["images"], (time.time() - started) / 60))
                if len(fresh) >= PUSH_EVERY and n < len(todo):   # the other pages go on meanwhile
                    fresh.append(write_summary(out, nn, len(slugs), results, started))
                    log("  progress upload: " + sync_push(
                        "Weekend batch %s: progress (%d pages)" % (nn, len(results)), fresh, no_push))
                    fresh = []
    paths = [os.path.join(out, s) for s in results if done_count(out, s) is not None]
    paths.append(write_summary(out, nn, len(slugs), results, started))
    if not only:
        done = os.path.join(out, "DONE.txt")
        with open(done, "w", encoding="utf-8") as f:
            f.write("done %s\n" % datetime.datetime.now().isoformat(timespec="minutes"))
        paths.append(done)
    total = sum(r["images"] for r in results.values())
    up = sync_push("Weekend batch %s: %d images, %d pages" % (nn, total, len(results)), paths, no_push)
    log("RESULT batch %s: %d images on %d pages in %.1f minutes, %d failures; upload: %s" % (
        nn, total, len(results), (time.time() - started) / 60, len(failures), up))
    return up


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--no-pull", action="store_true")
    ap.add_argument("--only", nargs="+")
    a = ap.parse_args()
    if not a.no_pull and not a.no_push:
        git("pull", "--rebase", "--autostash", "origin", BRANCH)
    todo = ready_batches()
    if not todo:
        log("Nothing to do: every ready batch has results.")
        return
    try:
        wm(COMMONS, {"action": "query", "meta": "siteinfo"})
    except Exception as e:  # noqa: BLE001
        log("FAILED: can't reach Wikimedia Commons (%s). Try again later." % e)
        sys.exit(2)
    bad = False
    for nn, qf in todo:
        try:
            up = run_batch(nn, qf, a.no_push, a.only)
        except Exception:  # noqa: BLE001 - say on the branch what broke; the next run tries again
            note = os.path.join(WK, "batch-%s" % nn, "SCRIPT-ERROR.txt")
            with open(note, "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
            log(traceback.format_exc())
            sync_push("Weekend batch %s: script error" % nn, [note], a.no_push)
            sys.exit(1)
        bad = bad or up.startswith(("PUSH", "COMMIT"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
