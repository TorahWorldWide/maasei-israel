#!/usr/bin/env python3
"""Maasei Israel: find YouTube videos for deed pages and read their captions.
Standard library only. Needs yt-dlp.exe (path in --exe). Downloads no video and no sound, uses no
sign-in and no browser cookies. One request at a time, with pauses; stops for good when YouTube refuses.
The repository is public, so whole captions never leave this computer: they are kept in --keep (outside
the repository). Results hold title, channel, length, start of the description, the public counts
(views, likes, comments, the channel's subscribers; null when YouTube shows none), and short lines around the
page's key words. For an official body's channel (captions/official.json) the results hold longer passages,
at most a quarter of the captions and 1200 words. More passages from kept captions can be asked for in
captions/passages-NAME.json, with the same limit.
A sheet for each deed (numbers, sorted by views, short lines) and its whole transcripts are written to --keep/sheets.
They leave this computer only when captions/private.json names a private repository of the owner.

  python video_captions.py --exe PATH --in trial.json --out DIR          one list
  python video_captions.py --exe PATH --keep DIR --queue --until "2026-12-30 22:00"
      works through company-scripts/captions/QUEUE-2.txt, then looks for new lists every 10 minutes until the time given.
      It writes to video-captions/ and sends nothing itself: captions_publish.py does that, from a second folder.
A line "run-NAME 10" reads run-NAME.json: 8 results per search, 10 videos read in full. A line "wide-NAME 15" reads the
same list: 60 results per search, a list of up to 100 videos about the deed, and the most viewed read in full, one by one,
until 15 have captions that name the deed. The page's own videos and official bodies come first.
A line "trial-NAME 100" does the same with its own list trial-NAME.json, reads the whole list and notes how long each step took.
A line "score-NAME" gives the transcripts of trial-NAME to the claude program of this computer (no tools, text only)
with captions/SCORING.md. Only points, short reasons and timings are pushed, never the transcripts.
A line "counts-NAME" adds the counts to pages that were finished before they were saved.
After a restart, finished pages are skipped and a page that was cut off in the middle is done again.
Input: {slug: {"queries": [..], "ids": [..], "terms": [..]}}   Output: DIR/<slug>.json, DIR/SUMMARY.md
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata, urllib.error, urllib.request

import score_videos

BASE = ["--ignore-config", "--no-warnings", "--no-progress", "--no-playlist", "--no-cache-dir",
        "--sleep-requests", "2", "--retries", "2", "--socket-timeout", "30"]
REFUSED = re.compile(r"HTTP Error 429|Too Many Requests|not a bot|Sign in to confirm", re.I)
ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
COUNTS = ("view_count", "like_count", "comment_count", "channel_follower_count")
FOUND, LISTED = 60, 100     # results asked for per search, and the most videos that a page's list shows
TRIES, OTHERS = 45, 10      # the most videos opened for one page, and how many of the less sure ones may be tried
ORDER = "views"             # how a page was read; a page read in an older order is read again, without the videos it already has
TIME_UP = "time is up"


class Refused(Exception):
    pass


def run(exe, args, timeout=180):
    try:
        p = subprocess.run(exe + BASE + args, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    err = p.stderr.decode("utf-8", "replace")
    if REFUSED.search(err):
        raise Refused(err.strip()[-300:])
    return p.stdout.decode("utf-8", "replace"), err.strip()[-300:]


def search(exe, q, n):
    out, err = run(exe, ["--flat-playlist", "-J", f"ytsearch{n}:{q}"])
    try:
        rows = json.loads(out).get("entries") or []
    except (TypeError, ValueError):
        return [], err or "no answer"
    return [r["id"] for r in rows if r and ID.match(str(r.get("id", "")))], ""


def search_rows(exe, q, n):
    """The search answer alone already holds title, channel, length and views, so a long list costs few requests."""
    out, err = run(exe, ["--flat-playlist", "-J", f"ytsearch{n}:{q}"])
    try:
        rows = json.loads(out).get("entries") or []
    except (TypeError, ValueError):
        return [], err or "no answer"
    return [r for r in rows if r and ID.match(str(r.get("id", "")))], ""


def fold(x):
    return "".join(c for c in unicodedata.normalize("NFKD", x or "") if not unicodedata.combining(c)).lower()


def matching(row, terms):
    """The page's key words that the title, the channel or the search answer's short text holds."""
    text, out = fold(" ".join(str(row.get(k) or "") for k in ("title", "channel", "description"))), []
    for t in terms:
        f = fold(t)
        if len(f) > 2 and (re.search(r"(?<!\w)" + re.escape(f), text) if f.isascii() else f in text):
            out.append(t)
    return out


def main_terms(terms):
    """The key words that name the deed: the first one, and any in another alphabet."""
    return [t for i, t in enumerate(terms or []) if i == 0 or not fold(t).isascii()]


def first_names(query, term):
    """The words before the surname in the page's first search, such as "Adam" for Politzer."""
    w = re.findall(r"\w+", fold(query))
    t = (re.findall(r"\w+", fold(term)) or [""])[0]
    return [x for x in w[:w.index(t)] if len(x) > 2 and x not in ("the", "rabbi", "sir", "actor", "history")] if t in w else []


