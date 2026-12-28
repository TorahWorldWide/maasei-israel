#!/usr/bin/env python3
"""Maasei Israel: find YouTube videos for deed pages and read their captions.
Standard library only. Needs yt-dlp.exe (path in --exe). Downloads no video and no sound, uses no
sign-in and no browser cookies. One request at a time, with pauses; stops when YouTube refuses.
The repository is public, so full captions stay on this computer: the results hold only the title,
channel, length, start of the description and short caption lines around the page's key words.

  python video_captions.py --exe PATH --in trial.json --out DIR [--per-page 8]
Input: {slug: {"queries": [..], "ids": [..], "terms": [..]}}   Output: DIR/<slug>.json, DIR/SUMMARY.md
"""
import argparse, json, os, re, subprocess, sys, tempfile, time

BASE = ["--ignore-config", "--no-warnings", "--no-progress", "--no-playlist", "--no-cache-dir",
        "--sleep-requests", "2", "--retries", "2", "--socket-timeout", "30"]
REFUSED = re.compile(r"HTTP Error 429|Too Many Requests|not a bot|Sign in to confirm", re.I)
ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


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


def look(exe, vid, terms, tmp):
    out, err = run(exe, ["--skip-download", "--ignore-no-formats-error", "-J",
                         "https://www.youtube.com/watch?v=" + vid])
    try:
        info = json.loads(out)
        assert isinstance(info, dict)
    except (TypeError, ValueError, AssertionError):
        return {"id": vid, "error": err or "no answer"}
    rec = {"id": vid, "title": info.get("title"), "channel": info.get("channel"),
           "channel_url": info.get("channel_url"), "verified": info.get("channel_is_verified"),
           "seconds": info.get("duration"), "date": info.get("upload_date"),
           "language": info.get("language"), "description": (info.get("description") or "")[:600],
           "embeddable": info.get("playable_in_embed"), "captions": "none"}
    lang, kind = pick_lang(info)
    if not lang:
        return rec
    base = os.path.join(tmp, vid)
    with open(base + ".info.json", "w", encoding="utf-8") as f:
        json.dump(info, f)
    _, err = run(exe, ["--load-info-json", base + ".info.json", "--skip-download", "--ignore-no-formats-error",
                       "--write-subs", "--write-auto-subs", "--sub-langs", "^" + re.escape(lang) + "$",
                       "--sub-format", "vtt", "--sleep-subtitles", "3", "-o", base + ".%(ext)s"])
    got = [f for f in os.listdir(tmp) if f.startswith(vid) and f.endswith(".vtt")]
    if not got:
        rec["captions"] = "listed, not received: " + (err or "no file")
        return rec
    with open(os.path.join(tmp, got[0]), encoding="utf-8", errors="replace") as f:
        lines = vtt_lines(f.read())
    hits, total = extracts(lines, terms)
    rec.update(captions=kind, caption_language=lang, caption_lines=len(lines), term_lines=total,
               opening=" ".join(s for _, s in lines[:6])[:300], extracts=hits)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--per-page", type=int, default=8)
    ap.add_argument("--pause", type=float, default=4)
    a = ap.parse_args()
    exe = [sys.executable, a.exe] if a.exe.endswith(".py") else [a.exe]
    pages = json.load(open(a.src, encoding="utf-8"))
    os.makedirs(a.out, exist_ok=True)
    start, rows, stop = time.time(), [], ""
    for slug, p in pages.items():
        if not re.match(r"^[a-z0-9-]+$", slug):
            continue
        dest = os.path.join(a.out, slug + ".json")
        if os.path.exists(dest):
            continue
        t0, notes, found = time.time(), [], []
        try:
            for q in p.get("queries", [])[:3]:
                ids, err = search(exe, q, 8)
                notes.append({"query": q, "results": len(ids), "error": err})
                found.append(ids)
                time.sleep(a.pause)
            ids = [i for i in p.get("ids", []) if ID.match(i)]
            for k in range(8):
                ids += [r[k] for r in found if k < len(r)]
            ids = list(dict.fromkeys(ids))[:a.per_page]
            vids = []
            for vid in ids:
                with tempfile.TemporaryDirectory() as tmp:
                    vids.append(look(exe, vid, p.get("terms", []), tmp))
                time.sleep(a.pause)
        except Refused as e:
            stop = str(e)
            break
        with open(dest, "w", encoding="utf-8") as f:
            json.dump({"slug": slug, "searches": notes, "videos": vids}, f, ensure_ascii=False, indent=1)
        rows.append((slug, len(vids), sum(1 for v in vids if v.get("caption_lines")), round(time.time() - t0)))
        print(*rows[-1], flush=True)
    with open(os.path.join(a.out, "SUMMARY.md"), "a", encoding="utf-8") as f:
        f.write(f"\n# Run of {time.strftime('%Y-%m-%d %H:%M')}: {len(rows)} pages in {(time.time()-start)/60:.1f} minutes\n")
        if stop:
            f.write("\nSTOPPED: YouTube refused, nothing was retried. " + stop + "\n")
        f.write("\n| page | videos | with captions | seconds |\n|---|---|---|---|\n")
        f.writelines(f"| {s} | {n} | {c} | {t} |\n" for s, n, c, t in rows)
    return 3 if stop else 0


if __name__ == "__main__":
    sys.exit(main())
