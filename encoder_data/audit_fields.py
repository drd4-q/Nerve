"""CPU audit of supervised targets only. No network, optimizer, fitting or model predictions."""
from pathlib import Path
from collections import Counter
import json,sys,tempfile,subprocess,os,hashlib
AI=Path(__file__).resolve().parents[1]
OUT=Path.home()/'ds/exam-run/fields-result'
OUT.mkdir(exist_ok=True)
P=Path.home()/'ds/pointer'
os.environ['NERVE_DATE']='2026-12-28'
sys.path[:0]=list(map(str,[AI,AI/'encoder_data',P]))
import verify_dialog as vd
import dialog_encoder as ui
import morph7000 as norm
from extended import encode,torch,M
from safeguards import morph
torch.set_num_threads(2)
ops=torch.load(P/'tiny7000/model.pt',map_location='cpu',mmap=True,weights_only=True)['ops']
assert ops[0]==(0,'')
enc=object.__new__(ui.Encoder)
enc.morph=morph()
enc.tokens=M.toks
enc.decode=norm.decode
keys=ui.PredicateKeys(enc.morph)
guard=ui.CardGuard(enc.morph)
def oracle(pair,texts,decoder):
    assert len(texts)==1
    pred=decoder(texts[0],ops,pair[:4])
    if len(pair)>4:
        pred["fields"]=pair[4][:len(pred["cards"])]
    return [pred],None
enc.extract=oracle
def rawfields(result):
    c,=result['cards']
    return {**{k:v for k,v in c.items() if k not in ['claim','premise']},
            **{atom+'.'+k:v for atom in ('claim','premise') for k,v in c[atom].items()},
            'mode':result['mode']}
def diff(got,gold):
    return {k:[gold.get(k),got.get(k)] for k in sorted(set(gold)|set(got)) if gold.get(k)!=got.get(k)}
def implicit(a):
    if a['subject'] in ('кто','что'):return a['subject']
    if a['value'] in ('что','кого'):return a['value']
def fields(r):
    c,=r['cards']
    a=c['claim']
    e=r['annotations']
    f=rawfields(r)
    if a['kind']=='PROPERTY':f['claim.value']=keys.action(a['value'],'p')
    else:f['claim.action']=keys.action(a['action'],'r')
    for k,v in e.items():
        if k=='relative':
            if v in ui.timing.PARTS:f['part']=ui.timing.PARTS[v]
            else:f['date']={'вчера':'2026-12-27','сегодня':'2026-12-28'}[v]
        elif k in ('participant','place'):f.update({k+'.'+j:u for j,u in v.items()})
        elif k!='clock':f[k]=v
    if implicit(a):f['query']=implicit(a)
    return f
def restore(record):
    if record=='INVALID':return None
    ask,target,missing,hole,gender,tag,*s=record.split('\t')
    assert tag=='\x1fcard'
    _,c=ui.unpack(s)
    c['missing']=int(missing)
    a=c['claim']
    if int(hole):
        assert not a['subject']
        a['subject']={1:'он',2:'она'}[int(gender)]
    target=int(target)
    if target==5:
        q={'datv':'кому','ablt':'чем'}[c.pop('participant')['role']]
    else:q={0:None,1:a['subject'],2:'где',4:a['value'],6:'куда',7:'откуда'}[target]
    extra={}
    if q:extra['query']=q
    if '/' in a['action'] and a['action'].rsplit('/',1)[-1] in ('в','на','к'):
        a['action'],extra['governed']=a['action'].rsplit('/',1)
    when=c.pop('when',{})
    if 'date' in when:extra['date']=when['date']
    if 'part' in when and 'clock' not in when:extra['part']=when['part']
    for k in ['place','participant']:
        for j,v in c.pop(k,{}).items():extra[k+'.'+j]=v
    return dict(rawfields(dict(cards=[c],mode='question' if int(ask) else 'statement')),**extra)
