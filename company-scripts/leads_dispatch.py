#!/usr/bin/env python3
"""
leads_dispatch.py - the only door from the leads list to the three workers.

The researcher never picks a topic. It is started with the output of --next,
which is exactly one lead from data/leads/leads.json. A page can move on to
the checker, media, English and the preview only if --gate passes for it, and
the site itself (src/lib/ready.ts) hides any page whose meta.lead_id is not a
dispatched lead bound to that same page (pages from before 14.12.2026 are
listed in data/leads/grandfathered.json).

USAGE
  --next                 take the oldest "new" lead, mark it "in-research",
                         print the researcher's input (JSON). Nothing else is allowed in.
  --gate <slug>          before checker / media / English / preview: the page must
                         carry meta.lead_id of an "in-research" or "researched" lead.
                         The first gate binds the lead to this slug; a second page
                         with the same lead fails. Exit 1 on failure.
  --done <lead> <slug>   the page passed the blind check: lead -> "researched".
  --reject <lead> <why>  the researcher threw it out (e.g. rule 2): lead -> "rejected".
  --ask <lead> <why>     needs Tomer (rule 2 grandparent, rule 3): lead -> "ask-tomer".
  --release <lead>       research stopped without a result: lead -> "new" again.

RULE 2 (one parent Jewish)
  The researcher's input from --next points to docs/jewish-parent-method.md.
  The ten directions there are tips, used only until the researcher is
  reasonably sure either way. A --reject or --ask whose reason mentions rule 2
  fails unless the lead has a log at data/leads/rule2/<lead>.md with a filled
  decision line and a filled evidence line (source and quote, or for "not
  sure", what was tried). Template: data/leads/rule2/TEMPLATE.md.
"""
import datetime, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEADS = os.path.join(ROOT, "data", "leads", "leads.json")
MUSEUM = os.path.join(ROOT, "data", "museum")
RULE2_DIR = os.path.join(ROOT, "data", "leads", "rule2")
RULE2_METHOD = "docs/jewish-parent-method.md"
RULE2_WORDS = re.compile(r"rule\s*2|rule2|\u05db\u05dc\u05dc\s*2", re.I)


def check_rule2_log(lid, why):
    """A rule 2 reject/ask needs a logged decision with its evidence."""
    if not RULE2_WORDS.search(why):
        return
    p = os.path.join(RULE2_DIR, lid + ".md")
    if not os.path.exists(p):
        sys.exit("RULE 2 LOG MISSING: write data/leads/rule2/%s.md from TEMPLATE.md "
                 "(decision + evidence; tips in %s), then run this again." % (lid, RULE2_METHOD))
    lines = open(p, encoding="utf-8").read().splitlines()

    def filled(label):
        row = [x for x in lines if x.strip().startswith(label)]
        return bool(row) and bool(row[0].split(":", 1)[-1].strip())
    missing = [lab for lab in ("\u05d4\u05d7\u05dc\u05d8\u05d4", "\u05e8\u05d0\u05d9\u05d4") if not filled(lab)]
    if missing:
        sys.exit("RULE 2 LOG INCOMPLETE: data/leads/rule2/%s.md needs a filled decision line and evidence line "
                 "(source and exact quote, or what was tried if still not sure)." % lid)


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load():
    return json.load(open(LEADS, encoding="utf-8"))


def save(d):
    with open(LEADS, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")


def find(d, lid):
    for l in d["leads"]:
        if l["id"] == lid:
            return l
    sys.exit("no such lead: %s" % lid)


def set_status(lid, status, reason=None, slug=None):
    d = load()
    l = find(d, lid)
    l["status"] = status
    if reason is not None:
        l["reason"] = reason
    if slug:
        l["slug"] = slug
    l.setdefault("history", []).append({"at": now(), "status": status})
    save(d)
    print(json.dumps(l, ensure_ascii=False, indent=1))


def main(a):
    if not a:
        sys.exit(__doc__)
    cmd = a[0]
    if cmd == "--next":
        d = load()
        new = [l for l in d["leads"] if l["status"] == "new"]
        if not new:
            sys.exit("no new leads: run the lead hunter")
        l = new[0]
        l["status"] = "in-research"
        l.setdefault("history", []).append({"at": now(), "status": "in-research"})
        save(d)
        print(json.dumps({"lead_id": l["id"], "name_he": l["name_he"], "name_en": l["name_en"],
                          "deed": l["deed"], "deed_en": l.get("deed_en", ""), "source": l["source"],
                          "note": "Research only this deed. Put \"lead_id\": \"%s\" in the page's meta." % l["id"],
                          "rule2": "If no source shows that one parent is Jewish, use the tips in %s until you are reasonably sure "
                                   "either way, and log the decision and its evidence in data/leads/rule2/%s.md before any reject or ask." % (RULE2_METHOD, l["id"])},
                         ensure_ascii=False, indent=1))
    elif cmd == "--gate":
        slug = a[1]
        p = os.path.join(MUSEUM, slug + ".json")
        try:
            lid = (json.load(open(p, encoding="utf-8")).get("meta") or {}).get("lead_id")
        except Exception as e:
            print("GATE FAIL: cannot read page: %s" % e); sys.exit(1)
        if not lid:
            print("GATE FAIL: %s has no meta.lead_id" % slug); sys.exit(1)
        d = load()
        l = next((x for x in d["leads"] if x["id"] == lid), None)
        if not l or l["status"] not in ("in-research", "researched"):
            print("GATE FAIL: lead %s was not dispatched (status %s)" % (lid, l and l["status"])); sys.exit(1)
        if l.get("slug") and l["slug"] != slug:
            print("GATE FAIL: lead %s already belongs to %s" % (lid, l["slug"])); sys.exit(1)
        if not l.get("slug"):
            l["slug"] = slug
            save(d)
        print("GATE OK: %s <- %s %s" % (slug, lid, l["name_en"]))
    elif cmd == "--done":
        set_status(a[1], "researched", slug=a[2])
    elif cmd == "--reject":
        check_rule2_log(a[1], " ".join(a[2:]))
        set_status(a[1], "rejected", reason=" ".join(a[2:]))
    elif cmd == "--ask":
        check_rule2_log(a[1], " ".join(a[2:]))
        set_status(a[1], "ask-tomer", reason=" ".join(a[2:]))
    elif cmd == "--release":
        set_status(a[1], "new")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
