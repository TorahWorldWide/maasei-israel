#!/usr/bin/env python3
"""ytt: a free YouTube transcript tool with a store, so that no transcript is downloaded twice.
Standard library only. Calls yt-dlp (one program file). Downloads no video and no sound, uses no sign-in and no cookies.

  python ytt.py get LINK [LINK ...]      transcripts of these videos (a playlist or channel link works too, with -n)
  python ytt.py topic "WORDS" -n 10      searches YouTube and keeps transcripts of 10 videos about the topic
  python ytt.py find "WORDS"             looks inside every transcript in the store, asks YouTube nothing
  python ytt.py list --by views          what the store knows, sorted by views, date or time added
  python ytt.py status                   how much is stored, what is still waiting, whether YouTube is resting
  python ytt.py run                      works through what is waiting
  python ytt.py import FOLDER ...        takes in transcripts that the Maasei Israel job kept, asks YouTube nothing
  python ytt.py pause --until "2026-12-30 22:15"  /  resume
  python ytt.py update                   updates yt-dlp from its own official releases

What is in the store is answered at once. The rest is asked for one video at a time, never faster than one a minute and at most 500
in 24 hours, whichever program asks: all calls share one lock. A call works for --wait seconds and leaves the rest to the background.
When YouTube refuses, nothing is asked again for 24 hours, and for 72 if it refuses again. There is no command that skips this.
Three videos in a row without any player details count as a refusal too, because YouTube sometimes holds captions back
without saying so. Such videos are never noted as "no captions".
"""
import argparse, bisect, contextlib, glob, html, json, os, re, sqlite3, subprocess, sys, tempfile, time, unicodedata, zlib

WIN = os.name == "nt"
HOME = os.environ.get("YTT_HOME") or os.path.join(os.path.expanduser("~"), "youtube-transcripts-store")
DAILY = int(os.environ.get("YTT_DAILY", 500))         # videos asked for in any 24 hours
SPACING = float(os.environ.get("YTT_SPACING", 60))   # seconds from the start of one video to the start of the next
PAUSE = float(os.environ.get("YTT_PAUSE", 4))        # and at least this long after the last answer
BASE = ["--ignore-config", "--no-progress", "--no-cache-dir", "--sleep-requests", os.environ.get("YTT_SLEEP", "2"),
        "--retries", "2", "--socket-timeout", "30"]
REFUSED = re.compile(r"HTTP Error 429|Too Many Requests|not a bot|rate-limited by YouTube|try again later|captcha challenge", re.I)
OFFLINE = re.compile(r"Failed to resolve|getaddrinfo|Name or service not known|Network is unreachable|No route to host", re.I)
GONE = re.compile(r"video (is )?(unavailable|not available|private|removed)|private video|been removed|confirm your age|"
                  r"members[- ]only|not made this video available|account .*terminated|live event will begin|Premieres in", re.I)
ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
EXTRA = ("like_count", "comment_count", "channel_follower_count", "channel_is_verified", "playable_in_embed")
RETRY_DAYS, SEARCH_DAYS, TRIES, FAILS, BLANKS = 30, 7, 3, 5, 3
LONG = 25000                                         # characters of one transcript that are printed
HOLD = 0x08000000 if WIN else 0                      # CREATE_NO_WINDOW


class Stop(Exception):
    """Nothing more may be asked now. The words say why."""


class Offline(Stop):
    """Passes by itself: the request stays open."""


# ---------- the store

def db():
    os.makedirs(HOME, exist_ok=True)
    c = sqlite3.connect(os.path.join(HOME, "transcripts.db"), timeout=60, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    # status: ok (transcript kept), none (no captions), gone (private, removed ...), error (tried, failed), seen (search result only)
    c.execute("""CREATE TABLE IF NOT EXISTS videos(id TEXT PRIMARY KEY, status TEXT NOT NULL, title TEXT, channel TEXT,
        channel_url TEXT, seconds INT, views INT, date TEXT, description TEXT, extra TEXT, note TEXT, tries INT DEFAULT 0,
        kind TEXT, language TEXT, words INT, at REAL, lines BLOB)""")
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(n INTEGER PRIMARY KEY, name TEXT, source TEXT, want INT, by_views INT,
        min_seconds INT, ids TEXT, state TEXT, at REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    return c


def meta(c, k, v=None):
    if v is not None:
        c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, json.dumps(v)))
        return v
    r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else None