def audit():
    path=P/'dialog4000/train_mimo.jsonl'
    digest=(AI/'encoder_data/checks.txt').read_text().splitlines()[0].split()[-1]
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    rows=list(map(json.loads,path.read_text().splitlines()))
    assert len(rows)==len({r['id'] for r in rows})==3600
    for r in rows:
        vd.validate(r)
        assert r['previous']=='' and len(r['cards'])==1 and r['cards'][0]['source']=='FACT'
    # This flag asks the data loader for labels. No Tiny instance is constructed.
    Y,I,E,Q,X=[t.tolist() for t in encode(rows,ops,'cpu',training=True)[-5:]]
    lines=[];checks=[]
    b=ui.Backend(AI/'nerve',False)
    for r,y,p,e,m,x in zip(rows,Y,I,E,Q,X,strict=True):
        # Cross-entropy ignore indices only occur at empty positions.
        assert p[0][:7]==r['_ptr'][0] and p[0][7]==(r['positions']['time'] if 'clock' in r['annotations'] else 0)
        assert all(v>=0 or not i for v,i in zip(e[0],p[0]))
        assert all(not j[0] for j in y[1:])
        enc.pair=(y,[[max(0,i) for i in pp] for pp in p],[[max(0,i) for i in ee] for ee in e],m)
        src=dict(previous='',text=r['text'])
        base=M.decode(src,ops,enc.pair)
        literal=enc.literal_decode(src,ops,enc.pair)
        old=enc.pointer(r['text'],'')
        try: guard.check(old.text,old.lines); old_pass=True
        except ValueError: old_pass=False
        enc.pair=(*enc.pair,x)
        d=enc.pointer(r['text'],'')
        line,=d.lines
        wire=keys.command(line)
        rest,=d.descriptions()
        if rest:wire=wire[:2]+"~"+",".join(rest)+" "+wire[2:]
        lines.append(wire)
        d.guard=guard
        try:d.preview(b,d.lines,show=False);warning=''
        except ValueError as ex:warning=str(ex)
        checks.append(dict(id=r['id'],text=r['text'],gold=fields(r),decoded=rawfields(literal),
            initial_diff=diff(rawfields(base),rawfields(r)),decoder_diff=diff(rawfields(literal),rawfields(r)),
            command=wire,guard=warning,legacy_pass=old_pass))
    assert not b.close()
    records=iter(probe(lines))
    for item in checks:
        got=restore(next(records))
        item.update(actual=got,loss=diff(got or {},item['gold']))
    assert next(records,None) is None
    (OUT/'details.jsonl').write_text(''.join(json.dumps(t,ensure_ascii=False)+'\n' for t in checks))
    for key in ['initial_diff','decoder_diff','loss']:
        print(key,Counter('bad' if x[key] else 'ok' for x in checks),
              Counter(k for x in checks for k in x[key]))
    print('guard',Counter(x['guard'].split(' ')[0] for x in checks))
    print('old incomplete passed',sum(t['legacy_pass'] and bool(set(r['annotations'])-{'clock'}) for t,r in zip(checks,rows)))
    assert not any(t['loss'] or t['initial_diff'] or t['decoder_diff'] or t['guard'] for t in checks)
    assert not any(t['legacy_pass'] and set(r['annotations'])-{'clock'} for t,r in zip(checks,rows))

def probe(lines):
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        exe=Path(tmp)/'probe'
        src=AI/'src'
        core=[str(x) for x in src.glob('*.c') if x.name not in ('main.c','dialog.c')]
        subprocess.run(['cc','-std=c11','-O2','-I',str(src),str(AI/'encoder_data/probe.c'),*core,'-o',str(exe)],check=True)
        proc=subprocess.run([exe],input='\n'.join(lines)+'\n',text=True,stdout=subprocess.PIPE,check=True)
        return proc.stdout.rstrip('\n').split('\n')

if __name__=='__main__':
    audit()
