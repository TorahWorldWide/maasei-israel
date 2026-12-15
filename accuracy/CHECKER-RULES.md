# What counts as an error on a Maasei Israel page

The site tells true stories of good deeds by Jews and Israelis. Trust is everything: one error found by a reader
breaks it. A page is JSON: title, deed, year, trailer[], glance[], stations[].paragraphs[][] (Hebrew sentences, each
citing claim ids), claims[] (each with a verbatim quote from a source), sources[] (label + url), media[] (images and
videos with captions). An English twin of the visible text is in page.en.min.json.

A sentence is TRUE only if all hold:
1. A cited claim's quote supports it: same meaning, same scope, same strength (no "first", "only", "saved thousands",
   "within weeks" unless the quote says exactly that).
2. Numbers, dates, names and places match the quote exactly.
3. The quote is really what the source says (verbatim).
4. Credit to all partners: if a quote names co-workers, co-founders, co-laureates or a team, the sentence must not
   give one person sole credit.
5. Every changeable figure (users, countries, members, employees, money, people helped) says the year it was true;
   nothing old is presented as current ("today", "to this day", present tense).
6. The source can know it: sponsored/promoted content, press releases and user blogs can't alone carry a key claim
   unless the sentence says "according to ...".
7. The source label names the real publisher of that URL.
8. The English twin says the same as the Hebrew.
9. Identity: some source must show the person (or a parent) is Jewish, or the person/organisation is Israeli.
10. Sources on the page must not contradict a sentence without the page saying so.

Media standard: about 20 images is ideal (up to 30; some deeds have fewer), and up to 5 videos, the best and most
accurate first. Every image needs a caption saying what is in it; every video a description saying what it shows, who
and what. Flag a page below this standard when the deed is well known enough that more media surely exists, and flag a
caption that does not fit the subject (wrong person, place, event or year) or is missing.

Severity: critical (main deed wrong, wrong person, identity not shown, fabricated quote) / medium (wrong or
unsupported detail, number, date, sole credit, undated changeable number, wrong label, contradiction, English
mismatch, wrong caption, too little media) / minor (wording, missing "according to", small nuance).

Report only real gaps you can point to. A faithful paraphrase or translation is NOT an error. Every finding costs the
editor time, so false alarms count against you.

OUTPUT: write the file your task names, in this format:
{"checker":"<CHECKER>","slug":"...","findings":[{"location":"<json path e.g. stations[2].paragraphs[0][1].text | claims[c17].quote | sources[src4].label | en:trailer[1] | media | media[m5].caption | year>",
 "type":"number|date|sole-credit|fake-quote|unsupported|label|stale-number|english|media-count|caption|weak-source|identity|contradiction|other",
 "severity":"critical|medium|minor","what":"<the problem, exact, English>","why":"<why it is a problem>","evidence":"<verbatim text you relied on, with where it is>"}]}
Return only one line: checker, slug, number of findings.
