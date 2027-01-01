"""Fixed independent checks, never read by train_intent.py."""
import argparse
import csv
import json
import hashlib
from collections import Counter
from pathlib import Path

from dialog_document import sentences
from intent_head import LABELS,Intent,normalize,eligible
from train_intent import authored,metrics,unique,batches,OUTPUT,POINTER,BASE,DATA,Encoder


def ordinary():
    for split in ("val","val2"):
        for row in map(json.loads,(POINTER/(split+".jsonl")).read_text().splitlines()):
            yield row["text"],0,split
    public=DATA/"exam-run"
    for label in ("","new_topics-","conversational-","dialog_30-","dialog_10-"):
        path=public/(label+"unified-baseline.jsonl")
        for row in map(json.loads,path.read_text().splitlines()):
            for turn in row.get("turns",row.get("facts",[])+row.get("questions",[])):
                yield turn["text"],0,"dialog"
    texts=public/"unified/texts"
    for row in json.loads((texts/"short.json").read_text()):
        for sent in sentences((texts/(row["name"]+".txt")).read_text()):
            yield sent,0,"short"
        for q,_ in row["gold"]:
            yield q,0,"short"
    for n in (1,2):
        group=public/"long"
        for sent in sentences((group/f"text{n}.txt").read_text()):
            yield sent,0,"long"
        with (group/f"questions{n}.tsv").open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f,delimiter="\t"):
                yield r["вопрос"],0,"long"


def evaluate(folder):
    import torch
    weights=folder/"head.pt"
    state=torch.load(weights,map_location="cpu",weights_only=True)
    assert state["encoder"]==hashlib.sha256(BASE.read_bytes()).hexdigest()
    head=Intent(Encoder(),weights)
    seen=set()
    for name in ("train","calibration"):
        for row in map(json.loads,(folder/(name+".jsonl")).read_text().splitlines()):
            key=normalize(row["text"])
            assert key not in seen
            seen.add(key)
    rows=unique(authored("check"),seen)
    rows+=unique(ordinary(),seen)
    preds=[LABELS.index(p) for batch in batches(rows)
           for p in head.predict([r[0] for r in batch])]
    counts=metrics(rows,preds)
    print(json.dumps(counts,ensure_ascii=False,indent=2))
    print(Counter(src for _,_,src in rows))
    print("unseen hand-written",sum(y!=0 for _,y,_ in rows),"accepted",sum(p==y!=0 for p,(_,y,_) in zip(preds,rows)))
    print("other passed through classifier",sum(not y and eligible(t) for t,y,_ in rows))
    errors=[]
    with (folder/"check.jsonl").open("w") as f:
        for (text,y,src),p in zip(rows,preds,strict=True):
            record=dict(text=text,label=LABELS[y],source=src,prediction=LABELS[p])
            f.write(json.dumps(record,ensure_ascii=False)+"\n")
            if p and p!=y:
                errors.append(record)
    print("wrong chat",len(errors),errors[:10])
    if counts["other"]["wrong_chat"]:
        raise SystemExit("Есть ложные срабатывания на обычных фразах")


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--model",type=Path,default=OUTPUT)
    evaluate(ap.parse_args().model)
