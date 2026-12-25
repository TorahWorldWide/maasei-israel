#!/usr/bin/env python3
"""Download image candidates from Wikimedia Commons for the new Maasei Israel pages.

Run it on a computer where Wikimedia is reachable (the cloud can't reach it).
Standard library only. Python 3.8+.

What it does, for every page in company-scripts/image_queries.json:
  1. Collects the Commons images used in the listed Wikipedia articles
     (English, and Hebrew where given), then runs a few Commons searches.
  2. Keeps free files only (anything on Commons), skips icons, flags, logos
     and tiny pictures, and keeps up to MAX_PER_PAGE candidates.
  3. Downloads a 500px preview of each, and saves its licence, author,
     description and source page in candidates.json beside it.
  4. Writes image-candidates/2026-12-18/SUMMARY.md (what worked, what failed),
     then commits and pushes everything to the branch it is on, so the
     results reach Claude without any copying.

It keeps going past single failures and can be run again: files already
downloaded are skipped.

Usage:
  python company-scripts/image_candidates.py            # all pages, then push
  python company-scripts/image_candidates.py --no-push  # don't commit or push
  python company-scripts/image_candidates.py --only SLUG [SLUG ...]
"""

import argparse
import datetime
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUERIES = os.path.join(ROOT, "company-scripts", "image_queries.json")
# weekend 25.12: batches. A batch is company-scripts/weekend/batch-NN.json plus the marker
# WEEKEND-BATCH-NN-READY.txt at the repository root. Results go to
# image-candidates/weekend-2026-12-25/batch-NN/, which gets DONE.txt when the batch is finished.
WK = os.path.join(ROOT, "image-candidates", "weekend-2026-12-25")
BATCH_DIR = os.path.join(ROOT, "company-scripts", "weekend")
OUT = WK
BRANCH = "image-candidates-weekend-2026-12-25"

UA = "MaaseiIsraelImageCandidates/1.0 (research script; python-urllib)"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WIKI_API = "https://{lang}.wikipedia.org/w/api.php"

MAX_PER_PAGE = 40      # candidates kept per page
THUMB_WIDTH = 500      # preview width (a standard Wikimedia thumbnail step)
MIN_SIDE = 300         # skip pictures smaller than this on the long side
SEARCH_LIMIT = 15      # results per Commons search
SEARCH_PAUSE = 2.0     # extra pause before each search (the search was often busy in round 1)
PAUSE = 0.25           # seconds between API calls, to be polite
DL_PAUSE = 1.0         # seconds between picture downloads (Wikimedia limits fast downloads)

SKIP_WORDS = re.compile(
    r"(flag[ _]of|coat[ _]of[ _]arms|logo|icon|symbol|wiki|commons-|"
    r"edit-clear|question[ _]book|ambox|padlock|portal|stub|signature|"
    r"locator|location[ _]map|blank[ _]map|disambig|nuvola|crystal[ _]clear|"
    r"emblem|seal[ _]of|red[ _]pencil|folder|increase2|decrease|steady)",
    re.I,
)
SKIP_MIME = {"image/svg+xml", "application/pdf", "image/vnd.djvu", "video/webm",
             "video/ogg", "audio/ogg", "image/x-xcf", "audio/wav", "audio/mpeg"}

failures = []   # (slug, what, reason)


try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass


def log(msg):
    print(msg, flush=True)


