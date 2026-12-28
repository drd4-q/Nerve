"""Fetch a bounded set of public Wikidata entities. No training corpus is used."""
import argparse
import json
from pathlib import Path
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

COUNTRIES = "Q142 Q183 Q159 Q232 Q17 Q38 Q29 Q145 Q30 Q16 Q148 Q668 Q408 Q155 Q414 Q79 Q43 Q40 Q39 Q34 Q20 Q33 Q55 Q31 Q36 Q45 Q28 Q213 Q41 Q884 Q265 Q813 Q399 Q230 Q184 Q219 Q218 Q96 Q664 Q258"
CITIES = "Q649 Q656 Q1520 Q1055 Q64 Q90 Q84 Q60 Q65 Q1490 Q956 Q8686 Q172 Q3130 Q220 Q2807 Q1741 Q727 Q5465 Q585 Q19660 Q34600 Q1348 Q23436 Q35493 Q887 Q883 Q1297 Q1492 Q1726 Q31487 Q6487 Q5753"
ANIMALS = "Q729 Q7377 Q5113 Q10908 Q1390 Q146 Q26972265 Q25324 Q140 Q19939 Q726 Q83310 Q25265 Q42569 Q780 Q25306 Q10850 Q10811 Q10915 Q127960 Q25241 Q25364 Q25222 Q1360 Q3059449 Q5173 Q150866 Q25833 Q19159 Q105146 Q27414 Q27070 Q36341 Q18498 Q33609 Q8332 Q33602 Q6145 Q192967 Q42196 Q207114 Q15083 Q23907 Q35694 Q14683 Q25357 Q25352 Q161829 Q4388 Q184224 Q677014 Q30535 Q25384 Q17592 Q9394 Q2372824 Q215760 Q7372 Q9147 Q28319 Q30034 Q129026 Q3116510 Q1357"
TYPES = "Q6256 Q3624078 Q515 Q1549591 Q5119 Q7270 Q16521 Q7432 Q34740 Q37517 Q200250 Q51929311 Q108178728 Q1901835 Q129319315 Q712144 Q132555 Q29509043"
USER_AGENT = 'NerveWikidataDemo/0.1 (educational, small Russian offline extract)'
PROPS = ('P31','P36','P17','P171','P105','P576','P279')

def fetch(q):
    path = raw/(q+'.json')
    if not path.exists():
        tmp = path.with_suffix('.part')
        result = subprocess.run(['curl','-fsSL','--max-time','14','--compressed','-A',USER_AGENT,
            '-o',str(tmp),'https://www.wikidata.org/wiki/Special:EntityData/'+q+'.json'])
        time.sleep(.45)
        if result.returncode:
            print('Unavailable',q,flush=True)
            return None
        json.loads(tmp.read_text())
        tmp.replace(path)
    obj = json.loads(path.read_text())['entities'].get(q)
    if not obj:
        return None
    claims = {}
    for prop in PROPS:
        values = []
        for c in obj['claims'].get(prop,[]):
            val = c['mainsnak'].get('datavalue',{}).get('value',{})
            quals = c.get('qualifiers',{})
            values.append([val.get('id') if isinstance(val,dict) else None,
                           c['rank'],sorted(list(quals)+[k+':'+v['datavalue']['value']['id'] for k in ('P459','P5102','P518') for v in quals.get(k,[]) if 'id' in v.get('datavalue',{}).get('value',{})]),c['id']])
        if values:
            claims[prop] = values
    names = [c['mainsnak']['datavalue']['value']['text'] for c in obj['claims'].get('P1843',[])
             if c['rank']!='deprecated' and c['mainsnak'].get('datavalue',{}).get('value',{}).get('language')=='ru']
    return dict(id=q,aliases=[v['value'] for v in obj.get('aliases',{}).get('ru',[])],names=names,rev=obj['lastrevid'],ru=obj['labels'].get('ru',{}).get('value',''),
                claims=claims)

def current(item,prop):
    rows=[v for v in item['claims'].get(prop,[]) if v[1]!='deprecated' and 'P582' not in v[2]]
    best=[v for v in rows if v[1]=='preferred'] or rows
    return {v[0] for v in best if v[0]}

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    raw=args.folder
    raw.mkdir(parents=True,exist_ok=True)
    rows={}
    seen=set()
    batch=(TYPES+' '+COUNTRIES+' '+ANIMALS+' '+CITIES).split()
    with ThreadPoolExecutor(3) as pool:
        for depth in range(20):
            todo=list(dict.fromkeys(q for q in batch if q not in seen))[:390-len(seen)]
            if not todo:
                break
            seen.update(todo)
            batch=[]
            for q,obj in zip(todo,pool.map(fetch,todo)):
                if not obj:
                    continue
                rows[q]=obj
                print(q,obj['ru'],*sorted(current(obj,'P171')),flush=True)
                if q in COUNTRIES.split():
                    batch.extend(sorted(current(obj,'P36')))
                elif (q!='Q729' and (depth>0 or q in ANIMALS.split()) and
                      (obj['claims'].get('P105') or current(obj,'P31') & {'Q16521','Q713623'})):
                    if not current(obj,'P279').intersection(ANIMALS.split()):
                        batch.extend(sorted(current(obj,'P171'))[:2])
    with open('entities.jsonl','w') as f:
        for row in rows.values():
            print(json.dumps(row,ensure_ascii=False),file=f)
