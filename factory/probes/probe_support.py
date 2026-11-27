import json, sys, glob, re
from dossier.research.support import Company, supported_value, supported_values
from dossier.research import FIELD_NAMES
sys.path.append('/probe')
import appendixa as o
rows=[json.loads(l) for l in open('/vectors.jsonl') if l.strip()]
bad=n=0
for i,r in enumerate(rows,1):
    c=Company(r['domain'])
    for f,want in r['expected'].items():
        n+=1; got=supported_value(r['excerpt'],f,c)
        if got!=want or type(got)!=type(want): bad+=1; print('VECTOR line',i,f,'want',repr(want),'got',repr(got),repr(r['excerpt']))
print(f'product vs vectors: {len(rows)} vectors, {n} assertions, {bad} disagreements')
# differential: every page sentence of both corpora, each judged for every company it names, plus mutations
sents=[]; doms=[]
for root in ('/c1','/c2'):
    for path in glob.glob(root+'/*.json'):
        if path.endswith(('key.json','traits.json')): continue
        d=json.load(open(path)); doms.append(d['domain'])
        for p in d['pages']:
            for text in (p['text'], p.get('static_text') or ''):
                sents+= [(d['domain'],s) for s in o.sentences(text)]
sents+=[(r['domain'],r['excerpt']) for r in rows]
extra=[]
for d,s in sents:
    extra+= [(d,s+' The CEO was not named.'),(d,s.replace(' ','  ',1)),(d,s.upper()),(d,s.rstrip('.')+' and raised $3M in funding.'),(d,s.rstrip('.')+', Inc. in 2019.')]
diff=checked=0
for d,s in sents+extra:
    c=Company(d); many=supported_values(s,c,FIELD_NAMES)
    for f in FIELD_NAMES:
        a=o.supported_value(s,f,d); b=supported_value(s,f,c); checked+=1
        if a!=b or many.get(f)!=b:
            diff+=1
            if diff<=12: print('DIFF',d,f,'oracle',repr(a),'product',repr(b),'batch',repr(many.get(f)),repr(s[:200]))
print(f'differential: {len(sents)+len(extra)} sentences x 6 fields = {checked} judgements, {diff} differences')