def get_json(url, params, tries=6):
    params = dict(params, format="json", formatversion="2", maxlag="5")
    full = url + "?" + urllib.parse.urlencode(params)
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(full, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.loads(r.read().decode("utf-8"))
            if "error" in data:
                code = data["error"].get("code", "")
                if code in ("maxlag", "cirrussearch-too-busy-error", "ratelimited"):
                    time.sleep(8 * (i + 1))  # the search is busy: wait and try again
                    last = code
                    continue
                raise RuntimeError("API error: " + code)
            time.sleep(PAUSE)
            return data
        except (urllib.error.URLError, TimeoutError, ConnectionError, RuntimeError,
                json.JSONDecodeError) as e:
            last = str(e)
            if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                time.sleep(20 * (i + 1))
            if isinstance(e, urllib.error.HTTPError) and e.code == 404:
                break
            time.sleep(3 * (i + 1))
    raise RuntimeError(last or "unknown error")


def download(url, path, tries=3):
    global DL_PAUSE
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if len(data) < 500:
                raise RuntimeError("file too small (%d bytes)" % len(data))
            tmp = path + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
            time.sleep(DL_PAUSE)
            return
        except urllib.error.HTTPError as e:
            last = "HTTP %d" % e.code
            if e.code == 429:
                try:
                    wait = int(e.headers.get("Retry-After", "20"))
                except Exception:  # noqa: BLE001
                    wait = 20
                time.sleep(min(max(wait, 10), 60))
                DL_PAUSE = min(DL_PAUSE * 2, 8.0)  # slow down for the rest of the run
            elif e.code in (403, 404):
                break
            else:
                time.sleep(3 * (i + 1))
        except Exception as e:  # noqa: BLE001 - keep going past any single failure
            last = str(e)
            time.sleep(3 * (i + 1))
    raise RuntimeError(last or "unknown error")


def strip_html(s):
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def article_files(lang, title):
    """File titles used in one Wikipedia article (in page order)."""
    data = get_json(WIKI_API.format(lang=lang), {
        "action": "query", "titles": title, "redirects": "1",
        "prop": "images", "imlimit": "max",
    })
    pages = data.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        raise RuntimeError("article not found")
    return [im["title"] for im in pages[0].get("images", [])]


def commons_category(cat):
    """Files in a Commons category (round 2)."""
    data = get_json(COMMONS_API, {
        "action": "query", "list": "categorymembers", "cmtitle": cat,
        "cmtype": "file", "cmlimit": "50",
    })
    return [m["title"] for m in data.get("query", {}).get("categorymembers", [])]


def commons_search(query):
    time.sleep(SEARCH_PAUSE)
    data = get_json(COMMONS_API, {
        "action": "query", "list": "search", "srnamespace": "6",
        "srsearch": query + " filetype:bitmap", "srlimit": str(SEARCH_LIMIT),
    })
    return [h["title"] for h in data.get("query", {}).get("search", [])]


def commons_info(titles):
    """imageinfo for Commons file titles; files not on Commons are dropped."""
    out = {}
    for i in range(0, len(titles), 40):
        chunk = titles[i:i + 40]
        data = get_json(COMMONS_API, {
            "action": "query", "titles": "|".join(chunk),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": str(THUMB_WIDTH),
            "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|Credit|"
                                   "ImageDescription|DateTimeOriginal|"
                                   "AttributionRequired|UsageTerms|Restrictions",
        })
        norm = {n["to"]: n["from"] for n in data.get("query", {}).get("normalized", [])}
        for p in data.get("query", {}).get("pages", []):
            if p.get("missing") or not p.get("imageinfo"):
                continue
            title = p["title"]
            out[norm.get(title, title)] = out[title] = p["imageinfo"][0]
    return out


def keep(title, info):
    if SKIP_WORDS.search(title):
        return False
    if info.get("mime") in SKIP_MIME:
        return False
    if max(info.get("width", 0), info.get("height", 0)) < MIN_SIDE:
        return False
    return True


def safe_name(n, title, mime):
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
           "image/tiff": ".jpg", "image/webp": ".webp"}.get(mime, ".jpg")
    if mime == "image/png" or mime == "image/gif":
        ext = ".png"  # thumbnails of these come back as png
    base = re.sub(r"[^A-Za-z0-9]+", "-", title.split(":", 1)[-1].rsplit(".", 1)[0])
    return "%02d-%s%s" % (n, base[:60].strip("-").lower() or "image", ext)