def wide_list(found, terms, own, off, queries=("",)):
    """The page's list, most viewed first, and the order to read it in:
    1. the page's own videos, 2. official bodies, 3. videos about the deed, most viewed first,
    4. a few of the search's own best answers, for a page that few videos name."""
    rows, first = {}, (terms or [""])[0]
    given = first_names(queries[0] if queries else "", first)
    for answer in found:
        for rank, r in enumerate(answer):
            text = fold(" ".join(str(r.get(k) or "") for k in ("title", "channel", "description")))
            x = rows.setdefault(r["id"], {"id": r["id"], "title": r.get("title"), "channel": r.get("channel"),
                                          "channel_url": r.get("channel_url"), "verified": r.get("channel_is_verified"),
                                          "seconds": r.get("duration"), "views": r.get("view_count"),
                                          "rank": rank, "matches": matching(r, terms),
                                          "given": any(re.search(r"(?<!\w)" + re.escape(g) + r"(?!\w)", text) for g in given)})
            x["rank"] = min(x["rank"], rank)
    for x in rows.values():
        x["official"] = is_official(x, off or {}) if x["matches"] or x["id"] in own else ""
    views = lambda x: -(x["views"] or 0)
    has = [x for x in rows.values() if first in x["matches"]]
    sure = [x for x in has if " " in first or x["given"] or len(x["matches"]) > 1]
    # a rare surname is enough alone (Meitner); a common one needs the first name or another key word (Politzer)
    if len(terms or []) == 1 and not given or len(sure) >= .6 * len(has):
        sure = has
    sure += [x for x in rows.values() if x not in sure and set(x["matches"]) & set(main_terms(terms)[1:])]
    about = sorted(sure, key=views)
    others = sorted((x for x in rows.values() if x not in about and (first in x["matches"] or len(x["matches"]) > 1)),
                    key=lambda x: x["rank"])
    best = sorted((x for x in rows.values() if x not in about and x not in others), key=lambda x: x["rank"])
    order = [x for x in about if x["official"]] + about + others[:OTHERS] + best[:OTHERS]
    out = list({x["id"]: x for x in [x for x in rows.values() if x["id"] in own] + order}.values())[:LISTED]
    for x in out:
        x["about"] = x in about
        x.pop("channel_url"), x.pop("verified"), x.pop("given")
    return sorted(out, key=views), list(dict.fromkeys(list(own) + [x["id"] for x in out])), len(rows)


