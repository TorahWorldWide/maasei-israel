"""Maasei Israel: scores the videos of finished "wide-" pages, beside the captions job.
Sends each page's transcripts (the videos that have a place, up to 20, ten at a time) to the claude program that is already on
this computer (claude -p, no tools, no settings, no saved session) with captions/SCORING-WIDE.md, then shares out the pool of
free points by captions/POOL.md. Asks YouTube nothing, runs no git. Whole transcripts and prompts stay in --keep.
video-captions/score-wide/<slug>.json gets points, short reasons, a caption in our own words, times and token counts.
A page that was scored is not asked again. When the plan's limit is reached it waits half an hour and goes on.
"""
import argparse, json, os, re, shutil, sys, time

import score_videos as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS, RESULTS = os.path.join(ROOT, "company-scripts", "captions"), os.path.join(ROOT, "video-captions")
LIMIT = re.compile(r"limit|overloaded|529|429", re.I)
HE, LATIN = re.compile("[\u0590-\u05ff]"), re.compile("[A-Za-z]")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def extra(text, points, parts):
    """The fields that the trial didn't have. A caption that breaks a rule is left empty, to be written by hand."""
    for r in json.loads(text[text.index("["):text.rindex("]") + 1]):
        p, he, en = points[int(r["n"])], str(r.get("he") or "").strip(), str(r.get("en") or "").strip()
        ok = lambda x, most, bad, need: x if len(x) <= most and not bad.search(x) and need.search(x) and not re.search("[\u2013\u2014]", x) else ""
        p.update(family=r.get("family") is not False, he=ok(he, 130, LATIN, HE), en=ok(en, 150, HE, LATIN),
                 part=r.get("part") if r.get("part") in parts else "")


def same_film(vids, words):
    """Marks a video that says the same as an earlier, more viewed one: the same film uploaded twice."""
    seen = []
    for v in vids:
        w = words[v["id"]]
        mine = {" ".join(w[i:i + 5]) for i in range(0, max(0, len(w) - 4))}
        for other, theirs in seen:
            if mine and theirs and len(mine & theirs) >= .4 * min(len(mine), len(theirs)):
                v["same_as"] = other
                break
        else:
            seen.append((v["id"], mine))


