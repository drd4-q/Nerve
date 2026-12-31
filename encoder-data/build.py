"""Build the fixed 200-pair edition from generated targets and authored text."""
from pathlib import Path
from skeletons import report
from collections import Counter
from generate import generate, SEED, PEOPLE, show
import json, re, random, hashlib

ROOT=Path(__file__).resolve().parent
def read_tsv(name):
    lines=(ROOT/name).read_text(encoding='utf8').splitlines()
    d=dict(s.split('\t',1) for s in lines)
    assert len(d)==len(lines)
    return d

def write_rows(name, rows):
    (ROOT/name).write_text(''.join(json.dumps(x,ensure_ascii=False,separators=(',',':'))+'\n' for x in rows),encoding='utf8')

def check_card(c,prior):
    assert set(c)=={'claim','premise','source','speaker','time','ref','missing'}
    assert c['source'] in {'FACT','RUMOR','REPORT','CONDITION'}
    assert -1<=c['time']<1440 and 0<=c['ref']<=len(prior)
    assert len(c['speaker'].encode())<96
    a=c['claim']
    for k in ('claim','premise'):
        v=c[k]
        assert set(v)=={'subject','action','value','kind','neg'}
        assert v['kind'] in 'PROPERTY MEMBER HAS RELATION SAID SUBSET EXCLUDES'.split()
        assert isinstance(v['neg'],bool)
        for field in ['subject','action','value']:
            assert len(v[field].encode())<96
        assert bool(v['action'])==(v['kind'] in ('RELATION','SAID'))
    assert c['missing']==int(not a['subject'])
    assert a['value'] or a['kind']=='SAID'
    if c['ref']:
        r=prior[c['ref']-1]
        assert a['kind']=='SAID' and r['source']=='REPORT' and r['claim']==c['premise']
        assert c['speaker']==r['speaker']==a['subject'] and r['time']==c['time']
    if c['source']=='CONDITION':
        assert c['premise']['subject'] and c['time']==-1
    if a['kind'] in ('SUBSET','EXCLUDES'):
        assert not a['neg']

def preview(rows):
    def atom(a):
        args=', '.join(v for v in [a['subject'] or '∅',a['action'],a['value']] if v)
        return ('¬' if a['neg'] else '')+a['kind']+'('+args+')'
    def card(c):
        value=atom(c['claim'])
        if c['source']=='CONDITION': value=atom(c['premise'])+' ⇒ '+value
        if c['claim']['kind']=='SAID': value+=' ['+atom(c['premise'])+']'
        t=c['time']
        header=[c['source'],c['speaker'],f'{t//60:02}:{t%60:02}' if t>=0 else '']
        return ' '.join(filter(None,header+[value]+[f'{k}={c[k]}' for k in ('ref','missing') if c[k]]))
    lines=['# 20 случайных пар','',
           'Выборка без повторов из 200 строк. ¬ означает отрицание, ∅ — пустой слот. Полные объекты находятся в [sample20.jsonl](sample20.jsonl).','']
    for r in rows:
        lines += [f"## {r['id']} · {r['split']} · {r['mode']}"+(' · опечатка' if r['typo'] else ''),'']
        if r['previous']: lines+=['> '+r['previous'],'']
        lines += [r['text'],'']
        for i,c in enumerate(r['cards'],1): lines.append(f"{i}. `{card(c)}`")
        for ref in r['refs']:
            lines+=['',f"«{ref['mention']}» → {ref['status']} · кандидаты {ref['candidates']}"]
        lines.append('')
    (ROOT/'sample20.md').write_text('\n'.join(lines),encoding='utf8')

