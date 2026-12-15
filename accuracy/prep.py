"""Build a checker work folder for one page.
python3 accuracy/prep.py <slug> [WORK=/home/user/pipe]  -> WORK/<slug>/page.json, page.en.min.json"""
import json,os,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
slug=sys.argv[1]; W=(sys.argv[2] if len(sys.argv)>2 else '/home/user/pipe')+'/'+slug
os.makedirs(W,exist_ok=True)
pg=json.load(open(f'{ROOT}/data/museum/{slug}.json')); en=json.load(open(f'{ROOT}/data/museum/{slug}.en.json'))
json.dump(pg,open(f'{W}/page.json','w'),ensure_ascii=False,indent=1)
txt=lambda x: x.get('text') if isinstance(x,dict) else x
mini={'title':en.get('title'),'deed':en.get('deed'),'year':en.get('year'),
 'trailer':[txt(t) for t in en.get('trailer',[])],
 'glance':[{'label':g.get('label'),'value':g.get('value')} for g in en.get('glance',[])],
 'stations':[{'id':s.get('id'),'title':s.get('title'),'paragraphs':[[txt(x) for x in p] for p in s.get('paragraphs',[])]} for s in en.get('stations',[])],
 'media_captions':{m['id']:m.get('caption') for m in en.get('media',[])}}
if en.get('disagreements'): mini['disagreements']=en['disagreements']
if en.get('unknowns'): mini['unknowns']=en['unknowns']
json.dump(mini,open(f'{W}/page.en.min.json','w'),ensure_ascii=False,indent=1)
print(W)