def has_place(v, terms, keep):
    """True when the video takes one of the page's places: its captions came, and it names the deed."""
    if "error" in v or not v.get("caption_lines"):
        return False
    pats = [re.compile(r"(?<!\w)" + re.escape(fold(t)) if fold(t).isascii() else re.escape(fold(t))) for t in main_terms(terms) if len(t) > 2]
    text = fold(" ".join(str(v.get(k) or "") for k in ("title", "channel", "description")))
    if any(p.search(text) for p in pats):
        return True
    try:
        with open(os.path.join(keep, v["id"] + ".json"), encoding="utf-8") as f:
            text = fold(" ".join(x for _, x in json.load(f)["lines"]))
    except (OSError, ValueError, KeyError):
        text = fold(" ".join(v.get("extracts", [])))
    return any(p.search(text) for p in pats)


def pick_lang(info):
    """The spoken language's captions: written ones first, then YouTube's automatic ones."""
    subs = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto = info.get("automatic_captions") or {}
    lang = (info.get("language") or "").split("-")[0]
    lang = {"iw": "he"}.get(lang, lang)
    same = [k for k in subs if lang and {"iw": "he"}.get(k.split("-")[0], k.split("-")[0]) == lang]
    if same:
        return same[0], "written"
    orig = [k for k in auto if k.endswith("-orig")]
    orig.sort(key=lambda k: {"iw": "he"}.get(k.split("-")[0], k.split("-")[0]) != lang)
    if orig:
        return orig[0], "automatic"
    if subs:
        return sorted(subs, key=lambda k: (k[:2] not in ("en", "he", "iw"), k))[0], "written"
    if lang and lang in auto:
        return lang, "automatic"
    return None, "none"


def vtt_lines(text):
    out, t = [], ""
    for raw in text.splitlines():
        m = re.match(r"(\d\d):(\d\d):(\d\d)\.\d+ -->", raw)
        if m:
            t = ":".join(m.groups())
            continue
        s = re.sub(r"<[^>]+>", "", raw).replace("&nbsp;", " ").strip()
        if not t or not s or s == "WEBVTT" or (out and out[-1][1] == s):
            continue
        out.append((t, s))
    return out


def extracts(lines, terms, most=10):
    hits, seen = [], -9
    pats = [re.compile(re.escape(x), re.I) for x in terms if len(x) > 2]
    for i, (t, s) in enumerate(lines):
        near = s + " " + (lines[i + 1][1] if i + 1 < len(lines) else "")
        if i - seen > 3 and any(p.search(near) for p in pats):
            hits.append(f"[{t}] " + " ".join(x for _, x in lines[max(0, i - 1):i + 3])[:260])
            seen = i
    total = sum(1 for _, s in lines if any(p.search(s) for p in pats))
    return hits[:most], total


