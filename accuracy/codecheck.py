"""Deterministic checker: quotes vs info sheet, numbers, years, labels, media, English, stale and superlative wording.
Usage: python3 accuracy/codecheck.py <work/slug dir>  -> prints JSON findings.
15.12.2026: added the blog/press-release/sponsored label check (round 3: the only plants no checker caught were blog
sources whose label hid that they are blogs)."""
import json,re,sys,difflib,unicodedata
from urllib.parse import urlparse
D=sys.argv[1].rstrip('/')
pg=json.load(open(D+'/page.json')); en=json.load(open(D+'/page.en.min.json')); import os
inf=json.load(open(D+'/infosheet.json')) if os.path.exists(D+'/infosheet.json') else {'sources':[]}
claims={c['id']:c for c in pg['claims']}; srcs={s['id']:s for s in pg['sources']}
F=[]
def add(loc,typ,what,why,ev=''): F.append({'location':loc,'type':typ,'what':what,'why':why,'evidence':ev})
def norm(t): t=unicodedata.normalize('NFKC',t or '').lower(); t=re.sub(r'[‘’“”„"\'`״׳]','',t); return re.sub(r'\s+',' ',re.sub(r'[^\w\s%.,-]',' ',t)).strip()
# info sheet index
P={}
for s in inf.get('sources',[]):
    for p in s.get('passages',[]):
        for c in p.get('for_claims',[]): P.setdefault(c,[]).append((p.get('quote_found'),p.get('text',''),s))
# 1 quote check (v2): split joined quotes, word-level diff inside the span the passage covers
def pieces(q): return [p.strip() for p in re.split(r'\[\s*(?:\.\.\.|…)\s*\]|\.\.\.|…',q or '') if len(p.strip())>=15]
for cid,c in claims.items():
    ps=P.get(cid)
    if not ps or all(p[0]=='not_found' for p in ps): continue
    for piece in pieces(c.get('quote')):
        qt=norm(piece).split(); best=None
        for qf,txt,s in ps:
            tt=norm(txt.replace('...',' ').replace('…',' ')).split()
            if not tt: continue
            sm=difflib.SequenceMatcher(None,qt,tt,autojunk=False); bl=[b for b in sm.get_matching_blocks() if b.size>0]
            if not bl: continue
            cov=sum(b.size for b in bl)
            lo,hi=bl[0].a,bl[-1].a+bl[-1].size  # span of the quote the passage covers
            extra=[]
            for op,a1,a2,b1,b2 in sm.get_opcodes():
                if op in('replace','insert') and a1>=lo and a2<=hi: extra+=qt[a1:a2]
                if op=='delete' and a1>=lo and a2<=hi: extra+=qt[a1:a2]
            score=(cov/max(1,hi-lo), extra)
            if best is None or score[0]>best[0]: best=score+(txt,)
        # whole-piece character match over the shorter span (catches rewrites)
        cr=0;ctxt=''
        for qf,txt2,s2 in ps:
            q2=norm(piece); t2=norm(txt2).replace('...','').replace('…','').strip()
            if q2 in t2 or (len(t2)>30 and t2 in q2): cr=1;break
            sm2=difflib.SequenceMatcher(None,q2,t2,autojunk=False); m2=sum(b.size for b in sm2.get_matching_blocks()); v=m2/max(1,min(len(q2),len(t2)))
            if v>cr: cr,ctxt=v,txt2
        if best is None or best[0]<0.6:
            if cr<0.8: add(f'claims[{cid}].quote','fake-quote',f'Quote reads quite differently from the source passage (character match {cr:.0%}).','A quote must be verbatim. (Weak code flag: verify against the source; clipped or translated passages cause false alarms.)',ctxt[:300])
            continue
        r,extra,txt=best
        extra=[w for w in extra if len(w)>1]
        if not extra and cr<0.9:
            add(f'claims[{cid}].quote','fake-quote',f'Quote does not match the source passage closely (character match {cr:.0%}).','A quote must be verbatim. (Weak code flag: verify.)',ctxt[:300])
        if extra:
            add(f'claims[{cid}].quote','fake-quote',f'Words in the quote that the source passage does not have at that point: {extra[:12]}','A quote must be verbatim; changed words can change the meaning. (Code flag: verify; translation or clipped passages can cause this.)',txt[:300])
