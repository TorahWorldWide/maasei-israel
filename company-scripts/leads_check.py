#!/usr/bin/env python3
"""
leads_check.py - the dedup gate for the lead hunter (no network, no database).

Every lead the hunter finds goes through this check before it enters the list
data/leads/leads.json. A lead passes only if it is:
  1. not already on the site   (data/museum/*.json, docs/deed-registry.md)
  2. not researched before     (leads.json status "researched")
  3. not thrown out before     (leads.json status "rejected")
  4. not already waiting       (leads.json status "new" / "ask-tomer")

USAGE
  python3 company-scripts/leads_check.py --check candidates.json
      candidates.json = [{"name_he","name_en","deed","source","keywords_en":[...]}]
      Prints a verdict per candidate:
        NEW        - no match anywhere, can be added
        ON_SITE    - full name already on the site (same person)
        IN_LIST    - already in leads.json (prints its status and reason)
        REVIEW     - surname or topic overlaps something; open the match and decide
  python3 company-scripts/leads_check.py --add candidates.json
      Same check, then appends only the NEW ones to leads.json with status "new".
      REVIEW / ON_SITE / IN_LIST are printed and NOT added.
  python3 company-scripts/leads_check.py --stats
      Counts by status.

A REVIEW lead that a person opened and found to be a different story can be
added with "reviewed_new": true and a short "review_note".

A person who is on the site with one deed can still have a second, different
deed. Such a lead comes back ON_SITE; to add it anyway, put
"same_person_new_deed": true on the candidate with a one-line reason.
"""
import argparse, datetime, glob, json, os, re, sys, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEADS = os.path.join(ROOT, "data", "leads", "leads.json")
STOP = {"the", "and", "of", "for", "in", "on", "a", "an", "to", "with", "first",
        "israel", "israeli", "jewish", "von", "van", "de", "der", "ben", "bar",
        "dr", "sir", "prof", "jr", "sr"}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("'", "").replace("’", "").replace("׳", "").replace('"', "")
    return re.sub(r"[^0-9a-z֐-׿]+", " ", s).strip()


def words(s):
    return [w for w in norm(s).split() if len(w) > 2 and w not in STOP]


def site_items():
    items = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "museum", "*.json"))):
        b = os.path.basename(f)
        if b.count(".") > 1 or b in ("reel.json",):
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        en = f[:-5] + ".en.json"
        en_title = ""
        if os.path.exists(en):
            try:
                en_title = json.load(open(en, encoding="utf-8")).get("title", "")
            except Exception:
                pass
        slug = d.get("slug") or b[:-5]
        items.append({"where": "site:" + slug,
                      "blob": norm(" ".join([slug.replace("-", " "), d.get("title", ""),
                                             d.get("deed", ""), en_title]))})
    reg = os.path.join(ROOT, "docs", "deed-registry.md")
    if os.path.exists(reg):
        for line in open(reg, encoding="utf-8"):
            if line.startswith("| 1") or line.startswith("| 2"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                items.append({"where": "registry:" + cells[-1][:60],
                              "blob": norm(" ".join(cells[1:]))})
    return items


def load_leads():
    if not os.path.exists(LEADS):
        return {"note": "", "leads": []}
    return json.load(open(LEADS, encoding="utf-8"))


def check_one(c, items, leads):
    name_en, name_he = c.get("name_en", ""), c.get("name_he", "")
    nw = words(name_en)
    # 1. already in the leads list (any status)
    for l in leads:
        lw = words(l.get("name_en", ""))
        same_en = nw and lw and (nw == lw or (len(nw) > 1 and set(nw) <= set(lw)) or (len(lw) > 1 and set(lw) <= set(nw)))
        same_he = name_he and norm(name_he) == norm(l.get("name_he", ""))
        if same_en or same_he:
            if words(c.get("deed_en", "")) and l.get("deed_en") and not (set(words(c.get("deed_en", ""))) & set(words(l.get("deed_en", "")))):
                continue  # same person, clearly different deed
            return "IN_LIST", l.get("id"), "%s: %s" % (l.get("status"), l.get("reason", ""))
    # 2. on the site
    full, partial = [], []
    for it in items:
        blob = " " + it["blob"] + " "
        he_hit = name_he and len(norm(name_he)) > 3 and (" " + norm(name_he) + " ") in blob
        if nw and all((" " + w + " ") in blob for w in nw) and (len(nw) > 1 or he_hit):
            full.append(it["where"])
        elif he_hit:
            full.append(it["where"])
        elif nw and (" " + nw[-1] + " ") in blob:
            partial.append(it["where"])
    if full and not c.get("same_person_new_deed"):
        return "ON_SITE", None, ", ".join(full[:4])
    kw = [k for k in c.get("keywords_en", []) if len(norm(k)) > 3]
    topic = [it["where"] for it in items for k in kw if (" " + norm(k) + " ") in (" " + it["blob"] + " ")]
    if partial or topic:
        if c.get("reviewed_new"):
            return "NEW", None, "checked by hand: " + c.get("review_note", "")
        return "REVIEW", None, ", ".join(sorted(set(partial + topic))[:5])
    return "NEW", None, ""


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check")
    g.add_argument("--add")
    g.add_argument("--stats", action="store_true")
    a = ap.parse_args()
    data = load_leads()
    if a.stats:
        from collections import Counter
        print(json.dumps(Counter(l["status"] for l in data["leads"]), ensure_ascii=False))
        return
    cands = json.load(open(a.check or a.add, encoding="utf-8"))
    items = site_items()
    out, added = [], 0
    today = datetime.date.today().isoformat()
    for c in cands:
        verdict, lid, why = check_one(c, items, data["leads"])
        out.append({"name_en": c.get("name_en"), "name_he": c.get("name_he"), "verdict": verdict, "match": why})
        if a.add and verdict == "NEW":
            n = len(data["leads"]) + 1
            data["leads"].append({
                "id": "L%04d" % n, "name_he": c.get("name_he", ""), "name_en": c.get("name_en", ""),
                "deed": c.get("deed", ""), "deed_en": c.get("deed_en", ""),
                "source": c.get("source", ""), "found_in": c.get("found_in", ""),
                "status": "new", "reason": c.get("review_note", ""), "found": today})
            added += 1
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.add:
        with open(LEADS, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print("added", added, file=sys.stderr)


if __name__ == "__main__":
    main()