def samples(lines, n=5):
    step = max(1, len(lines) // (n + 1))
    return [f"[{lines[i][0]}] " + " ".join(x for _, x in lines[i:i + 3])[:200]
            for i in range(step, len(lines) - 2, step)][:n]


def words(lines):
    return sum(len(x.split()) for _, x in lines)


def passages(lines, terms, ranges=()):
    """Whole passages around the key words or in the asked time ranges, within the publishing limit."""
    pats = [re.compile(re.escape(x), re.I) for x in terms if len(x) > 2]
    want = set()
    for lo, hi in ranges:
        want |= {i for i, (t, _) in enumerate(lines) if lo <= t <= hi}
    for i, (_, x) in enumerate(lines):
        if any(p.search(x) for p in pats):
            want |= set(range(max(0, i - 3), min(len(lines), i + 6)))
    limit, used, out, last = min(1200, words(lines) // 4), 0, [], -9
    for i in sorted(want):
        used += len(lines[i][1].split())
        if used > limit:
            break
        if i == last + 1:
            out[-1] += " " + lines[i][1]
        else:
            out.append(f"[{lines[i][0]}] {lines[i][1]}")
        last = i
    return out


def is_official(rec, off):
    """How the channel matched the list of official bodies. A name alone still has to be confirmed by a reader."""
    if (rec.get("channel_url") or "").rsplit("/", 1)[-1] in off.get("ids", {}):
        return "channel id"
    if rec.get("channel") in off.get("names", []):
        return "name, verified by YouTube" if rec.get("verified") else "name only"
    return ""


def details(exe, vid):
    out, err = run(exe, ["--skip-download", "--ignore-no-formats-error", "-J",
                         "https://www.youtube.com/watch?v=" + vid])
    try:
        info = json.loads(out)
        assert isinstance(info, dict)
        return info, ""
    except (TypeError, ValueError, AssertionError):
        return None, err or "no answer"


def look(exe, vid, terms, tmp, keep="", off=None):
    t0 = time.time()
    info, err = details(exe, vid)
    took = [round(time.time() - t0, 1)]
    if info is None:
        return {"id": vid, "error": err, "took": took}
    rec = {"id": vid, "title": info.get("title"), "channel": info.get("channel"),
           "channel_url": info.get("channel_url"), "verified": info.get("channel_is_verified"),
           "seconds": info.get("duration"), "date": info.get("upload_date"),
           "language": info.get("language"), "description": (info.get("description") or "")[:600],
           "embeddable": info.get("playable_in_embed"), "captions": "none", "took": took}
    rec.update({k: info.get(k) for k in COUNTS})
    lang, kind = pick_lang(info)
    if not lang:
        return rec
    base, t0 = os.path.join(tmp, vid), time.time()
    with open(base + ".info.json", "w", encoding="utf-8") as f:
        json.dump(info, f)
    _, err = run(exe, ["--load-info-json", base + ".info.json", "--skip-download", "--ignore-no-formats-error",
                       "--write-subs", "--write-auto-subs", "--sub-langs", "^" + re.escape(lang) + "$",
                       "--sub-format", "vtt", "--sleep-subtitles", "3", "-o", base + ".%(ext)s"])
    took.append(round(time.time() - t0, 1))
    got = [f for f in os.listdir(tmp) if f.startswith(vid) and f.endswith(".vtt")]
    if not got:
        rec["captions"] = "listed, not received: " + (err or "no file")
        return rec
    with open(os.path.join(tmp, got[0]), encoding="utf-8", errors="replace") as f:
        lines = vtt_lines(f.read())
    hits, total = extracts(lines, terms)
    rec.update(captions=kind, caption_language=lang, caption_lines=len(lines), term_lines=total,
               opening=" ".join(s for _, s in lines[:6])[:300], extracts=hits)
    if total < 3:
        rec["samples"] = samples(lines)
    title = (rec["title"] or "") + " " + rec["description"]
    if keep and (total or any(x.lower() in title.lower() for x in terms)):
        with open(os.path.join(keep, vid + ".json"), "w", encoding="utf-8") as f:
            json.dump({"id": vid, "title": rec["title"], "channel": rec["channel"], "captions": kind,
                       "language": lang, "lines": lines}, f, ensure_ascii=False)
        rec["kept"] = True
    if off and is_official(rec, off):
        rec["official_channel"] = is_official(rec, off)
        rec["passages"] = passages(lines, terms)
    return rec


def read_page(path):
    """A finished page's results, or None when the file is missing or was cut off in the middle."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d.get("videos"), list) else None
    except (OSError, ValueError, AttributeError):
        return None


def write_json(path, d):
    """Writes beside the file and then swaps, so a stop in the middle leaves no half file."""
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(path + ".part", path)


def done_before(slug):
    """Videos of this page that an earlier list already read in full, with their counts: not asked again."""
    out = {}
    for path in glob.glob(os.path.join(RESULTS, "*", slug + ".json")):
        for v in (read_page(path) or {"videos": []})["videos"]:
            if "error" not in v and "view_count" in v and (v.get("caption_lines") or v.get("captions") == "none"):
                out[v["id"]] = v
    return out


def top_views(vids):
    """The three most viewed among the videos that have a place: 2 points each."""
    ok = [v for v in vids if v.get("place")] or [v for v in vids if v.get("caption_lines")]
    return [v["id"] for v in sorted(ok, key=lambda v: -(v.get("view_count") or 0))[:3]]


def paragraphs(lines, most=70):
    out, buf, t0 = [], [], ""
    for t, x in lines:
        t0 = t0 or t
        buf += x.split()
        if len(buf) >= most:
            out.append(f"[{t0}] " + " ".join(buf))
            buf, t0 = [], ""
    return out + ([f"[{t0}] " + " ".join(buf)] if buf else [])


def write_sheet(keep, page):
    """The worker's sheet for one deed, and its transcripts beside it. Both stay in --keep, never in this repository."""
    folder, cell = os.path.join(keep, "sheets"), lambda x: str("" if x is None else x).replace("|", "/").replace("\n", " ")
    os.makedirs(folder, exist_ok=True)
    vids = [v for v in page["videos"] if "error" not in v]
    vids.sort(key=lambda v: -(v.get("view_count") or 0))
    top, L, T = top_views(vids), [f"# {page['slug']}", ""], [f"# {page['slug']}: transcripts", ""]
    L += [f"Found {page.get('found', len(vids))} videos, listed {len(page.get('list', vids))}, read in full {len(vids)}.",
          "Official: matched by the channel's name still has to be confirmed. Top 3: the most viewed.", "",
          "| # | id | title | channel | official | top 3 | views | likes | comments | subscribers | date | min | captions |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, v in enumerate(vids, 1):
        L.append("| " + " | ".join(cell(x) for x in (
            i, v["id"], v.get("title"), v.get("channel"), v.get("official_channel"), "yes" if v["id"] in top else "",
            *(v.get(k) for k in COUNTS), v.get("date"), round((v.get("seconds") or 0) / 60, 1), v.get("captions"))) + " |")
    for i, v in enumerate(vids, 1):
        L += ["", f"## {i}. {v.get('title')} ({v['id']})", (v.get("description") or "").replace("\n", " ")[:400]]
        L += ["- " + x for x in v.get("extracts", [])]
        path = os.path.join(keep, v["id"] + ".json")
        if v.get("kept") and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                k = json.load(f)
            T += [f"## {i}. {v.get('title')} ({v['id']}), {k['captions']} captions, {k['language']}", "",
                  *paragraphs([tuple(x) for x in k["lines"]]), ""]
        else:
            L.append("- No transcript here: " + ("the captions don't name the deed" if v.get("caption_lines") else "no captions"))
    full = {v["id"] for v in vids}
    rest = [x for x in page.get("list", []) if x["id"] not in full]
    if rest:
        L += ["", "## The rest of the list, most viewed first", "", "| id | title | channel | views | min |", "|---|---|---|---|---|"]
        L += ["| " + " | ".join(cell(x) for x in (r["id"], r["title"], r["channel"], r["views"],
                                                 round((r["seconds"] or 0) / 60, 1))) + " |" for r in rest]
    for name, text in ((page["slug"] + ".md", L), (page["slug"] + ".transcripts.md", T)):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write("\n".join(text) + "\n")


def old_sheets(keep):
    """Sheets for pages that were finished before sheets were made. Asks YouTube nothing."""
    for path in sorted(glob.glob(os.path.join(RESULTS, "*", "*.json"))):
        d = read_page(path)
        if d and d["videos"] and not os.path.exists(os.path.join(keep, "sheets", d["slug"] + ".md")):
            write_sheet(keep, d)


def fill_counts(exe, pause, after):
    """Pages finished before the counts were saved: one request for details per video, no search, no captions."""
    n, pages, asked = 0, 0, {}
    for folder, _, files in sorted(os.walk(RESULTS)):
        for name in sorted(files):
            path = os.path.join(folder, name)
            d = read_page(path) if name.endswith(".json") and folder != RESULTS else None
            todo = [v for v in d["videos"] if "error" not in v and "view_count" not in v] if d else []
            for v in todo:
                if v["id"] not in asked:
                    try:
                        info, err = details(exe, v["id"])
                    except Refused as e:
                        return str(e)
                    asked[v["id"]] = {k: (info or {}).get(k) for k in COUNTS}
                    if err:
                        asked[v["id"]]["counts_error"] = err
                    n += 1
                    time.sleep(pause)
                v.update(asked[v["id"]])
            if todo:
                write_json(path, d)
                pages += 1
                print("counts", name[:-5], len(todo), flush=True)
                if pages % 20 == 0:
                    after(f"counts: {pages} pages")
    print("counts filled:", n, "videos on", pages, "pages", flush=True)
    return ""


def run_list(exe, src, out, per_page, pause, keep="", off=None, after=None, wide=False, until=0, fresh=False):
    """One list of pages. Returns the refusal text, TIME_UP, or an empty string.
    wide: a long list of up to LISTED videos per page, read in wide_list's order until per_page of them have a place:
    captions that came and that name the deed. TRIES is the most that one page may ask for.
    fresh: a measured trial, so nothing that an earlier list read is reused."""
    pages = json.load(open(src, encoding="utf-8"))
    os.makedirs(out, exist_ok=True)
    start, rows, stop = time.time(), [], ""
    for slug, p in pages.items():
        if not re.match(r"^[a-z0-9-]+$", slug):
            continue
        dest = os.path.join(out, slug + ".json")
        old = read_page(dest)
        if old and (not wide or fresh or old.get("order") == ORDER):
            continue
        if until and time.time() > until:
            stop = TIME_UP
            break
        t0, notes, found, extra, before = time.time(), [], [], {}, {}
        try:
            for q in p.get("queries", [])[:3]:
                t1 = time.time()
                ids, err = search_rows(exe, q, FOUND) if wide else search(exe, q, 8)
                notes.append({"query": q, "results": len(ids), "error": err, "seconds": round(time.time() - t1, 1)})
                found.append(ids)
                time.sleep(pause)
            ids = [i for i in p.get("ids", []) if ID.match(i)]
            if wide:
                shown, ids, total = wide_list(found, p.get("terms", []), ids, off, p.get("queries", []))
                extra = {"found": total, "list": shown, "order": ORDER}
                before = {} if fresh else done_before(slug)
            else:
                for k in range(8):
                    ids += [r[k] for r in found if k < len(r)]
                ids = list(dict.fromkeys(ids))[:per_page]
            vids, asked, places = [], 0, 0
            for vid in ids:
                if wide and (places >= per_page or asked >= TRIES):
                    break
                if vid in before:
                    vids.append(before[vid])
                else:
                    with tempfile.TemporaryDirectory() as tmp:
                        vids.append(look(exe, vid, p.get("terms", []), tmp, keep, off))
                    asked += 1
                    time.sleep(pause)
                if wide and has_place(vids[-1], p.get("terms", []), keep):
                    vids[-1]["place"] = places = places + 1
                else:
                    vids[-1].pop("place", None)
            if wide:
                extra.update(places=places, asked=asked)
        except Refused as e:
            stop = str(e)
            break
        write_json(dest, {"slug": slug, "searches": notes, "seconds": round(time.time() - t0), "pause": pause, **extra, "videos": vids})
        if keep:
            write_sheet(keep, read_page(dest))
        rows.append((slug, len(vids), places if wide else sum(1 for v in vids if v.get("caption_lines")), round(time.time() - t0)))
        print(*rows[-1], flush=True)
        if after and len(rows) % 20 == 0:
            after(f"{os.path.basename(out)}: {len(rows)} pages")
    if rows or stop:
        with open(os.path.join(out, "SUMMARY.md"), "a", encoding="utf-8") as f:
            f.write(f"\n# Run of {time.strftime('%Y-%m-%d %H:%M')}: {len(rows)} pages in {(time.time()-start)/60:.1f} minutes\n")
            if stop and stop != TIME_UP:
                f.write("\nSTOPPED: YouTube refused, nothing was retried. " + stop + "\n")
            f.write("\n| page | videos | with captions | seconds |\n|---|---|---|---|\n")
            f.writelines(f"| {s} | {n} | {c} | {t} |\n" for s, n, c, t in rows)
    return stop


def run_passages(src, out, keep):
    """{video id: {"terms": [..], "ranges": [["00:04:30","00:06:00"]]}} from the kept captions."""
    ask, res = json.load(open(src, encoding="utf-8")), {}
    for vid, a in ask.items():
        path = os.path.join(keep, vid + ".json")
        if not ID.match(vid) or not os.path.exists(path):
            res[vid] = {"error": "not kept"}
            continue
        k = json.load(open(path, encoding="utf-8"))
        res[vid] = {x: k[x] for x in ("title", "channel", "captions", "language")}
        res[vid]["passages"] = passages([tuple(x) for x in k["lines"]], a.get("terms", []), a.get("ranges", []))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "company-scripts", "captions")
RESULTS = os.path.join(ROOT, "video-captions")
BRANCH = "video-captions-2026-12-28"


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")


def fresh_lists():
    """Takes the lists as they are on GitHub now. Only reads: no commit, pull or push here, because on Windows a pull that
    stops half way deletes finished results. captions_publish.py sends the results, from a second folder."""
    folder = "company-scripts/captions/"
    if git("fetch", "origin", BRANCH).returncode:
        return
    for name in git("ls-tree", "--name-only", "FETCH_HEAD", folder).stdout.split("\n"):
        if re.match("^" + folder + r"[A-Za-z0-9._-]+\.(json|txt|md)$", name):
            p = subprocess.run(["git", "show", "FETCH_HEAD:" + name], cwd=ROOT, capture_output=True)
            dest = os.path.join(ROOT, *name.split("/"))
            if not p.returncode:
                with open(dest + ".part", "wb") as f:
                    f.write(p.stdout)
                os.replace(dest + ".part", dest)


def send_private(keep):
    """Sends the sheets to the owner's private repository, only when captions/private.json names one.
    Asks GitHub without signing in first: a repository that anyone can see gets nothing."""
    try:
        with open(os.path.join(LISTS, "private.json"), encoding="utf-8") as f:
            name = json.load(f)["repo"]
    except (OSError, ValueError, KeyError, TypeError):
        return
    if not re.match(r"^TorahWorldWide/[A-Za-z0-9._-]+$", str(name)):
        return
    try:
        urllib.request.urlopen("https://api.github.com/repos/" + name, timeout=30).close()
        print("sheets not sent: the repository is public", flush=True)
        return
    except urllib.error.HTTPError as e:
        if e.code != 404:
            print("sheets not sent: could not check that the repository is private", flush=True)
            return
    except OSError:
        print("sheets not sent: no answer from GitHub", flush=True)
        return
    place = keep + "-private"
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")   # never waits for a sign-in window

    def g(*args, cwd=place):
        try:
            return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, timeout=300).returncode
        except subprocess.TimeoutExpired:
            return 1
    if not os.path.isdir(os.path.join(place, ".git")):
        if g("clone", "https://github.com/" + name + ".git", place, cwd=keep):
            print("sheets not sent: could not open the private repository", flush=True)
            return
    g("checkout", "-B", "main")
    shutil.copytree(os.path.join(keep, "sheets"), os.path.join(place, "sheets"), dirs_exist_ok=True)
    g("add", "--", "sheets")
    if g("diff", "--cached", "--quiet"):
        g("commit", "-m", "Video sheets")
    g("pull", "--rebase", "origin", "main")
    if g("push", "origin", "HEAD:refs/heads/main"):
        print("sheets not sent: push failed, will be tried again", flush=True)


def queue(exe, a):
    if git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() != BRANCH:
        print("not on branch " + BRANCH + ", stopping")
        return 2
    until = time.mktime(time.strptime(a.until, "%Y-%m-%d %H:%M"))
    os.makedirs(os.path.join(a.keep, "sheets"), exist_ok=True)

    def save(message):
        print("saved here:", message, flush=True)
        send_private(a.keep)
    while time.time() < until:
        fresh_lists()
        off = json.load(open(os.path.join(LISTS, "official.json"), encoding="utf-8"))
        did = False
        # read and closed first, so that the file can be replaced while a list runs
        with open(os.path.join(LISTS, "QUEUE-2.txt"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        for line in lines:
            m = re.match(r"^((?:run|wide|trial|score|passages|counts)-[A-Za-z0-9-]+)(?:\s+(\d+))?\s*$", line)
            if m and m[1].startswith("counts"):
                done = os.path.join(RESULTS, m[1] + "-DONE.txt")
                if os.path.exists(done):
                    continue
                did = True
                if fill_counts(exe, a.pause, save):
                    save(m[1] + ": stopped, YouTube refused")
                    print("STOPPED: YouTube refused. Not trying again.")
                    return 3
                with open(done, "w") as f:
                    f.write("done " + time.strftime("%Y-%m-%d %H:%M") + "\n")
                old_sheets(a.keep)
                save(m[1] + ": done")
                break
            if m and m[1].startswith("score"):
                if not os.path.exists(os.path.join(RESULTS, m[1], "DONE.txt")) and score_videos.score(
                        m[1][6:], ROOT, a.keep, save, until):
                    did = True
                    break
                continue
            src = os.path.join(LISTS, re.sub("^wide-", "run-", m[1]) + ".json") if m else ""
            if not os.path.exists(src):
                continue
            out = os.path.join(RESULTS, m[1])
            done = out + (".json" if m[1].startswith("passages") else "/DONE.txt")
            if os.path.exists(done):
                continue
            did = True
            if m[1].startswith("passages"):
                os.makedirs(RESULTS, exist_ok=True)
                run_passages(src, done, a.keep)
            else:
                stop = run_list(exe, src, out, int(m[2] or a.per_page), a.pause, a.keep, off, save,
                                m[1].startswith(("wide-", "trial-")), until, m[1].startswith("trial-"))
                if stop == TIME_UP:
                    save(m[1] + ": time is up")
                    return 0
                if stop:
                    save(m[1] + ": stopped, YouTube refused")
                    print("STOPPED: YouTube refused. Not trying again.")
                    return 3
                with open(done, "w") as f:
                    f.write("done " + time.strftime("%Y-%m-%d %H:%M") + "\n")
            save(m[1] + ": done")
            break
        if not did:
            time.sleep(600)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--in", dest="src")
    ap.add_argument("--out")
    ap.add_argument("--keep", default="")
    ap.add_argument("--queue", action="store_true")
    ap.add_argument("--until", default="")
    ap.add_argument("--per-page", type=int, default=8)
    ap.add_argument("--pause", type=float, default=4)
    a = ap.parse_args()
    exe = [sys.executable, a.exe] if a.exe.endswith(".py") else [a.exe]
    if a.keep:
        a.keep = os.path.abspath(a.keep)
        if (a.keep + os.sep).lower().startswith((ROOT + os.sep).lower()):
            ap.error("--keep must be outside the repository")
        os.makedirs(a.keep, exist_ok=True)
    if a.queue:
        if not (a.keep and a.until):
            ap.error("--queue needs --keep and --until")
        return queue(exe, a)
    if not (a.src and a.out):
        ap.error("--in and --out are needed")
    return 3 if run_list(exe, a.src, a.out, a.per_page, a.pause, a.keep) else 0


if __name__ == "__main__":
    sys.exit(main())