def build():
    source=read_tsv('retellings.txt')
    held=read_tsv('holdout.tsv')
    targets=list(generate())
    assert len(targets)==len(source)==200
    digest=hashlib.sha256(json.dumps(targets,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    assert digest==(ROOT/'targets.sha256').read_text().strip(), 'Targets changed. Re-author text before pairing.'
    splits={'train':[],'val':[]}
    all_names={k:set(' '.join(v).split()) for k,v in PEOPLE.items()}
    assert not all_names['train'] & all_names['val']
    for r in targets:
        key=r['id']
        raw=source[key]
        typo=raw.startswith('~')
        prev,sep,text=raw.removeprefix('~').rpartition('|')
        assert bool(sep)==(r['group']=='previous')
        assert text.endswith('?')==(r['mode']=='question'),key
        times=[int(h)*60+int(m) for h,m in re.findall(r'(?<!\d)(\d{1,2}):(\d{2})',text)]
        assert set(times)<={c['time'] for c in r['cards']},key
        spans=list(re.finditer(r'\[([^\]]+)\]',text))
        assert len(spans)==len(r['refs'])<=1
        for ref,m in zip(r['refs'],spans):
            mention=m[1]
            assert mention in {'он':['он','него'],'она':['она','неё']}[ref['pronoun']]
            ref.update(mention=mention,start=m.start(),end=m.start()+len(mention))
            text=text.replace('[','').replace(']','')
            assert text[ref['start']:ref['end']]==mention
            c=r['cards'][ref['card']-1]
            if ref['status']=='ambiguous':
                assert c['missing']==1 and c['claim']['subject']=='' and len(ref['candidates']) in (0,2)
            else:
                assert c['missing']==0 and [c['claim']['subject']]==ref['candidates']
            if prev:
                assert c['claim']['subject'] not in text.lower()
        assert not any(z in text for z in '[]|~')
        for i,c in enumerate(r['cards']):
            check_card(c,r['cards'][:i])
        if r['mode']=='question':
            assert len(r['cards'])==1 and r['cards'][0]['source']=='FACT'
        if r['group']=='SAID':
            act=r['cards'][-1]
            reported=r['mode']=='statement' and not act['claim']['neg']
            assert act['ref']==int(reported) and len(r['cards'])==1+reported
            assert act['premise']['subject']
        assert sum(c['missing'] for c in r['cards'])==int(r['group']=='ambiguous')
        assert (r['split']=='val')==(key in held)
        if key in held: assert held[key] in text.lower(),key
        else: assert not any(x in (prev+' '+text).lower() for x in held.values()),key
        r.update(text=text,previous=prev,typo=typo)
        forbidden=all_names['val' if r['split']=='train' else 'train']
        assert not (forbidden & set(re.findall('[а-яё]+',json.dumps(r,ensure_ascii=False).lower()))),key
        row={k:r[k] for k in ['id','previous','text','mode','cards','refs','group','typo']}
        splits[r['split']].append(row)
    assert len(set(r['text'] for r in targets))==200
    assert len(held)==40
    assert len({json.dumps([r['mode'],r['cards'],r['refs']],sort_keys=True) for r in targets})==200
    assert not any(report(targets).values())
    for split,rows in splits.items():
        assert 100*sum(x['mode']=='question' for x in rows)>=35*len(rows)
        assert len(rows)=={'train':160,'val':40}[split]
        random.Random(SEED+len(rows)).shuffle(rows)
        write_rows(split+'.jsonl',rows)
        print(split,len(rows),Counter(x['mode'] for x in rows),Counter(x['group'] for x in rows))
        print('typos',sum(x['typo'] for x in rows),'cards',sum(len(x['cards']) for x in rows))
    old=set((ROOT/'previous-sample.txt').read_text().split())
    sample=random.Random(27122027).sample([r for r in targets if r['id'] not in old],20)
    write_rows('sample20.jsonl',sample)
    preview(sample)
    print('time',sum(any(c['time']>=0 for c in r['cards']) for r in targets),
          'neg',sum(any(c['claim']['neg'] or c['premise']['neg'] for c in r['cards']) for r in targets))
    for r in sample:
        print(r['id'],r['split'],r['previous'],r['text'],'=>',*map(show,r['cards']))
if __name__=='__main__': build()