def save(c, vid, status, lines=None, **new):
    """Never puts a weaker answer over a kept transcript, and never empties a detail that is known."""
    old = c.execute("SELECT status FROM videos WHERE id=?", (vid,)).fetchone()
    keep = old and (old[0] == "ok" and status != "ok" or status == "seen")
    new = {k: v for k, v in new.items() if v not in (None, "")}
    if lines is not None:
        new.update(lines=zlib.compress(json.dumps(lines, ensure_ascii=False).encode("utf-8")),
                   words=sum(len(x[1].split()) for x in lines))
    if not keep:
        new["status"] = status
        if status != "seen":
            new.setdefault("at", time.time())
    elif old[0] == "ok":
        new = {k: v for k, v in new.items() if k in ("title", "channel", "channel_url", "seconds", "views", "date", "description", "extra")}
    if not old:
        c.execute("INSERT OR IGNORE INTO videos(id,status) VALUES(?,?)", (vid, status))
    if new:
        c.execute(f"UPDATE videos SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), vid))


def video(c, vid):
    return c.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()


def settled(r):
    """True when there is no reason to ask YouTube about this video again now."""
    if r is None or r["status"] == "seen":
        return False
    age = time.time() - (r["at"] or 0)
    if r["status"] == "error" and (r["tries"] or 0) < TRIES:
        return age < 3600                                         # not three times in one minute
    return r["status"] == "ok" or age < RETRY_DAYS * 86400


def lines_of(r):
    return json.loads(zlib.decompress(r["lines"]).decode("utf-8")) if r["lines"] else []


# ---------- the gate: one question to YouTube at a time, from any program on this computer

@contextlib.contextmanager
def locked(name, wait=0.0):
    """Holds a lock file. The system frees it when a program dies, so it can't stay stuck. Yields False when it stays busy."""
    f, end, ok = open(os.path.join(HOME, name), "a+"), time.time() + wait, False
    try:
        while not ok:
            try:
                if WIN:
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                ok = True
            except OSError:
                if time.time() >= end:
                    break
                time.sleep(.3)
        yield ok
    finally:
        if ok and WIN:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        f.close()


def closed(c):
    s = meta(c, "stop") or {}
    return s if s.get("until", 0) > time.time() else None


def check(c):
    s = closed(c)
    if s:
        raise Stop(f"{s['why']}. Nothing is asked of YouTube until {when(s['until'])}.")


def refuse(c, words):
    n = ((meta(c, "stop") or {}).get("refusals") or 0) + 1
    m = REFUSED.search(words)
    words = words[words.rfind("\n", 0, m.start()) + 1:m.end()] if m else words
    hours = 24 if n == 1 else 72
    meta(c, "stop", {"until": time.time() + hours * 3600, "why": "YouTube refused (" + " ".join(words.split()) + ")", "refusals": n})
    meta(c, "blank", [])


def when(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


def program():
    here = [os.environ.get("YTT_EXE"), os.path.join(HOME, "yt-dlp.exe"), os.path.join(HOME, "yt-dlp")]
    for p in here:
        if p and os.path.exists(p):
            return [sys.executable, p] if p.endswith(".py") else [p]
    raise Stop("yt-dlp was not found. Put yt-dlp.exe in " + HOME)


def call(args, timeout=180):
    try:
        p = subprocess.run(program() + BASE + args, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout, creationflags=HOLD)
    except subprocess.TimeoutExpired:
        return "", "timeout"
    err = p.stderr.decode("utf-8", "replace").strip()
    if REFUSED.search(err):
        raise PermissionError(err)
    if OFFLINE.search(err):
        raise Offline("No internet connection.")
    return p.stdout.decode("utf-8", "replace"), err


def ask(c, fn, *args, wait=0.0, polite=0.0):
    """Runs fn with the gate held, after the needed rest. Returns None when its turn doesn't come within wait seconds.
    The rest is waited out with the gate open, and background work (polite) waits longer, so that somebody's direct question goes first."""
    end = time.time() + wait
    while True:
        with locked("gate.lock", max(0, end - time.time())) as mine:
            if not mine:
                return None
            check(c)
            rest = min(SPACING + PAUSE, (meta(c, "next") or 0) - time.time())
            if rest <= 0:
                return held(c, fn, *args)
        if time.time() + rest + polite > end:
            return None
        time.sleep(rest + polite)


def held(c, fn, *args):
    t0 = time.time()
    try:
        out = fn(c, *args)
    except PermissionError as e:
        refuse(c, str(e))
        check(c)
    finally:
        meta(c, "next", max(t0 + SPACING, time.time() + PAUSE))
    if out == "open":                                         # a search still works when videos are refused, so only a video counts
        meta(c, "blank", [])
        if (meta(c, "stop") or {}).get("refusals"):
            meta(c, "stop", {})
    return out or True


# ---------- reading YouTube

def as_json(text):
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else None
    except ValueError:
        return None


def last(err):
    rows = [x for x in err.splitlines() if x.startswith("ERROR")] or err.splitlines()
    return rows[-1][:300] if rows else ""


def pick_lang(info):
    """The spoken language's captions: written ones first, then YouTube's automatic ones. Never a machine translation."""
    short = lambda k: {"iw": "he"}.get(k.split("-")[0], k.split("-")[0])
    subs = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto, lang = info.get("automatic_captions") or {}, short(info.get("language") or "")
    same = [k for k in subs if lang and short(k) == lang]
    if same:
        return same[0], "written"
    orig = sorted((k for k in auto if k.endswith("-orig")), key=lambda k: short(k) != lang)
    if orig:
        return orig[0], "automatic"
    if subs:
        return sorted(subs, key=lambda k: (short(k) not in ("en", "he"), k))[0], "written"
    return (lang, "automatic") if lang and lang in auto else (None, "")


def vtt_lines(text):
    out, t = [], ""
    for raw in text.splitlines():
        m = re.match(r"(?:(\d+):)?(\d\d):(\d\d)\.\d+ -->", raw)
        if m:
            t = f"{int(m[1] or 0):02d}:{m[2]}:{m[3]}"
            continue
        s = " ".join(html.unescape(re.sub(r"<[^>]+>", "", raw)).split())
        if t and s and not (out and out[-1][1] == s):
            out.append((t, s))
    return out


def fetch(c, vid):
    """One video: its details, then its captions. Says "open" when YouTube gave the player's details, as it does for any visitor."""
    day = c.execute("SELECT count(*) FROM videos WHERE status<>'seen' AND at>?", (time.time() - 86400,)).fetchone()[0]
    if day >= DAILY:
        raise Offline(f"{day} videos were asked for in the last 24 hours, and {DAILY} is the most.")
    before = (video(c, vid) or {"tries": 0})["tries"] or 0
    tries = before + 1
    out, err = call(["--no-playlist", "--skip-download", "--ignore-no-formats-error", "-J", "https://www.youtube.com/watch?v=" + vid])
    info = as_json(out)
    if info is None:
        save(c, vid, "gone" if GONE.search(err) else "error", note=last(err) or "no answer", tries=tries)
        return
    known = dict(title=info.get("title"), channel=info.get("channel"), channel_url=info.get("channel_url"), seconds=info.get("duration"),
                 views=info.get("view_count"), date=info.get("upload_date"), description=(info.get("description") or "")[:5000],
                 extra=json.dumps({k: info.get(k) for k in EXTRA}), tries=tries)
    lang, kind = pick_lang(info)
    if not lang:
        why = GONE.search(err)
        if why:
            save(c, vid, "gone", note=last(err), **known)
            return
        if info.get("playable_in_embed") is not None:             # part of every full answer
            save(c, vid, "none", note="no captions", **known)
            return "open"
        if info.get("duration") is not None:
            save(c, vid, "error", note="YouTube gave only part of the details", **known)
            return
        save(c, vid, "error", note="YouTube gave no player details", **{**known, "tries": before})
        blank = list(dict.fromkeys((meta(c, "blank") or []) + [vid]))
        meta(c, "blank", blank)
        if len(blank) >= BLANKS or (meta(c, "stop") or {}).get("refusals"):
            raise PermissionError(f"no player details for {len(blank)} videos in a row. " + last(err))
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        base = os.path.join(tmp, "v")
        with open(base + ".info.json", "w", encoding="utf-8") as f:
            json.dump(info, f)
        try:
            _, err = call(["--load-info-json", base + ".info.json", "--skip-download", "--ignore-no-formats-error", "--write-subs",
                           "--write-auto-subs", "--sub-langs", "^" + re.escape(lang) + "$", "--sub-format", "vtt",
                           "--sleep-subtitles", os.environ.get("YTT_SLEEP", "3"), "-o", base + ".%(ext)s"])
        except Exception:
            save(c, vid, "seen", **known)
            raise
        got = glob.glob(glob.escape(tmp) + "/*.vtt")
        lines = vtt_lines(open(got[0], encoding="utf-8", errors="replace").read()) if got else []
    if lines:
        save(c, vid, "ok", lines, kind=kind, language=lang.removesuffix("-orig"), note="", **known)
        return "open"
    else:
        save(c, vid, "error", note="captions listed, not received: " + last(err), **known)


def search(c, n):
    """Fills a job's list of videos. The answer to a search already holds title, channel, length and views, so all of it is kept."""
    j = c.execute("SELECT * FROM jobs WHERE n=?", (n,)).fetchone()
    many = min(100, max(20, j["want"] * 3))
    link = j["source"] if j["source"].startswith("http") else f"ytsearch{many}:{j['source']}"
    out, err = call(["--flat-playlist", "--playlist-end", str(many), "--extractor-args", "youtubetab:approximate_date", "-J", link])
    rows, stack = [], [as_json(out) or {}]
    while stack:                                                  # a channel's answer can hold lists inside a list
        d = stack.pop(0)
        if d.get("entries") is not None:
            stack = [x for x in d["entries"] if x] + stack
        elif ID.match(str(d.get("id", ""))):
            rows.append(d)
    if not rows:
        raise Stop("The search brought nothing. " + last(err))
    for r in rows:
        ts = r.get("timestamp")
        save(c, r["id"], "seen", title=r.get("title"), channel=r.get("channel") or r.get("uploader"), channel_url=r.get("channel_url"),
             seconds=r.get("duration"), views=r.get("view_count"),
             date=time.strftime("%Y%m%d", time.gmtime(ts)) if ts and not (video(c, r["id"]) or {"date": 0})["date"] else None)
    good = [r for r in rows if r.get("live_status") not in ("is_live", "is_upcoming") and (r.get("duration") or 1e9) >= j["min_seconds"]]
    if j["by_views"]:
        good.sort(key=lambda r: -(r.get("view_count") or 0))
    c.execute("UPDATE jobs SET ids=? WHERE n=?", (json.dumps(list(dict.fromkeys(r["id"] for r in good))), n))


# ---------- jobs: what somebody asked for and is not finished

def add_job(c, name, source="", want=0, ids=None, by_views=False, min_seconds=0, fresh=False):
    if source and not fresh:
        r = c.execute("SELECT * FROM jobs WHERE source=? AND want=? AND by_views=? AND min_seconds=? AND at>? ORDER BY n DESC",
                      (source, want, by_views, min_seconds, time.time() - SEARCH_DAYS * 86400)).fetchone()
        if r:
            c.execute("UPDATE jobs SET state='open' WHERE n=?", (r["n"],))
            return r["n"]
    if ids:                                                       # the same links asked for again while they still wait
        r = c.execute("SELECT n FROM jobs WHERE ids=? AND source='' AND state='open'", (json.dumps(ids),)).fetchone()
        if r:
            return r["n"]
    return c.execute("INSERT INTO jobs(name,source,want,by_views,min_seconds,ids,state,at) VALUES(?,?,?,?,?,?,'open',?)",
                     (name, source, want or len(ids), by_views, min_seconds, json.dumps(ids) if ids else None, time.time())).lastrowid


def progress(c, n):
    """(videos with a transcript, the next video to ask for or None, whether a search is still needed)"""
    j = c.execute("SELECT * FROM jobs WHERE n=?", (n,)).fetchone()
    if j["ids"] is None:
        return [], None, True
    have, nxt = [], None
    for vid in json.loads(j["ids"]):
        if len(have) >= j["want"]:
            break
        r = c.execute("SELECT status,tries,at FROM videos WHERE id=?", (vid,)).fetchone()
        if r and r["status"] == "ok":
            have.append(vid)
        elif nxt is None and not settled(r):
            nxt = vid
            break
    return have, nxt, False


def work(c, end, only=None, say=print, patient=False, polite=0.0):
    """Works through open jobs until the time given. Returns how many are still open. patient: waits out a rest or a lost connection."""
    fails = 0
    while True:
        todo = [only] if only else [r[0] for r in c.execute("SELECT n FROM jobs WHERE state='open' ORDER BY n")]
        n = vid = None
        for n in todo:
            have, vid, need = progress(c, n)
            if need or vid:
                break
            c.execute("UPDATE jobs SET state='done' WHERE n=?", (n,))
            n = None
        if n is None:
            return 0
        left = end - time.time()
        if left <= 0:
            return len(todo)
        try:
            if not (ask(c, once, n, vid, wait=max(1, left), polite=polite)):
                return len(todo)
        except Stop as e:
            s = closed(c)
            rest = s["until"] - time.time() + 1 if s else 120 if isinstance(e, Offline) else 0
            if patient and rest and time.time() + rest < end:
                say(f"{when(time.time())} {e} Waiting.")
                time.sleep(rest)
                continue
            if not s and not isinstance(e, Offline):
                c.execute("UPDATE jobs SET state='failed' WHERE n=?", (n,))
            raise
        if vid:
            r = video(c, vid)
            fails = fails + 1 if r["status"] == "error" else 0
            say(f"{when(time.time())} {r['status']:5} {vid} {r['title'] or ''}" + (f" ({r['note']})" if r["status"] != "ok" else ""))
            if fails >= FAILS:
                raise Stop(f"{FAILS} videos in a row failed ({r['note']}). YouTube may have changed: run 'update', then try again.")


def once(c, n, vid):
    """Looks again after the wait for the gate: another program may have brought it meanwhile."""
    have, now, need = progress(c, n)
    if need:
        search(c, n)
    elif vid and not settled(video(c, vid)):
        return fetch(c, vid)


def background():
    log = open(os.path.join(HOME, "run.log"), "a", encoding="utf-8")
    cmd = [sys.executable, os.path.abspath(__file__), "run", "--quiet"]
    if not WIN:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        return
    for extra in (0x01000000, 0):                                 # out of the caller's job object, where Windows allows it
        with contextlib.suppress(OSError):
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=HOLD | 0x200 | extra)
            return


# ---------- answers

def link(vid, t=""):
    s = sum(int(x) * m for x, m in zip(t.split(":"), (3600, 60, 1))) if t else 0
    return f"https://www.youtube.com/watch?v={vid}" + (f"&t={s}s" if s else "")


def paragraphs(lines, most=70, times=True):
    out, buf, t0 = [], [], ""
    for t, x in lines:
        t0 = t0 or t
        buf += x.split()
        if len(buf) >= most:
            out.append((f"[{t0}] " if times else "") + " ".join(buf))
            buf, t0 = [], ""
    return out + ([(f"[{t0}] " if times else "") + " ".join(buf)] if buf else [])


def as_text(r, times=True):
    head = [f"# {r['title'] or r['id']}", f"{r['channel'] or 'unknown channel'} | {day(r['date'])} | {r['views'] or '?'} views | "
            f"{length(r['seconds'])} | {r['kind']} captions, {r['language']} | {link(r['id'])}", ""]
    return "\n".join(head + paragraphs(lines_of(r), times=times)) + "\n"


def as_dict(r):
    """The same keys as the kept files of the Maasei Israel job, and more."""
    return {"id": r["id"], "title": r["title"], "channel": r["channel"], "captions": r["kind"], "language": r["language"], "lines": lines_of(r),
            "channel_url": r["channel_url"], "seconds": r["seconds"], "view_count": r["views"], "date": r["date"],
            "description": r["description"], **json.loads(r["extra"] or "{}")}


def day(d):
    return f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else "date unknown"


def length(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}" if s else "?"


def table(rows):
    for r in rows:
        print(f"{r['id']} | {r['status']:5} | {r['views'] if r['views'] is not None else '?':>11} views | {day(r['date'])} | "
              f"{length(r['seconds']):>7} | {r['title'] or ''} | {r['channel'] or ''}"
              + (f" | {r['note']}" if r["status"] in ("none", "gone", "error") and r["note"] else ""))


def deliver(c, a, job, single=False):
    """Works on the job for the time given, then shows what there is."""
    why = ""
    try:
        work(c, time.time() + a.wait, only=job, say=lambda x: print(x, file=sys.stderr, flush=True))
    except Stop as e:
        why = str(e)
    have, nxt, need = progress(c, job)
    j = c.execute("SELECT * FROM jobs WHERE n=?", (job,)).fetchone()
    asked = json.loads(j["ids"] or "[]")
    rows = [video(c, v) for v in (have if j["source"] else asked)]
    rows = [r for r in rows if r]
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    for r in rows:
        if r["status"] != "ok":
            continue
        if a.out:
            with open(os.path.join(a.out, r["id"] + (".json" if a.json else ".txt")), "w", encoding="utf-8") as f:
                f.write(json.dumps(as_dict(r), ensure_ascii=False) if a.json else as_text(r, not a.plain))
        elif a.json:
            print(json.dumps(as_dict(r), ensure_ascii=False))
        elif single or a.print:
            text = as_text(r, not a.plain)
            if len(text) > LONG and not a.print:                   # an agent's terminal cuts long answers
                path = os.path.join(HOME, "texts", r["id"] + ".txt")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                text = text[:1500] + f"\n...\nThe whole transcript ({r['words']:,} words) is in {path}"
            print(text)
    if a.json and not a.out:
        sys.stdout = sys.stderr
    if not (single and rows and rows[0]["status"] == "ok") or a.out:
        table(rows)
        print(f"{len(have)} of {j['want']} transcripts are here." + (f" Files in {os.path.abspath(a.out)}" if a.out else ""))
        if not nxt and not need and len(have) < j["want"]:
            print("The others have no captions, can't be opened, failed (asked again after an hour), or the search held no more videos.")
    if (nxt or need) and j["state"] == "open":
        if why:
            print("Waiting: " + why + " The request is saved.")
        else:
            background()
            print("The rest goes on in the background. Run the same command again for the full answer; 'status' shows how far it is.")
        return 4
    if why:
        print(why)
        return 3
    if c.execute("SELECT 1 FROM jobs WHERE state='open'").fetchone():    # left from an earlier pause or a lost connection
        background()
    return 0 if have else 1


def video_id(x):
    m = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/|/embed/|/v/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", x)
    return m[1] if m else x if ID.match(x) else None


def cmd_get(c, a):
    asked = list(a.links)
    if a.file:
        with open(a.file, encoding="utf-8-sig") as f:
            asked += [x.split()[0] for x in f if x.strip() and not x.startswith("#")]
    ids, lists = [], []
    for x in asked:
        if video_id(x):
            ids.append(video_id(x))
        elif re.match(r"https?://(www\.|m\.)?youtube\.com/(playlist\?|@|channel/|c/|user/)", x):
            x = re.sub(r"^https?://(www\.|m\.)?", "https://www.", x)
            lists.append(x.rstrip("/") + "/videos" if re.match(r"https://www\.youtube\.com/(@[^/?]+|(channel|c|user)/[^/?]+)/?$", x) else x)
        else:
            print("Not a YouTube link: " + x)
    ids, code = list(dict.fromkeys(ids)), 0 if ids or lists else 2
    if a.again:
        c.executemany("UPDATE videos SET status='seen',tries=0 WHERE id=? AND status<>'ok'", [(i,) for i in ids])
    if ids:
        code = deliver(c, a, add_job(c, f"{len(ids)} links", ids=ids), single=len(ids) == 1 and not lists)
    for x in lists:
        code = max(code, deliver(c, a, add_job(c, x, source=x, want=a.n, fresh=a.fresh)))
    return code


def cmd_topic(c, a):
    q = " ".join(a.words)
    return deliver(c, a, add_job(c, q, source=q, want=a.n, by_views=a.by == "views", min_seconds=int(a.min_minutes * 60), fresh=a.fresh))


def fold(x):
    if x.isascii():
        return x.lower()
    return "".join(k for k in unicodedata.normalize("NFD", x) if not unicodedata.combining(k)).casefold()


def cmd_find(c, a):
    """Every term has to be in the video's transcript. Hebrew terms are found with a prefix too; Latin ones start a word."""
    pats = [re.compile(re.escape(t) if not t.isascii() else r"(?<!\w)" + re.escape(t)) for t in (" ".join(fold(w).split()) for w in a.words)]
    hits, seen = [], 0
    for r in c.execute("SELECT * FROM videos WHERE status='ok'"):
        seen += 1
        lines = lines_of(r)
        parts = [x for _, x in lines]
        text = fold(" ".join(parts))
        if not all(p.search(text) for p in pats):
            continue
        parts = [fold(x) for x in parts]                          # letters can change in number, so places are counted in folded lines
        starts, text = [0], " ".join(parts)
        for x in parts[:-1]:
            starts.append(starts[-1] + len(x) + 1)
        found = [[m.start() for m in p.finditer(text)] for p in pats]
        if all(found):                                            # always so, but for rare letters that join across lines
            hits.append((sum(map(len, found)), r, lines, [bisect.bisect_right(starts, s) - 1 for s in found[0]]))
    hits.sort(key=lambda h: (-h[0], -(h[1]["views"] or 0)))
    print(f"In {len(hits)} of {seen} stored transcripts.")
    for count, r, lines, at in hits[:a.n]:
        print(f"\n{r['title']} | {r['channel']} | {day(r['date'])} | {count} times | {link(r['id'])}")
        shown = -9
        for i in [i for k, i in enumerate(at) if k == 0 or i - at[k - 1] > 3][:a.each]:
            if i - shown > 3:
                print(f"  [{lines[i][0]}] " + " ".join(x for _, x in lines[max(0, i - 1):i + 3])[:300] + "  " + link(r["id"], lines[i][0]))
                shown = i
    return 0 if hits else 1


def cmd_list(c, a):
    order = {"views": "views DESC", "date": "date DESC", "added": "at DESC"}[a.by]
    want = "" if a.all else "WHERE status='ok'"
    table(c.execute(f"SELECT * FROM videos {want} ORDER BY {order} LIMIT ?", (a.n,)))
    return 0


def cmd_status(c, a):
    count = dict(c.execute("SELECT status,count(*) FROM videos GROUP BY status").fetchall())
    print(f"Transcripts in the store: {count.get('ok', 0)} ({(c.execute('SELECT sum(words) FROM videos').fetchone()[0] or 0):,} words)")
    print(f"No captions: {count.get('none', 0)}. Can't be opened: {count.get('gone', 0)}. Failed: {count.get('error', 0)}. Only seen in searches: {count.get('seen', 0)}.")
    for j in c.execute("SELECT * FROM jobs WHERE state IN ('open','failed') ORDER BY n"):
        print(f"{'Waiting' if j['state'] == 'open' else 'Failed'}: {j['name']}: {len(progress(c, j['n'])[0])} of {j['want']}")
    s = closed(c)
    print(f"YouTube: {s['why']}, until {when(s['until'])}" if s else "YouTube: open")
    with locked("run.lock") as free:
        print("Background work: " + ("not running" if free else "running"))
    try:
        exe = program()
        out = subprocess.run(exe + ["--version"], capture_output=True, text=True, timeout=60, creationflags=HOLD).stdout.strip()
        print("yt-dlp: " + out + " at " + exe[-1])
    except (Stop, OSError, subprocess.TimeoutExpired) as e:
        print(e)
    print("Store: " + HOME)
    return 0


def cmd_run(c, a):
    end = time.mktime(time.strptime(a.until, "%Y-%m-%d %H:%M")) if a.until else time.time() + 12 * 3600
    with locked("run.lock", 3) as mine:
        if not mine:
            print("Already running.")
            return 0
        try:
            left = work(c, end, polite=min(3, SPACING / 5), patient=not a.quiet or bool(a.until), say=lambda x: print(x, flush=True))
        except Stop as e:
            print(when(time.time()), e, flush=True)
            return 3
    print(f"{when(time.time())} done, {left} requests still waiting.", flush=True)
    return 0


def cmd_import(c, a):
    """Kept files (ID.json with lines) and result pages (a list of videos). Files stay where they are. Can be run again at any time."""
    new = same = bad = 0
    c.execute("BEGIN IMMEDIATE")
    for folder in a.folders:
        for path in glob.iglob(os.path.join(glob.escape(folder), "**", "*.json"), recursive=True):
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                bad += 1
                continue
            if not isinstance(d, dict):
                continue
            t = os.path.getmtime(path)
            if ID.match(str(d.get("id", ""))) and d.get("lines"):
                old = video(c, d["id"])
                if old and old["status"] == "ok":
                    same += 1
                    continue
                save(c, d["id"], "ok", [(x[0], " ".join(html.unescape(x[1]).split())) for x in d["lines"]], title=d.get("title"),
                     channel=d.get("channel"), kind=d.get("captions"), language=(d.get("language") or "").removesuffix("-orig"), at=t)
                new += 1
            rows = [x for k in ("videos", "list") if isinstance(d.get(k), list) for x in d[k]]
            for v in rows if "slug" in d else []:
                if not isinstance(v, dict) or not ID.match(str(v.get("id", ""))) or "error" in v:
                    continue
                known = dict(title=v.get("title"), channel=v.get("channel"), channel_url=v.get("channel_url"), seconds=v.get("seconds"),
                             views=v.get("view_count", v.get("views")), date=v.get("date"), description=v.get("description"))
                if "captions" in v:
                    known["extra"] = json.dumps({**{k: v.get(k) for k in EXTRA[:3]}, "channel_is_verified": v.get("verified"),
                                                 "playable_in_embed": v.get("embeddable")})
                # the old job hid yt-dlp's warnings: without player details its "none" says nothing about the video
                if v.get("captions") == "none" and v.get("embeddable") is not None:
                    save(c, v["id"], "none", note="no captions", at=t, **known)
                else:
                    save(c, v["id"], "seen", **known)
    c.execute("COMMIT")
    print(f"{new} transcripts taken in, {same} were already here" + (f", {bad} files could not be read (run this again later)" if bad else "") + ".")
    return cmd_status(c, a)


def cmd_pause(c, a):
    s = meta(c, "stop") or {}
    until = time.mktime(time.strptime(a.until, "%Y-%m-%d %H:%M"))
    if closed(c) and s["until"] > until:
        until = s["until"]
    meta(c, "stop", {"until": until, "why": s["why"] if closed(c) and s.get("refusals") else "Paused by hand", "refusals": s.get("refusals", 0)})
    print("Nothing is asked of YouTube until " + when(until))
    return 0


def cmd_resume(c, a):
    s = closed(c)
    if s and s.get("refusals"):
        print(f"YouTube refused, so this waits until {when(s['until'])}.")
        return 3
    meta(c, "stop", {"refusals": (meta(c, "stop") or {}).get("refusals", 0)})
    print("Open.")
    return 0


def cmd_update(c, a):
    """yt-dlp's own updater: it takes the file from the project's releases on GitHub and checks its SHA-256."""
    with locked("gate.lock", 120) as mine:
        if not mine:
            print("Busy. Try again in a few minutes.")
            return 3
        return subprocess.run(program() + ["--ignore-config", "-U"], creationflags=HOLD).returncode


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g, t, f, l = (sub.add_parser(x) for x in ("get", "topic", "find", "list"))
    g.add_argument("links", nargs="*")
    g.add_argument("--file", help="a text file with one link in each line")
    g.add_argument("--again", action="store_true", help="ask again about videos that had no captions or failed")
    t.add_argument("words", nargs="+")
    t.add_argument("--by", choices=("relevance", "views"), default="relevance")
    t.add_argument("--min-minutes", type=float, default=0)
    for p in (g, t):
        p.add_argument("-n", type=int, default=10, help="how many transcripts (topic, playlist, channel)")
        p.add_argument("--fresh", action="store_true", help="search again, though the same search was made in the last 7 days")
        p.add_argument("--wait", type=float, default=60, help="seconds to work before the rest moves to the background")
        p.add_argument("--print", action="store_true", help="print the text of every transcript, not only of a single one")
        p.add_argument("--plain", action="store_true", help="text without times")
        p.add_argument("--json", action="store_true")
        p.add_argument("--out", help="write one file for each video into this folder")
    f.add_argument("words", nargs="+", help="each argument is a word or a phrase; all of them have to appear")
    f.add_argument("-n", type=int, default=10)
    f.add_argument("--each", type=int, default=3, help="places shown for each video")
    l.add_argument("--by", choices=("views", "date", "added"), default="added")
    l.add_argument("--all", action="store_true", help="also videos without a transcript here")
    l.add_argument("-n", type=int, default=50)
    r = sub.add_parser("run")
    r.add_argument("--until", default="")
    r.add_argument("--quiet", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("import").add_argument("folders", nargs="+")
    sub.add_parser("pause").add_argument("--until", required=True, help='"2026-12-30 22:15"')
    for x in ("status", "resume", "update"):
        sub.add_parser(x)
    a, more = ap.parse_known_args()
    if a.cmd == "get":                                            # a video id can start with a dash
        a.links += [x for x in more if ID.match(x)]
        more = [x for x in more if not ID.match(x)]
    if more:
        ap.error("unknown: " + " ".join(more))
    c = db()
    try:
        return globals()["cmd_" + a.cmd](c, a)
    except Stop as e:
        print(e)
        return 3
    except BrokenPipeError:                                       # the reader, such as "head", had enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    sys.exit(main())
