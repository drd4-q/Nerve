"""Pre-inference rejection checks, shared by calibration and the bridge."""
import json,re,hashlib
from functools import lru_cache
from pathlib import Path
import pymorphy3
from tiny import M,torch,encode,restore
from corpus import load,base
cfg=base/'pipeline'/'threshold.json'
@lru_cache(None)
def morph():
    return pymorphy3.MorphAnalyzer()
@lru_cache(10000)
def parse(w):
    return morph().parse(w.lower())[0]

def lexical(c):
    return (*M.lex(c),c['time'] if c['time']>=0 else None)

@torch.inference_mode()
def extract(pair,parts,decoder=M.decode):
    net,ops=pair
    outputs=net(*encode(parts,ops,'cpu'),confidence=True)
    predictions=[]; minima=[]
    for part,(meta,idx,ed,mode,probs) in zip(parts,zip(*(v.tolist() for v in outputs))):
        pred=decoder(part,ops,(meta,idx,ed,mode))
        predictions.append(pred)
        minima.append([min((p for p,v in zip(ps,lexical(c)) if v not in (None,'')),default=0.)
                       for c,ps in zip(pred['cards'],probs)])
    return predictions,minima

def lost_words(question,queries):
    # Compare the actual decoded content, including the premise and speaker.
    words={v for c in queries for v in M.lex(c) if v}
    lemmas={parse(w).normal_form for w in words}
    times={c['time'] for c in queries}
    neg=any(a['neg'] for c in queries for a in (c['claim'],c['premise']))
    lost=[]
    for word in M.TOKEN.findall(question):
        if re.fullmatch(r'\d+:\d+',word):
            h,m=map(int,word.split(':'))
            if 60*h+m not in times:lost.append(word)
            continue
        if not word.isalnum():continue
        form=parse(word)
        if word.lower() in {'не','нет','ни'}:
            if not neg:lost.append(word)
        elif form.tag.POS not in {'PREP','CONJ','PRCL','INTJ'}:
            if form.normal_form not in lemmas:lost.append(word)
    return lost

def checks(question,predictions,minima,threshold):
    cards=[c for p in predictions for c in p['cards']]
    lost=lost_words(question,predictions[-1]['cards'])
    degenerate=any(a['subject'] and a['subject'].casefold()==a['value'].casefold()
                   for c in cards for a in (c['claim'],c['premise']))
    score=min((min(v,default=0.) for v in minima),default=0.)
    failed=[k for k,v in [('coverage',lost),('degenerate',degenerate),('confidence',score<=threshold)] if v]
    return dict(failed=failed,lost=lost,score=score,threshold=threshold,card_minima=minima)

@lru_cache(None)
def threshold():
    return json.loads(cfg.read_text())['threshold']

def calibrate():
    torch.set_num_threads(2)
    rows=load('val.jsonl')
    pair=restore(True)
    preds,scores=extract(pair,[dict(text=r['text'],previous=r['previous']) for r in rows])
    good=[]
    for r,p,ss in zip(rows,preds,scores):
        hit=list(map(lexical,p['cards']))==list(map(lexical,r['cards']))
        good.append((min(ss,default=0.),hit))
    pos=sum(h for _,h in good)
    neg=len(good)-pos
    assert pos and neg
    grid=[]
    for i in range(1,100):
        t=i/100
        tp=sum(h and s>t for s,h in good)
        tn=sum(not h and s<=t for s,h in good)
        grid.append(dict(threshold=t,tp=tp,tn=tn,balanced_accuracy=(tp/pos+tn/neg)/2))
    # Break ties toward better recall, then the smallest threshold.
    best=max(grid,key=lambda x:(x['tp']*neg+x['tn']*pos,x['tp']))
    result=dict(**best,positive=pos,negative=neg,val_sha256=hashlib.sha256(Path('val.jsonl').read_bytes()).hexdigest())
    print(result)
    cfg.write_text(json.dumps(dict(**result,grid=grid),indent=2))
if __name__=='__main__':calibrate()
