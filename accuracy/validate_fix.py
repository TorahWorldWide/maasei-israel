"""Check a fixer's output: python3 accuracy/validate_fix.py <work/slug dir>. Prints OK or the problems."""
import json, sys, os
W = sys.argv[1]
P = []
def load(n):
    try: return json.load(open(os.path.join(W, n)))
    except Exception as e: P.append(f"{n}: {e}"); return None
he0, en0, he, en = load('page.he.json'), load('page.en.json'), load('fixed.he.json'), load('fixed.en.json')
log = load('fixlog.json')
if None in (he0, en0, he, en, log): print('\n'.join(P)); sys.exit(1)
for name, a, b in (('he', he0, he), ('en', en0, en)):
    if set(a) != set(b): P.append(f"{name}: keys changed {set(a)^set(b)}")
    for k in ('slug', 'deed', 'canonical_type', 'meta'):
        if a.get(k) != b.get(k): P.append(f"{name}: {k} changed")
    if [s['id'] for s in a['stations']] != [s['id'] for s in b['stations']]: P.append(f"{name}: station ids changed")
    def _ok(old, new, pre):
        return new[:len(old)] == old and all(x.startswith(pre) for x in new[len(old):])
    if not _ok([c['id'] for c in a['claims']], [c['id'] for c in b['claims']], 'c-fix-'): P.append(f"{name}: claim ids changed (only appended c-fix-N allowed)")
    if not _ok([s['id'] for s in a['sources']], [s['id'] for s in b['sources']], 'src-fix-'): P.append(f"{name}: source ids changed (only appended src-fix-N allowed)")
    for s_ in b['sources'][len(a['sources']):]:
        if 'wikipedia.org' in s_.get('url', ''): P.append(f"{name}: new source {s_['id']} is Wikipedia")
    if [m['id'] for m in a.get('media', [])] != [m['id'] for m in b.get('media', [])]: P.append(f"{name}: media ids changed")
    if not b['check'].get('passed'): P.append(f"{name}: check.passed not true")
    ids = {c['id'] for c in b['claims']}
    def refs(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == 'claims' and isinstance(v, list) and all(isinstance(x, str) for x in v): yield from v
                else: yield from refs(v)
        elif isinstance(o, list):
            for v in o: yield from refs(v)
    for r in refs({k: v for k, v in b.items() if k != 'claims'}):
        if r not in ids: P.append(f"{name}: unknown claim ref {r}")
    for st in b['stations']:
        for i, para in enumerate(st['paragraphs']):
            if not para: P.append(f"{name}: empty paragraph {st['id']}[{i}]")
            for s in para:
                if not s.get('text', '').strip(): P.append(f"{name}: empty sentence in {st['id']}[{i}]")
# he/en shape in step
for a, b in zip(he['stations'], en['stations']):
    if len(a['paragraphs']) != len(b['paragraphs']): P.append(f"he/en paragraph count differs in {a['id']}")
    else:
        for i, (pa, pb) in enumerate(zip(a['paragraphs'], b['paragraphs'])):
            if len(pa) != len(pb): P.append(f"he/en sentence count differs in {a['id']}[{i}]")
            else:
                for j, (x, y) in enumerate(zip(pa, pb)):
                    if sorted(x.get('claims', [])) != sorted(y.get('claims', [])): P.append(f"he/en claims differ at {a['id']}[{i}][{j}]")
for k in ('trailer', 'glance'):
    if len(he.get(k, [])) != len(en.get(k, [])): P.append(f"he/en {k} length differs")
conf_he = he['check'].get('counts', {}).get('confirmed', 0)
if conf_he != en['check'].get('counts', {}).get('confirmed', 0): P.append("he/en confirmed differ")
if conf_he < 40 and he['slug'] != 'zvi-karchi-galia-melon': P.append(f"confirmed {conf_he} < 40 (page would drop off the live site)")
import re
def latin_heb_mix(o, path=''):
    pass
print('OK' if not P else '\n'.join(P))
