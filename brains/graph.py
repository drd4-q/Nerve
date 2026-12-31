"""Directed edges. The world is read-only. There is no dialogue or text input here."""
from dataclasses import dataclass
from pathlib import Path
from collections import defaultdict, deque
from itertools import product
from types import MappingProxyType

IS, LOC, CAN, NEED, MOVE = RELATIONS = ("является", "находится", "умеет", "нужно для", "перемещает")
AT = "место действия"  # Local reading graph only. Keep learned relation indices unchanged.
SUITS = "подходит для"  # Confirmed item for one task, not a general capability.
FILE = Path(__file__).with_name("world.txt")

@dataclass(frozen=True, order=True)
class Edge:
    head: str
    rel: str
    tail: str
    weight: float
    origin: str = ""

def edges(path=FILE):
    rel = None
    seen = set()
    for n, row in enumerate(path.read_text().splitlines(),1):
        row = row.partition("#")[0].strip()
        if not row:
            continue
        if row.startswith("[") and row.endswith("]") and row[1:-1] in RELATIONS:
            rel = row[1:-1]
            continue
        value, groups = row.split(maxsplit=1)
        left, right = groups.split(" | ")
        for a,b in product(left.split(","),right.split(",")):
            key = (a,rel,b)
            if not rel or not a or not b or key in seen or a==b or not 0<float(value)<=1:
                raise ValueError(f"{path}:{n} {key}")
            seen.add(key)
            yield Edge(*key,float(value))

class World:
    def __init__(self, facts):
        self.edges = tuple(sorted(facts))
        self.nodes = tuple(sorted({x for e in self.edges for x in (e.head,e.tail)}))
        out, inc = defaultdict(list), defaultdict(list)
        for e in self.edges:
            out[e.head,e.rel].append(e)
            inc[e.tail,e.rel].append(e)
        self.out, self.inc = (MappingProxyType({k:tuple(v) for k,v in d.items()}) for d in (out,inc))

    def links(self, x, r):
        return self.out.get((x,r), ())

    def parents(self, x):
        todo = deque([(x,())])
        seen = set()
        while todo:
            node, path = todo.popleft()
            if node in seen:
                continue
            seen.add(node)
            yield node,path
            for e in self.links(node,IS):
                todo.append((e.tail,path+(e,)))

    def isa(self, x, category):
        return any(y==category for y,_ in self.parents(x))

def routes():
    return tuple(edges(FILE.with_name("routes.txt")))