def page(exe, slug, src, facts, keep, work, rules, pool_rules, terms):
    """Returns the page's scores, or the reason why there are none."""
    d, texts, words, vids = load(src), {}, {}, []
    for v in sorted((v for v in d["videos"] if v.get("place") and v.get("embeddable") is not False),
                    key=lambda v: -(v.get("view_count") or 0)):
        path = os.path.join(keep, v["id"] + ".json")
        if os.path.exists(path):
            k = load(path)
            t, full, short = S.transcript(k, terms)
            texts[v["id"]], words[v["id"]] = t, re.findall(r"\w+", " ".join(x for _, x in k["lines"]).lower())
            vids.append({"n": len(vids) + 1, "id": v["id"], "tokens_full": full, "shortened": short, "info": v})
    same_film(vids, words)
    out = {"slug": slug, "list": os.path.basename(os.path.dirname(src)), "places": d.get("places"), "calls": [], "videos": []}
    ask_for = [v for v in vids if not v.get("same_as")]
    about = ["THE PAGE", facts["title"], *("- " + x for x in facts["facts"]), "Parts: " + "; ".join(f"{a}: {b}" for a, b in facts["parts"].items())]
    marks = {}
    for at in range(0, len(ask_for), 10):
        part, done = ask_for[at:at + 10], os.path.join(work, f"{slug}.{at}.json")
        if os.path.exists(done) and set(load(done)["points"]) == {str(v["n"]) for v in part}:
            call = load(done)
        else:
            prompt = [rules, *about, "", "THE VIDEOS"]
            for v in part:
                i = v["info"]
                prompt += ["", f'<video n="{v["n"]}">', f"title: {i.get('title')}", f"channel: {i.get('channel')}",
                           f"published: {i.get('date')}, minutes: {round((i.get('seconds') or 0) / 60)}, language: {i.get('caption_language')}",
                           "about it: " + (i.get("description") or "")[:300].replace("\n", " "),
                           "transcript" + (" (shortened: the start and the parts on the deed)" if v["shortened"] else "") + ":",
                           texts[v["id"]], "</video>"]
            prompt += ["", "Give the JSON list for the videos " + ", ".join(str(v["n"]) for v in part) + "."]
            for _ in (1, 2):
                a, err = S.ask(exe, "opus", "\n".join(prompt), work)
                points = S.answer(a["text"], [v["n"] for v in part]) if a else None
                if points:
                    extra(a["text"], points, facts["parts"])
                if err or points:
                    break
            if not points:
                return None, err or "no usable answer"
            for v in part:
                p, w = points[v["n"]], " ".join(words[v["id"]])
                for key in ("note", "false_why", "he", "en"):
                    if S.copied(p[key], w):
                        p[key] = ""
                p["new"] = [x for x in p["new"] if not S.copied(x["fact"], w)]
            call = {**{k: a[k] for k in ("seconds", "model", "tokens_in", "tokens_out")}, "points": {str(n): p for n, p in points.items()}}
            S.write(done, call)
        marks.update({int(n): p for n, p in call["points"].items()})
        out["calls"].append({k: call[k] for k in ("seconds", "model", "tokens_in", "tokens_out")})
    left = [v for v in ask_for if marks[v["n"]]["about"] and not marks[v["n"]]["false_story"] and marks[v["n"]]["mistakes"] <= 3
            and marks[v["n"]]["family"]]
    given = {}
    if len(left) > 1:
        lines = [pool_rules, "THE PAGE", facts["title"], "", "THE VIDEOS"]
        for v in left:
            i, m = v["info"], marks[v["n"]]
            flags = [k for k in ("tells", "person", "clear") if m[k]] + (["official"] if i.get("official_channel") else [])
            lines.append(f"{v['n']}. {i.get('title')} | {i.get('channel')} | {round((i.get('seconds') or 0) / 60)} min | marks: "
                         f"{', '.join(flags) or 'none'} | mistakes: {m['mistakes']} | note: {m['note'] or '-'}")
        for _ in (1, 2):
            a, err = S.ask(exe, "opus", "\n".join(lines), work)
            given = S.shared(a["text"], [v["n"] for v in left]) if a else None
            if err or given is not None:
                break
        if err:
            return None, err
        out["calls"].append({k: a[k] for k in ("seconds", "model", "tokens_in", "tokens_out")})
        given = given or {}
    top = [v["n"] for v in left[:3]]      # vids are sorted by views
    for v in vids:
        i, m = v["info"], marks.get(v["n"], {})
        row = {"n": v["n"], "id": v["id"], "same_as": v.get("same_as"), "tokens_full": v["tokens_full"],
               **{k: i.get(k) for k in ("title", "channel", "official_channel", "view_count", "like_count", "seconds", "date", "caption_language")}, **m}
        if v in left:
            row["fixed"] = 3 * bool(i.get("official_channel")) + 2 * m["tells"] + 2 * m["person"] + 2 * (v["n"] in top) + m["clear"]
            row["free"] = given.get(v["n"], {}).get("points", 0)
            row["free_why"] = given.get(v["n"], {}).get("why", "")
        out["videos"].append(row)
    best = sorted((r for r in out["videos"] if "fixed" in r), key=lambda r: (-(r["fixed"] + r["free"]), -(r["view_count"] or 0)))
    out["five"] = [r["id"] for r in best[:5]]
    return out, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--lists", default="A,P,B")
    a = ap.parse_args()
    until, keep = time.mktime(time.strptime(a.until, "%Y-%m-%d %H:%M")), os.path.abspath(a.keep)
    out, work = os.path.join(RESULTS, "score-wide"), os.path.join(keep, "score-wide")
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    exe = [os.environ["CLAUDE_FAKE"]] if os.environ.get("CLAUDE_FAKE") else [shutil.which("claude")]
    if not exe[0]:
        print("no claude program on this computer")
        return 2
    facts = load(os.path.join(LISTS, "wide.facts.json"))
    read = lambda n: open(os.path.join(LISTS, n), encoding="utf-8").read()
    rules, pool_rules, failed = read("SCORING-WIDE.md"), read("POOL.md"), {}
    names = [x.strip() for x in a.lists.split(",")]
    while time.time() < until:
        did = finished = 0
        for name in names:
            pages = load(os.path.join(LISTS, f"run-{name}.json"))
            for slug, p in pages.items():
                src, dest = os.path.join(RESULTS, "wide-" + name, slug + ".json"), os.path.join(out, slug + ".json")
                if os.path.exists(dest) or failed.get(slug, 0) >= 2:
                    finished += 1
                    continue
                if time.time() > until or not os.path.exists(src) or load(src).get("order") != "views":
                    continue
                res, why = page(exe, slug, src, facts[slug], keep, work, rules, pool_rules, p.get("terms", []))
                if res:
                    S.write(dest, res)
                    did += 1
                    print("scored", slug, len(res["videos"]), "five", len(res["five"]), "tokens",
                          sum((c["tokens_in"] or 0) + (c["tokens_out"] or 0) for c in res["calls"]), flush=True)
                elif LIMIT.search(why):
                    print("waiting 30 minutes:", why[:120], flush=True)
                    time.sleep(1800)
                else:
                    failed[slug] = failed.get(slug, 0) + 1
                    print("not scored", slug, why[:120], flush=True)
                    if sum(failed.values()) >= 10:
                        print("scoring stopped: ten failures")
                        return 3
        if finished >= sum(len(load(os.path.join(LISTS, f"run-{n}.json"))) for n in names):
            print("all scored")
            return 0
        if not did:
            time.sleep(300)
    print("time is up")
    return 0


if __name__ == "__main__":
    sys.exit(main())