def done_count(slug):
    """Pages finished in an earlier run are skipped (page-level resume)."""
    meta = os.path.join(OUT, slug, "candidates.json")
    if not os.path.exists(meta):
        return None
    try:
        recs = json.load(open(meta, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    return sum(1 for r in recs if r.get("downloaded"))


def do_page(slug, spec):
    folder = os.path.join(OUT, slug)
    os.makedirs(folder, exist_ok=True)
    found = []  # (title, where)
    # round 2: files already found for this page in round 1 are left out
    seen = set(spec.get("exclude", []))

    def add(titles, where):
        for t in titles:
            if t not in seen:
                seen.add(t)
                found.append((t, where))

    for title in spec.get("wiki", []):
        try:
            add(article_files("en", title), "en.wikipedia: " + title)
        except Exception as e:  # noqa: BLE001
            failures.append((slug, "article en:" + title, str(e)))
    for title in spec.get("hewiki", []):
        try:
            add(article_files("he", title), "he.wikipedia: " + title)
        except Exception as e:  # noqa: BLE001
            failures.append((slug, "article he:" + title, str(e)))
    for lang, title in spec.get("wikis", []):
        try:
            add(article_files(lang, title), lang + ".wikipedia: " + title)
        except Exception as e:  # noqa: BLE001
            failures.append((slug, "article " + lang + ":" + title, str(e)))
    for cat in spec.get("categories", []):
        try:
            add(commons_category(cat), "commons category: " + cat)
        except Exception as e:  # noqa: BLE001
            failures.append((slug, "category " + cat, str(e)))
    for q in spec.get("commons", []):
        try:
            add(commons_search(q), "commons search: " + q)
        except Exception as e:  # noqa: BLE001
            failures.append((slug, "search '" + q + "'", str(e)))

    infos = {}
    try:
        infos = commons_info([t for t, _ in found if not SKIP_WORDS.search(t)])
    except Exception as e:  # noqa: BLE001
        failures.append((slug, "file details", str(e)))

    cands = []
    for title, where in found:
        info = infos.get(title)
        if not info or not keep(title, info):
            continue
        cands.append((title, where, info))
        if len(cands) >= MAX_PER_PAGE:
            break

    records = []
    old = {}
    meta_path = os.path.join(folder, "candidates.json")
    if os.path.exists(meta_path):
        try:
            old = {r["commons_title"]: r for r in json.load(open(meta_path, encoding="utf-8"))}
        except Exception:  # noqa: BLE001
            old = {}

    for n, (title, where, info) in enumerate(cands, 1):
        em = info.get("extmetadata", {})
        val = lambda k: strip_html(em.get(k, {}).get("value", ""))  # noqa: E731
        fname = old.get(title, {}).get("file") or safe_name(n, title, info.get("mime", ""))
        path = os.path.join(folder, fname)
        rec = {
            "file": fname,
            "commons_title": title,
            "found_via": where,
            "source_page": info.get("descriptionurl", ""),
            "original_url": info.get("url", ""),
            "thumb_url": info.get("thumburl", ""),
            "width": info.get("width"),
            "height": info.get("height"),
            "mime": info.get("mime"),
            "licence": val("LicenseShortName"),
            "licence_url": val("LicenseUrl"),
            "author": val("Artist")[:300],
            "credit": val("Credit")[:300],
            "attribution_required": val("AttributionRequired"),
            "restrictions": val("Restrictions"),
            "date": val("DateTimeOriginal")[:60],
            "description": val("ImageDescription")[:700],
            "downloaded": False,
        }
        if os.path.exists(path):
            rec["downloaded"] = True
        else:
            try:
                download(info.get("thumburl") or info["url"], path)
                rec["downloaded"] = True
            except Exception as e:  # noqa: BLE001
                failures.append((slug, "download " + title, str(e)))
        records.append(rec)

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)
    write_sheet(folder, slug, records)
    return sum(1 for r in records if r["downloaded"])


def write_sheet(folder, slug, records):
    """A simple page to look at all candidates in a browser."""
    rows = []
    for r in records:
        if not r["downloaded"]:
            continue
        rows.append(
            '<figure><a href="%s"><img src="%s" loading="lazy"></a>'
            "<figcaption><b>%s</b><br>%s<br><i>%s</i></figcaption></figure>"
            % (html.escape(r["source_page"]), html.escape(r["file"]),
               html.escape(r["file"]), html.escape(r["description"][:160]),
               html.escape(r["licence"]))
        )
    page = ("<!doctype html><meta charset=utf-8><title>%s</title>"
            "<style>body{font-family:sans-serif;display:flex;flex-wrap:wrap;gap:12px}"
            "figure{width:260px;margin:0}img{width:260px}figcaption{font-size:12px}</style>"
            "<h2 style='width:100%%'>%s</h2>%s" % (slug, slug, "".join(rows)))
    with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def ready_batches():
    out = []
    for name in sorted(os.listdir(ROOT)):
        m = re.fullmatch(r"WEEKEND-BATCH-(\d+)-READY\.txt", name)
        if not m:
            continue
        nn = m.group(1)
        qf = os.path.join(BATCH_DIR, "batch-%s.json" % nn)
        done = os.path.join(WK, "batch-%s" % nn, "DONE.txt")
        if os.path.exists(qf) and not os.path.exists(done):
            out.append((nn, qf))
    return out


def sync_push(message, no_push):
    """Commit the results and push them to the branch, pulling first."""
    if no_push:
        return "not pushed (--no-push)"
    git("add", "-A", "image-candidates")
    ident = []
    if not git("config", "user.email").stdout.strip():
        ident = ["-c", "user.name=Maasei image script",
                 "-c", "user.email=image-script@users.noreply.github.com"]
    c = git(*ident, "commit", "-m", message)
    if c.returncode != 0 and "nothing to commit" not in (c.stdout + c.stderr):
        return "COMMIT FAILED: " + (c.stderr or c.stdout).strip()[:300]
    last = ""
    for _ in range(3):
        git(*ident, "pull", "--rebase", "--autostash", "origin", BRANCH)
        p = git("push", "origin", "HEAD:" + BRANCH)
        if p.returncode == 0:
            return "pushed to branch " + BRANCH
        last = (p.stderr or p.stdout).strip()[:300]
        time.sleep(10)
    return "PUSH FAILED: " + last


def run_batch(nn, qf, no_push, only):
    global OUT
    OUT = os.path.join(WK, "batch-%s" % nn)
    os.makedirs(OUT, exist_ok=True)
    specs = json.load(open(qf, encoding="utf-8"))
    slugs = only or list(specs)
    counts, started = {}, time.time()
    del failures[:]
    for i, slug in enumerate(slugs, 1):
        if slug not in specs:
            continue
        prev = done_count(slug)
        if prev is not None:
            counts[slug] = prev
            log("[batch %s %d/%d] %s: %d images (done earlier)" % (nn, i, len(slugs), slug, prev))
            continue
        try:
            counts[slug] = do_page(slug, specs[slug])
        except Exception as e:  # noqa: BLE001
            counts[slug] = 0
            failures.append((slug, "whole page", str(e)))
        log("[batch %s %d/%d] %s: %d images" % (nn, i, len(slugs), slug, counts[slug]))
        if i % 8 == 0:  # push progress now and then, so a stop loses little
            log("  progress upload: " + sync_push("Weekend batch %s: progress (%d pages)" % (nn, i), no_push))
    total = sum(counts.values())
    lines = ["# Weekend batch %s, run of %s" % (nn, datetime.datetime.now().strftime("%Y-%m-%d %H:%M")), "",
             "Pages: %d. Images: %d. Minutes this run: %.0f. Failures this run: %d." % (
                 len(counts), total, (time.time() - started) / 60, len(failures)), "",
             "| page | images |", "|---|---|"] + ["| %s | %d |" % kv for kv in counts.items()]
    lines += ["", "## Failures", ""] + (["- %s: %s: %s" % f for f in failures] or ["None."])
    with open(os.path.join(OUT, "SUMMARY.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if not only:
        with open(os.path.join(OUT, "DONE.txt"), "w", encoding="utf-8") as f:
            f.write("done %s\n" % datetime.datetime.now().isoformat(timespec="minutes"))
    up = sync_push("Weekend batch %s: %d images, %d pages" % (nn, total, len(counts)), no_push)
    log("RESULT batch %s: %d images on %d pages, %d failures; upload: %s" % (nn, total, len(counts), len(failures), up))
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
        get_json(COMMONS_API, {"action": "query", "meta": "siteinfo"})
    except Exception as e:  # noqa: BLE001
        log("FAILED: can't reach Wikimedia Commons (%s). Try again later." % e)
        sys.exit(2)
    bad = False
    for nn, qf in todo:
        up = run_batch(nn, qf, a.no_push, a.only)
        bad = bad or up.startswith(("PUSH", "COMMIT"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
