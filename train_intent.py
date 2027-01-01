"""Train or evaluate the intent head, entirely offline. No test inputs in fit()."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random

from dialog_encoder import DATA,Encoder
from intent_head import LABELS,Features,make_head,normalize,eligible,decide,vocabulary,supported

ROOT=Path(__file__).resolve().parent
POINTER=DATA/"pointer"
BASE=POINTER/"tiny7000/model.pt"
OUTPUT=POINTER/"intent"
SEED=7819


def authored(name):
    for line in (ROOT/"intent"/(name+".txt")).read_text().splitlines():
        if line.startswith("["):
            label=LABELS.index(line.strip("[]"))
        elif line:
            for text in line.split("|"):
                yield text,label,name


def typo(rng,text):
    positions=[i for i in range(len(text)-1) if text[i:i+2].isalpha()]
    if not positions:
        return text
    i=rng.choice(positions)
    return text[:i]+rng.choice([text[i+1],text[i]*2+text[i+1],text[i+1]+text[i]])+text[i+2:]


def unique(rows,seen):
    out=[]
    for t,y,src in rows:
        key=normalize(t)
        if key and key not in seen:
            seen.add(key)
            out.append((t,y,src))
    return out


def datasets():
    rng=random.Random(SEED)
    prior=[]
    for rel in ("train.jsonl","augment/train_mimo.jsonl"):
        for row in map(json.loads,(POINTER/rel).read_text().splitlines()):
            if eligible(row["text"]):
                prior.append((row["text"],0,"cards_"+row["mode"]))
    rng.shuffle(prior)
    prior=unique(prior,set())
    train=list(authored("train"))
    cal=list(authored("calibration"))
    seen=set()
    train=unique(train+prior[:3600],seen)
    cal=unique(cal+prior[3600:4300],seen)
    extra=[]
    # Supervise short elliptical negatives and phrases extended by factual content.
    for t,y,src in train:
        if not y and src.startswith("cards"):
            parts=normalize(t).split()
            if len(parts)>2 and rng.random()<.3:
                extra.append((rng.choice(parts),0,"fragment"))
    for name in ["Дима","врач","ученик","Антон","Иван","человек","кот","друг","сосед"]:
        for f in ["{0} сказал спасибо","{0} сказал привет",
                  "ты знаешь где {0}","что умеет {0}","кому помог {0}","{0} ответил пока"]:
            extra.append((f.format(name),0,"reported"))
    for topic in ["семью","задачу","погоду","книгу","работу","кошку","деревню","дорогу"]:
        for start in ["что ты знаешь про","что ты можешь сказать про","расскажи про","что ты можешь рассказать про"]:
            extra.append((start+" "+topic,0,"topic"))
    for text,label,source in train:
        if label:
            for _ in range(3):
                extra.append((typo(rng,text),label,"typo"))
            for starter in rng.sample(["ну","и","а","эй","ой","слушай","вот","так"],2):
                extra.append((starter+" "+text,label,"filler"))
        elif source=="train":
            extra.append((typo(rng,text),0,"typo"))
    # Mixed utterances must still reach the normal dialogue.
    for text,_,_ in prior[:500]:
        extra.append((rng.choice(["спасибо","привет","здравствуй","пока","добрый день","кстати"])+", "+text,0,"mixed"))
    train+=unique((r for r in extra if eligible(r[0])),seen)
    return train,cal


def batches(rows):
    for i in range(0,len(rows),64):
        yield rows[i:i+64]


def metrics(rows,pred):
    counts={}
    for i,name in enumerate(LABELS):
        my=[j for j,r in enumerate(rows) if r[1]==i]
        counts[name]=dict(total=len(my),correct=sum(pred[j]==i for j in my),
                          wrong_chat=sum(pred[j] not in (0,i) for j in my),
                          abstain=sum(pred[j]==0 and i!=0 for j in my))
    return counts


def fit(folder):
    import torch
    torch.manual_seed(SEED)
    folder.mkdir(parents=True,exist_ok=True)
    if (folder/"head.pt").exists():
        raise FileExistsError("Для новой головы укажите отдельную папку через --output")
    train,cal=datasets()
    digest=hashlib.sha256(BASE.read_bytes()).hexdigest()
    encoder=Encoder()
    extract=Features(encoder)
    def encode(rows):
        x,valid=zip(*(extract([t for t,_,_ in batch]) for batch in batches(rows)))
        return torch.cat(x),torch.cat(valid),torch.tensor([y for _,y,_ in rows])
    print("train",Counter(y for _,y,_ in train),"cal",Counter(y for _,y,_ in cal),flush=True)
    X,valid,y=encode(train)
    X,y=X[valid],y[valid]
    C,mask,labels=encode(cal)
    mu=X.mean(0)
    scale=X.std(0).clamp_min(.01)
    X,C=(X-mu)/scale,(C-mu)/scale
    net=make_head(X.shape[1])
    opt=torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.02)
    # Retain substantial weight on negatives even after balancing.
    weights=(len(y)/y.bincount().float()).sqrt()
    weights[0]*=1.3
    # Give the original short examples enough weight among the generated variants.
    importance=torch.tensor([3. if src=="train" and len(t.split())<=2 else
                             1.6 if src=="train" else 1. for t,_,src in train])[valid]
    schedule=torch.optim.lr_scheduler.CosineAnnealingLR(opt,T_max=36,eta_min=.0001)
    for epoch in range(36):
        for idx in torch.randperm(len(X)).split(96):
            loss=torch.nn.functional.cross_entropy(net(X[idx]),y[idx],weight=weights,reduction="none")
            loss=(loss*importance[idx]).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
        schedule.step()
    net.eval()
    with torch.no_grad():
        logits=net(C)
        known=vocabulary(extract.tok,train)
        mask &= supported(extract.tok,[t for t,_,_ in cal],logits.argmax(1),list(map(set,known)))
        raw,score=decide(logits,mask,0.)
        mistakes=mask & (raw!=labels) & (raw!=0)
        worst=float(score[mistakes].max()) if mistakes.any() else 0.
        cutoff=max(.90,1-(1-worst)*.5)
        pred=decide(logits,mask,cutoff)[0].tolist()
    print("calibration",metrics(cal,pred),"threshold",cutoff,flush=True)
    for j in mistakes.nonzero().flatten().tolist():
        print("before threshold",cal[j][0],LABELS[int(raw[j])],round(float(score[j]),5))
    assert not any(p and p!=r[1] for p,r in zip(pred,cal))
    assert not any(p.grad is not None or p.requires_grad for p in extract.net.parameters())
    assert hashlib.sha256(BASE.read_bytes()).hexdigest()==digest
    for name,rows in [("train",train),("calibration",cal)]:
        (folder/(name+".jsonl")).write_text("".join(json.dumps(dict(text=t,label=LABELS[y],source=src),ensure_ascii=False)+"\n" for t,y,src in rows))
    torch.save(dict(head=net.state_dict(),mu=mu,scale=scale,labels=LABELS,threshold=cutoff,
                    version=1,encoder=digest,known=known),folder/"head.pt")
    print("parameters",sum(p.numel() for p in net.parameters()))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=OUTPUT)
    args=parser.parse_args()
    fit(args.output)
