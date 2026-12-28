"""Maasei Israel: the measured trial's scoring step, started by a "score-NAME" line in captions/QUEUE-2.txt.
Sends the transcripts of trial-NAME, a group at a time, to the claude program that is already on this computer
(claude -p, no tools, no settings, no saved session) with the rules in captions/SCORING.md, and keeps its points. Then the free points are shared out of a pool, by
captions/POOL.md, from the notes on all the videos together.
Asks YouTube nothing. Whole transcripts and prompts stay in --keep. The repository gets points, short reasons in
the scorer's own words, times and token counts. Finished groups are not asked again after a restart.
"""
import glob, json, os, re, shutil, subprocess, sys, time

GROUPS = ((0, 15), (15, 20), (20, 30), (30, 50), (50, 75), (75, 100))   # so 15, 20, 30 and 100 can be compared
AGAIN = ((0, 15), (15, 30))
RUNS = (("first", "opus", GROUPS), ("second", "opus", AGAIN), ("cheaper", "sonnet", AGAIN))
# after all the transcripts: the free points, shared out of a pool. (scoring, how many videos)
POOL, POOLS = 7, (("first", 15), ("first", 20), ("first", 30), ("first", 100), ("second", 30), ("cheaper", 30))
MOST = 5000          # tokens (estimated) of one transcript; a longer one is shortened to its start and the lines on the deed


def tokens(x):
    plain = sum(c < "\u0250" for c in x)
    return round(plain / 4 + (len(x) - plain) / 1.6)


def transcript(k, terms, most=MOST):
    """The transcript as short timed paragraphs, its full size, and whether it was shortened."""
    out, buf, t0 = [], [], ""
    for t, x in k["lines"]:
        t0 = t0 or t
        buf += x.split()
        if len(buf) >= 70:
            out.append(f"[{t0}] " + " ".join(buf))
            buf, t0 = [], ""
    if buf:
        out.append(f"[{t0}] " + " ".join(buf))
    size = [tokens(p) for p in out]
    if sum(size) <= most:
        return "\n".join(out), sum(size), False
    hit = [any(t.lower() in p.lower() for t in terms) for p in out]
    want, used = set(), 0
    start = [i for i in range(len(out)) if sum(size[:i + 1]) <= most * .4]
    for i in start + [i for i in range(len(out)) if hit[i]] + [i + 1 for i in range(len(out) - 1) if hit[i]]:
        if i not in want and used + size[i] <= most:
            want.add(i)
            used += size[i]
    return "\n".join(out[i] for i in sorted(want)), sum(size), True


def copied(text, words):
    """True when eight words in a row are the transcript's own: such a text is not published."""
    w = re.findall(r"\w+", text.lower())
    return any(" ".join(w[i:i + 8]) in words for i in range(len(w) - 7))


def answer(text, wanted):
    """The scorer's JSON, checked field by field. None when it isn't usable."""
    try:
        rows = json.loads(text[text.index("["):text.rindex("]") + 1])
        out = {}
        for r in rows:
            n = int(r["n"])
            out[n] = {k: bool(r.get(k)) for k in ("about", "tells", "person", "clear", "false_story")}
            out[n].update(mistakes=int(r.get("mistakes") or 0),
                          note=str(r.get("note") or "")[:300], false_why=str(r.get("false_why") or "")[:200],
                          new=[{"t": str(x.get("t"))[:8], "fact": str(x.get("fact"))[:200]} for x in (r.get("new") or [])[:2]])
        return out if set(out) == set(wanted) else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def shared(text, allowed):
    """The pool's points, only when they keep to the pool and to 3 for each video."""
    try:
        rows = json.loads(text[text.index("["):text.rindex("]") + 1])
        out = {int(r["n"]): {"points": int(r["points"]), "why": str(r.get("why") or "")[:200]} for r in rows}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    ok = set(out) <= set(allowed) and all(1 <= x["points"] <= 3 for x in out.values())
    return out if ok and sum(x["points"] for x in out.values()) <= POOL else None


