"""Rank only from the visible slice. Never read the scenarios or their labels."""
from functools import lru_cache
from graph import Edge, IS, MOVE, NEED, LOC, CAN
from plan import WORDS
import torch
from links import Ranker, MODEL, digest, rank

class Proposals:
    def __init__(self,visible):
        state=torch.load(MODEL,map_location="cpu",weights_only=True)
        if state["graph"]!=digest():
            raise ValueError("Изменился граф. Нужен новый эксперимент.")
        self.g=visible
        self.nodes=state["nodes"]
        self.model=Ranker(self.nodes)
        self.model.load_state_dict(state["model"])
        self.model.eval()

    @lru_cache(maxsize=4096)
    def predict(self,h,r):
        return rank(self.model,self.g,h,r,self.nodes)[0][0]

    def __call__(self,text,language):
        tokens=WORDS.findall(text.casefold())
        mentioned={x for _,_,x in language.spans(tokens,set(self.nodes))}
        # A missing superclass may be several hops away from a queried item.
        reachable={y for x in mentioned for y,_ in self.g.parents(x)}
        for h in sorted(reachable.intersection(self.nodes)):
            for r in (IS,LOC,CAN,MOVE):
                if r in (LOC,IS) and self.g.links(h,r):
                    continue
                y=self.predict(h,r)
                if r==LOC and not self.g.isa(y,"место"):
                    continue
                yield Edge(h,r,y,0)
        for h in sorted({e.head for e in self.g.edges if e.rel==NEED and e.head in self.nodes}):
            y=self.predict(h,NEED)
            if y in mentioned:
                yield Edge(h,NEED,y,0)