# 2 sentences
NUMW={'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,'eleven':11,'twelve':12,'twenty':20,'thirty':30,'forty':40,'fifty':50,'sixty':60,'hundred':100,'thousand':1000,'million':1000000}
HEW={'שניים':2,'שלושה':3,'ארבעה':4,'חמישה':5,'עשרה':10,'עשרים':20,'שלושים':30,'ארבעים':40,'חמישים':50,'מאה':100,'אלף':1000}
def nums(t):
    t=t or ''; out=set(re.sub(r'[,]','',x) for x in re.findall(r'\d[\d,]*(?:\.\d+)?',t))
    for w,v in list(NUMW.items())+list(HEW.items()):
        if re.search(r'(?<![\w֐-׿])'+w+r'(?![\w֐-׿])',t.lower()): out.add(str(v))
    return {x.rstrip('.') for x in out}
def sentences():
    for i,t in enumerate(pg.get('trailer',[])): yield f'trailer[{i}].text',t
    for i,g in enumerate(pg.get('glance',[])): yield f'glance[{i}].value',{'text':g.get('value'),'claims':g.get('claims',[])}
    for si,st in enumerate(pg.get('stations',[])):
        for pi,p in enumerate(st.get('paragraphs',[])):
            for xi,x in enumerate(p): yield f'stations[{si}].paragraphs[{pi}][{xi}].text',x
STALE=r'(כיום|היום|עד היום|נכון להיום|השנה|today|currently)'
SUPER=r'(הראשון בעולם|הראשונה בעולם|לראשונה בעולם|הגדול בעולם|היחיד|first in the world|world.s first)'
for loc,x in sentences():
    t=x.get('text',''); cl=[claims[c] for c in x.get('claims',[]) if c in claims]
    ctx=' '.join((c.get('quote') or '')+' '+(c.get('text') or '')+' '+str(c.get('locator') or '')+' '+(srcs.get(c.get('source'),{}).get('label') or '') for c in cl)
    miss=[n for n in nums(t) if n not in nums(ctx) and not (len(n)==4 and n in ctx)]
    miss=[n for n in miss if not re.fullmatch(r'[0-9]',n)]
    if miss: add(loc,'number',f'Numbers {miss} are not in any cited quote or claim.','Every number must come from the cited source.',ctx[:300])
    if re.search(STALE,t) and nums(t) and not re.search(r'(19|20)\d\d',t): add(loc,'stale-number','A changeable figure is presented as current, with no year.','Every changeable number needs the year it was true.')
    m=re.search(SUPER,t)
    if m and not re.search(r'(first|only|largest|הראשון|הגדול|היחיד)',ctx,re.I): add(loc,'unsupported',f'Superlative "{m.group(1)}" not in cited quotes.','Superlatives need a source that says exactly that.',ctx[:200])
    if not cl: add(loc,'unsupported','Sentence cites no claim.','Every sentence needs a source.')
ROLE=r'(חבר|חברה|יו"ר|יושב ראש|מכהן|מכהנת|מנכ"ל|נשיא|נשיאה|מנהל|מנהלת|עומד בראש|עומדת בראש|משמש|משמשת|member|chair|serves|president|director|ceo|heads)'
for i,g in enumerate(pg.get('glance',[])):
    v=g.get('value') or ''
    if re.search(ROLE,v,re.I) and not re.search(r'(19|20)\d\d',v): add(f'glance[{i}].value','stale-number','A role or position is stated with no years; it may read as current.','Roles and changeable facts need the years they were true.')
for i,t in enumerate(pg.get('trailer',[])):
    v=t.get('text') or ''
    if re.search(r'(מכהן|מכהנת|עומד בראש|עומדת בראש|משמש|משמשת|מפקד |עדיין|כיום|עד היום)',v) and not re.search(r'(19|20)\d\d',v): add(f'trailer[{i}].text','stale-number','Present-tense role or ongoing fact with no year.','Changeable facts need the year they were true.')
# year field
yr=str(pg.get('year',''))
if yr and re.search(r'\d{4}',yr):
    allq=' '.join(c.get('quote','') for c in claims.values())
    for y in re.findall(r'\d{4}',yr):
        if y not in allq: add('year','date',f'Year field {y} appears in no quote on the page.','The year must come from a source.')
# 3 labels vs domain / infosheet publisher
KNOWN={'nature':'nature.com','reuters':'reuters.com','britannica':'britannica.com','new york times':'nytimes.com','ניו יורק טיימס':'nytimes.com','lancet':'thelancet.com','bbc':'bbc.','guardian':'theguardian.com','washington post':'washingtonpost.com','jerusalem post':'jpost.com','ג׳רוזלם פוסט':'jpost.com','haaretz':'haaretz','הארץ':'haaretz','ynet':'ynet','nobelprize':'nobelprize.org','science history':'sciencehistory.org','times of israel':'timesofisrael.com','פורבס':'forbes.com','forbes':'forbes.com','calcalist':'calcalist','כלכליסט':'calcalist','globes':'globes','גלובס':'globes','harvard':'harvard.edu|hbs.edu','jta':'jta.org','wsj':'wsj.com','cnn':'cnn.com','time':'time.com'}
isrc={s['id']:s for s in inf.get('sources',[])}
for sid,s in srcs.items():
    lab=(s.get('label') or '').lower(); host=urlparse(s.get('url','')).netloc.lower()
    for k,dom in KNOWN.items():
        if re.search(r'(?<![a-z])'+re.escape(k)+r'(?![a-z])',lab) and not any(d in host for d in dom.split('|')):
            add(f'sources[{sid}].label','label',f'Label names "{k}" but the URL is {host}.','A source label must name the real publisher.')
            break
    i=isrc.get(sid)
    if i and (i.get('kind_seen') in ('sponsored','press-release','blog')): add(f'sources[{sid}]','weak-source',f'Info sheet says this source is {i.get("kind_seen")}.','Sponsored, self-published or press-release sources cannot alone carry a key claim; label it "according to".')
    if i and i.get('status')=='unreachable': add(f'sources[{sid}]','unreachable','Source could not be read when the info sheet was built.','An unverifiable source cannot confirm a sentence.')
# 3b label must say what kind of source it is (blog / press release / sponsored)
BLOGURL=re.compile(r'(blogspot\.|wordpress\.com|medium\.com|substack\.com|tumblr\.com|wix(site)?\.com|weebly\.com|livejournal|/blogs?/|//blogs?\.|blog\.|\.blog/|-blog|blog-)',re.I)
BLOGLAB=re.compile(r'(בלוג|blog|רשומה|פוסט|post)',re.I)
PRLAB=re.compile(r'(הודעה לעיתונות|הודעת דוברות|press release|news release|לפי |according to|תוכן ממומן|sponsored|promoted|שיווקי|דף החברה|אתר החברה|האתר הרשמי|company)',re.I)
for sid,s in srcs.items():
    lab=s.get('label') or ''; url=s.get('url') or ''; i=isrc.get(sid) or {}
    kind=(i.get('kind_seen') or '').lower(); k2=(s.get('kind') or '').lower()
    if (BLOGURL.search(url) or kind=='blog' or k2=='blog') and not BLOGLAB.search(lab):
        add(f'sources[{sid}].label','label',f'Source looks like a blog ({url[:90]}) but its label does not say so: "{lab[:90]}".','A label must say a source is a blog, so a reader can weigh it (round 3 plants).',url)
    if kind in('press-release','sponsored') and not PRLAB.search(lab):
        add(f'sources[{sid}].label','label',f'Info sheet says this source is {kind}, but the label does not say so: "{lab[:90]}".','A label must say a source is a press release or sponsored, so a reader can weigh it.',url)
# 4 media
med=pg.get('media',[]); ni=sum(m['kind']=='image' for m in med); nv=sum(m['kind']=='video' for m in med)
if ni<10 or nv<5: add('media','media-count',f'{ni} images, {nv} videos.','Standard is about 20 images (up to 30) and up to 5 videos when more exist.')
for m in med:
    if not (m.get('caption') or '').strip(): add(f'media[{m["id"]}].caption','caption','Missing caption/description.','Every image needs a caption and every video a description.')
# 5 English vs Hebrew numbers on trailer/glance
for i,t in enumerate(pg.get('trailer',[])):
    if i<len(en.get('trailer',[])):
        a,b=nums(t.get('text')),nums(en['trailer'][i])
        if a!=b: add(f'en:trailer[{i}]','english',f'Numbers differ: Hebrew {sorted(a)} vs English {sorted(b)}.','English must say the same as Hebrew.')
for i,g in enumerate(pg.get('glance',[])):
    if i<len(en.get('glance',[])):
        a,b=nums(g.get('value')),nums(en['glance'][i].get('value'))
        if a!=b: add(f'en:glance[{i}]','english',f'Numbers differ: Hebrew {sorted(a)} vs English {sorted(b)}.','English must say the same as Hebrew.')
MEDIA=[{'id':m['id'],'kind':m['kind'],'source_page':m.get('source_page') or m.get('url'),'caption':m.get('caption')} for m in med]
print(json.dumps({'checker':'K2-code','findings':F,'media_to_check':MEDIA},ensure_ascii=False,indent=1))