def ask(exe, model, prompt, cwd):
    t0 = time.time()
    try:
        p = subprocess.run(exe + ["-p", "--model", model, "--effort", "medium", "--tools", "", "--strict-mcp-config",
                                  "--setting-sources", "", "--no-session-persistence", "--disable-slash-commands",
                                  "--system-prompt", "You score videos by the rules you are given and answer with JSON only.",
                                  "--output-format", "json"],
                           input=prompt.encode("utf-8"), capture_output=True, timeout=1500, cwd=cwd)
        d = json.loads(p.stdout.decode("utf-8", "replace"))
    except subprocess.TimeoutExpired:
        return None, "no answer in 25 minutes"
    except (OSError, ValueError):
        return None, "the claude program could not be used"
    if d.get("is_error"):
        return None, str(d.get("result"))[:300]
    u = d.get("usage") or {}
    return {"text": str(d.get("result")), "seconds": round(time.time() - t0, 1), "model": list(d.get("modelUsage") or {}),
            "tokens_in": sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
            "tokens_out": u.get("output_tokens")}, ""


def write(path, d):
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(path + ".part", path)


def score(name, root, keep, save, until, exe=None):
    """Returns True when it wrote its DONE file, False when the trial's lists aren't finished yet."""
    lists, results = os.path.join(root, "company-scripts", "captions"), os.path.join(root, "video-captions")
    trial, out, work = (os.path.join(results, "trial-" + name), os.path.join(results, "score-" + name),
                        os.path.join(keep, "score-" + name))
    if not os.path.exists(os.path.join(trial, "DONE.txt")):
        return False
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    exe = exe or ([shutil.which("claude")] if shutil.which("claude") else None)
    facts = json.load(open(os.path.join(lists, "trial-" + name + ".facts.json"), encoding="utf-8"))
    pool_rules = open(os.path.join(lists, "POOL.md"), encoding="utf-8").read()
    rules = open(os.path.join(lists, "SCORING.md"), encoding="utf-8").read()
    asked, why = json.load(open(os.path.join(lists, "trial-" + name + ".json"), encoding="utf-8")), ""
    if not exe:
        why = "no claude program on this computer"
    for slug in asked:
        if why:
            break
        with open(os.path.join(trial, slug + ".json"), encoding="utf-8") as f:
            page = json.load(f)
        vids, texts = [], {}
        for place, v in enumerate(page["videos"], 1):
            path = os.path.join(keep, v["id"] + ".json")
            row = {"place": place, "id": v["id"], "text": False}
            if v.get("kept") and os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    k = json.load(f)
                texts[place], row["tokens_full"], row["shortened"] = transcript(k, asked[slug]["terms"])
                row.update(text=True, tokens_sent=tokens(texts[place]), words=re.findall(r"\w+", " ".join(x for _, x in k["lines"]).lower()))
            vids.append(row)
        info, calls = {v["id"]: v for v in page["videos"]}, []
        for run, model, groups in RUNS:
            for lo, hi in groups:
                part = [v for v in vids[lo:hi] if v["text"]]
                if not part or why:
                    continue
                done = os.path.join(work, f"{slug}.{run}.{lo}-{hi}.json")
                if os.path.exists(done):
                    calls.append(json.load(open(done, encoding="utf-8")))
                    continue
                if time.time() > until:
                    why = "time is up"
                    continue
                prompt = [rules, "THE PAGE", facts[slug]["title"], *("- " + x for x in facts[slug]["facts"]), "", "THE VIDEOS"]
                for v in part:
                    i = info[v["id"]]
                    prompt += ["", f'<video n="{v["place"]}">', f"title: {i.get('title')}", f"channel: {i.get('channel')}",
                               f"published: {i.get('date')}, minutes: {round((i.get('seconds') or 0) / 60)}",
                               "about it: " + (i.get("description") or "")[:300].replace("\n", " "),
                               "transcript" + (" (shortened: the start and the parts on the deed)" if v["shortened"] else "") + ":",
                               texts[v["place"]], "</video>"]
                prompt += ["", "Give the JSON list for the videos " + ", ".join(str(v["place"]) for v in part) + "."]
                for attempt in (1, 2):
                    a, err = ask(exe, model, "\n".join(prompt), work)
                    points = answer(a["text"], [v["place"] for v in part]) if a else None
                    if err or points:
                        break
                if not points:
                    why = err
                    print("no usable answer for", slug, run, lo + 1, hi, flush=True)
                    continue
                for v in part:
                    p, words = points[v["place"]], " ".join(v["words"])
                    for key in ("note", "false_why"):
                        if copied(p[key], words):
                            p[key] = "(left out: the video's own words)"
                    p["new"] = [x for x in p["new"] if not copied(x["fact"], words)]
                call = {"run": run, "from": lo + 1, "to": hi, "videos": len(part), "attempts": attempt,
                        **{k: a[k] for k in ("seconds", "model", "tokens_in", "tokens_out")},
                        "points": {str(n): p for n, p in points.items()}}
                write(done, call)
                calls.append(call)
                print("scored", slug, run, lo + 1, hi, call["seconds"], call["tokens_in"], call["tokens_out"], flush=True)
        pools = []
        for run, most in POOLS:
            model = {x[0]: x[1] for x in RUNS}[run]
            marks = {int(n): p for c in calls if c["run"] == run for n, p in c["points"].items()}
            have = [v for v in vids[:most] if v["text"]]
            if why or not have or any(v["place"] not in marks for v in have):
                continue
            left = [v for v in have if marks[v["place"]]["about"] and not marks[v["place"]]["false_story"]]
            done = os.path.join(work, f"{slug}.pool.{run}.{most}.json")
            if os.path.exists(done):
                pools.append(json.load(open(done, encoding="utf-8")))
                continue
            prompt = [pool_rules, "THE PAGE", facts[slug]["title"], "", "THE VIDEOS"]
            for v in left:
                i, m = info[v["id"]], marks[v["place"]]
                flags = [k for k in ("tells", "person", "clear") if m[k]] + (["official"] if i.get("official_channel") else [])
                prompt.append(f"{v['place']}. {i.get('title')} | {i.get('channel')} | {round((i.get('seconds') or 0) / 60)} min | "
                              f"marks: {', '.join(flags) or 'none'} | mistakes: {m['mistakes']} | note: {m['note'] or '-'}"
                              + "".join(" | new: " + x["fact"] for x in m["new"]))
            given, a = {}, {"seconds": 0, "tokens_in": 0, "tokens_out": 0}
            if left:
                for attempt in (1, 2):
                    a, err = ask(exe, model, "\n".join(prompt), work)
                    given = shared(a["text"], [v["place"] for v in left]) if a else None
                    if err or given is not None:
                        break
                if err:
                    why = err
                    continue
            texts_all = {v["place"]: " ".join(v["words"]) for v in left}
            bad, given = given is None, given or {}
            for n, x in given.items():
                if copied(x["why"], texts_all[n]):
                    x["why"] = "(left out: the video's own words)"
            row = {"run": run, "videos": most, "against_the_rules_twice": bad, **{k: a[k] for k in ("seconds", "tokens_in", "tokens_out")},
                   "given": {str(n): x for n, x in given.items()}}
            write(done, row)
            pools.append(row)
            print("pool", slug, run, most, a["seconds"], a["tokens_in"], a["tokens_out"], flush=True)
        write(os.path.join(out, slug + ".json"), {"pools": pools, "slug": slug, "transcripts": [
            {k: v.get(k) for k in ("place", "id", "text", "tokens_full", "tokens_sent", "shortened")} for v in vids], "calls": calls})
        save(f"score-{name}: {slug}")
    if why:
        print("scoring stopped:", why, flush=True)
    with open(os.path.join(out, "DONE.txt"), "w", encoding="utf-8") as f:
        f.write(("stopped: " + why if why else "done") + " " + time.strftime("%Y-%m-%d %H:%M") + "\n")
    save(f"score-{name}: " + ("stopped" if why else "done"))
    return True
