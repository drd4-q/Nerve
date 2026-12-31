"""CPU link prediction. Input files are the graph only. No natural language."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import csv
import hashlib
import json
import random
import time

import torch
from torch import nn
from graph import World, edges, RELATIONS, FILE

SEED, DIM, EPOCHS = 20261231, 16, 80
MODEL = Path(__file__).with_name("links.pt")

def split(items):
    rng = random.Random(SEED)
    train, hidden = [], []
    for r in RELATIONS:
        group = sorted(e for e in items if e.rel==r)
        rng.shuffle(group)
        n = round(len(group)/5)
        hidden.extend(group[:n])
        train.extend(group[n:])
    return World(train), tuple(hidden)

class Ranker(nn.Module):
    """Compress the other neighbours of the source, then apply one head per relation."""
    def __init__(self, nodes):
        super().__init__()
        self.ids = {x:i for i,x in enumerate(nodes)}
        n = len(nodes)
        self.project = nn.Linear(2*n + 2*len(RELATIONS), DIM)
        self.output = nn.Linear(DIM, len(RELATIONS)*n)

    def context(self, g, h, omit=None):
        n = len(self.ids)
        x = torch.zeros(2*n + 2*len(RELATIONS))
        for j,r in enumerate(RELATIONS):
            for e in g.links(h,r):
                if e!=omit:
                    x[self.ids[e.tail]] += e.weight
                    x[2*n+j] += e.weight
            for e in g.inc.get((h,r),()):
                if e!=omit:
                    x[n+self.ids[e.head]] += e.weight
                    x[2*n+len(RELATIONS)+j] += e.weight
        return nn.functional.normalize(x,dim=0)

    def forward(self, x, rel):
        hidden = torch.tanh(self.project(x))
        y = self.output(hidden).view(len(x),len(RELATIONS),-1)
        return y[torch.arange(len(x)),rel]

def fit(g, nodes):
    torch.manual_seed(SEED)
    model = Ranker(nodes)
    x = torch.stack([model.context(g,e.head,e) for e in g.edges])
    rel = torch.tensor([RELATIONS.index(e.rel) for e in g.edges])
    labels = torch.tensor([model.ids[e.tail] for e in g.edges])
    weights = torch.tensor([e.weight for e in g.edges])
    mask = torch.zeros(len(x),len(nodes),dtype=torch.bool)
    for i,e in enumerate(g.edges):
        for sibling in g.links(e.head,e.rel):
            if sibling!=e:
                mask[i,model.ids[sibling.tail]]=True
    optimizer = torch.optim.AdamW(model.parameters(),lr=.035,weight_decay=.03)
    for _ in range(EPOCHS):
        optimizer.zero_grad()
        scores = model(x,rel).masked_fill(mask,-torch.inf)
        loss = nn.functional.cross_entropy(scores,labels,reduction="none")
        ((loss*weights).sum()/weights.sum()).backward()
        optimizer.step()
    return model.eval()

@torch.no_grad()
def rank(model, g, h, r, nodes):
    banned = {e.tail for e in g.links(h,r)} | {h}
    candidates = [x for x in nodes if x not in banned]
    x = model.context(g,h).unsqueeze(0)
    out = model(x,torch.tensor([RELATIONS.index(r)]))[0].tolist()
    freq = Counter(e.tail for e in g.edges if e.rel==r)
    learned = sorted(candidates, key=lambda t:-out[model.ids[t]])
    common = sorted(candidates, key=lambda t:-freq[t])
    return learned, common, freq

def digest():
    return hashlib.sha256(FILE.read_bytes()).hexdigest()

def guess(h,r):
    state = torch.load(MODEL,map_location="cpu",weights_only=True)
    if state["graph"]!=digest():
        raise ValueError("Изменился граф. Нужен новый эксперимент.")
    g,_ = split(edges())
    nodes = state["nodes"]
    if h not in nodes or r not in RELATIONS:
        raise ValueError("Проверьте понятие и связь.")
    model = Ranker(nodes)
    model.load_state_dict(state["model"])
    return rank(model.eval(),g,h,r,nodes)[0][:3]

def measure(rows,key):
    ranks = [v[key] for v in rows]
    return dict(top1=ranks.count(1),top3=sum(x<=3 for x in ranks),
                top5=sum(x<=5 for x in ranks),mrr=round(sum(1/x for x in ranks)/len(rows),4))

def experiment(folder):
    torch.set_num_threads(1)
    world = World(edges())
    train,hidden = split(world.edges)
    assert set(train.edges).isdisjoint(hidden)
    start = time.perf_counter()
    model = fit(train,world.nodes)
    elapsed = time.perf_counter()-start
    torch.save(dict(nodes=world.nodes,graph=digest(),model=model.state_dict()),MODEL)
    rows = []
    for e in hidden:
        learned, common, freq = rank(model,train,e.head,e.rel,world.nodes)
        rows.append(dict(**asdict(e), predicted=learned[0], rank=learned.index(e.tail)+1,
                         frequent=common[0],baseline=common.index(e.tail)+1,seen=freq[e.tail]))
    results = dict(seed=SEED,epochs=EPOCHS,concepts=len(world.nodes),train=len(train.edges),
                   seconds=round(elapsed,3),parameters=sum(p.numel() for p in model.parameters()),
                   sha256=digest(),groups={})
    for r in (*RELATIONS,"все"):
        subset = [v for v in rows if r=="все" or v["rel"]==r]
        results["groups"][r]=dict(n=len(subset),unseen=sum(not v["seen"] for v in subset),
            model=measure(subset,"rank"),frequency=measure(subset,"baseline"))
    for name,records in (("hidden",rows),("train",[asdict(e) for e in train.edges])):
        with (folder/(name+".tsv")).open("w") as f:
            writer=csv.DictWriter(f,fieldnames=records[0],delimiter="\t")
            writer.writeheader()
            writer.writerows(records)
    summary=json.dumps(results,indent=2,ensure_ascii=False)
    (folder/"metrics.json").write_text(summary+"\n")
    print(summary)

if __name__=="__main__":
    import sys
    experiment(Path(sys.argv[1]))
