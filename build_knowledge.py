"""Build an indexed offline Card store from a small, revisioned Wikidata extract."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3
import tempfile

LIMIT = 10000
ROOT = Path(__file__).resolve().parent
COUNTRY, CITY, ANIMAL = "Q6256","Q515","Q729"
TYPES = {COUNTRY:COUNTRY, "Q3624078":COUNTRY, CITY:CITY, "Q1549591":CITY, "Q5119":CITY, "Q200250":CITY, "Q51929311":CITY}
RUSSIAN = re.compile(r"[А-Яа-яЁё]+(?:[ -][А-Яа-яЁё]+)*")

def key(text):
    return "-".join(text.casefold().replace("ё","е").split())

def valid(text):
    return bool(text and RUSSIAN.fullmatch(text) and len(key(text).encode())<96)

def forms(morph,label):
    """Index inflections of the full label, without merging different items."""
    yield label
    words=label.split()
    if label.isupper():
        return
    if len(words)==2:
        adjective,noun=words
        for case in ("gent","datv","accs","ablt","loct"):
            pair=[]
            for w,poses in ((adjective,("ADJF","PRTF","NOUN")),(noun,("NOUN",))):
                p=next((v for v in morph.parse(w) if v.tag.POS in poses and v.tag.case=="nomn"),None)
                changed=p and p.inflect({case})
                if changed:
                    pair.append(changed.word)
            if len(pair)==2:
                yield " ".join(pair)
    if len(words)>1:
        return
    parses=[p for p in morph.parse(label) if p.is_known and p.tag.POS in ("NOUN","ADJF","PRTF")
            and p.tag.case=="nomn" and "Abbr" not in p.tag]
    if not parses:
        return
    p=max(parses,key=lambda p:("Geox" in p.tag,p.score))
    for f in p.lexeme:
        if f.tag.POS!=p.tag.POS or not f.tag.case:
            continue
        if label[0].isupper() and p.tag.number!=f.tag.number:
            continue
        yield f.word

def build(rows,db):
    import pymorphy3
    items={r["id"]:r for r in rows}
    stats=Counter()
    names=Counter(key(x["ru"]) for x in rows)
    # Each row is one selected claim, including rejected candidates. Never
    # infer a relation from the seed list, descriptions or a Wikipedia title.
    edges=[]
    for s,x in items.items():
        for prop,targets in x["claims"].items():
            # Decide uniqueness before qualifier filtering: dropping one of
            # several current values must not make another one look unique.
            live=[(o,r) for o,r,q,_ in targets if r!="deprecated" and "P582" not in q]
            best={o for o,r in live if r=="preferred"} or {o for o,r in live}
            for o,rank,quals,guid in targets:
                if rank=="deprecated" or "P582" in quals:
                    stats["expired"]+=1
                elif (any(k in quals for k in ("P1480","P2241","P585","P3831","P459:Q712144","P5102:Q712144"))
                      or ("P518" in quals and "P518:Q129319315" not in quals)):
                    stats["qualified"]+=1
                elif prop in ("P36","P17") and rank!="preferred" and any(
                        r=="preferred" and "P582" not in q for _,r,q,_ in targets):
                    stats["rank"]+=1
                elif prop in ("P36","P17") and len(best)>1:
                    stats["multiple"]+=1
                elif not o or o not in items or not valid(x["ru"]) or not valid(items[o]["ru"]):
                    stats["label_or_outside"]+=1
                elif names[key(x["ru"])]>1 or names[key(items[o]["ru"])]>1:
                    stats["ambiguous"]+=1
                elif s==o or key(x["ru"])==key(items[o]["ru"]):
                    stats["degenerate"]+=1
                else:
                    edges.append((s,prop,o,guid))
    # Keep taxonomic edges only when they reach Animalia. One shortest
    # verified route per taxon avoids circular and competing classifications.
    dist={ANIMAL:0}
    path={}
    for _ in range(29):
        old=dist.copy()
        for s,p,o,guid in edges:
            if p in ("P279","P171") and o in old and old[o]+1<dist.get(s,99):
                dist[s]=old[o]+1
                path[s]=guid
        if old==dist:
            break
    mapped={}
    for s,p,o,guid in edges:
        if p=="P31":
            group=TYPES[o]
            if group!=o:
                # Only simplify a type through an actual supplied subclass link.
                if not any(a==o and b=="P279" and c==group for a,b,c,_ in edges):
                    stats["unverified_type"]+=1
                    continue
            kind,rel,target="m","",group
        elif p in ("P171","P279"):
            if s in TYPES and TYPES[s]==o:
                kind,rel,target="b","",o
            elif path.get(s)!=guid:
                stats["outside_or_alternative"]+=1
                continue
            else:
                kind,rel,target="b","",o
        elif p in ("P36","P17"):
            kind,rel,target="r",("столица" if p=="P36" else "страна"),o
        else:
            raise ValueError(p)
        ident=(s,kind,rel,target)
        if ident in mapped:
            stats["duplicate"]+=1
        else:
            mapped[ident]=(p,guid,o)
    # No unique answer when a country has several seats, or a city has
    # conflicting current countries. Only use explicit P17 in this direction.
    counts=Counter((s,r) for s,k,r,o in mapped if k=="r")
    countries={s for s,k,r,o in mapped if k=="m" and o==COUNTRY}
    cities={s for s,k,r,o in mapped if k=="m" and o==CITY}
    cards=[]
    for (s,k,r,o),(prop,guid,raw) in mapped.items():
        if k=="r" and counts[s,r]!=1:
            stats["multiple"]+=1
            continue
        if (r=="столица" and s not in countries) or (r=="страна" and
                (o not in countries or s not in cities)):
            stats["unverified_type"]+=1
            continue
        cards.append((s,k,r,o,guid,prop,raw))
    if not 0<len(cards)<=LIMIT:
        raise ValueError("invalid slice size")
    used={v for c in cards for v in (c[0],c[3])}
    db.executescript("""
    CREATE TABLE entity(id TEXT PRIMARY KEY, name TEXT UNIQUE, label TEXT, class INTEGER, rev INTEGER);
    CREATE TABLE word(word TEXT, entity TEXT, whole INTEGER, PRIMARY KEY(word,entity,whole)) WITHOUT ROWID;
    CREATE TABLE fact(s TEXT,k TEXT,p TEXT,o TEXT,statement TEXT,prop TEXT,raw TEXT,
                      PRIMARY KEY(s,p,o,k)) WITHOUT ROWID;
    CREATE INDEX reverse_fact ON fact(o,p,s);
    """)
    morph=pymorphy3.MorphAnalyzer()
    for q in sorted(used):
        x=items[q]
        label=x["ru"]
        db.execute("INSERT INTO entity VALUES(?,?,?,?,?)",
                   (q,key(label),label,x.get("class",False),x["rev"]))
        for name in [label,*x.get("aliases",[])]:
            if not valid(name):
                continue
            for term in set(forms(morph,name)):
                db.execute("INSERT OR IGNORE INTO word VALUES(?,?,1)",(key(term),q))
            for word in name.split():
                db.execute("INSERT OR IGNORE INTO word VALUES(?,?,0)",(key(word),q))
    db.executemany("INSERT INTO fact VALUES(?,?,?,?,?,?,?)",cards)
    stats["kept"]=len(cards)
    assert sum(stats.values())==sum(len(v) for x in rows for v in x["claims"].values())
    db.execute("CREATE TABLE stats(reason TEXT PRIMARY KEY, n INTEGER)")
    db.executemany("INSERT INTO stats VALUES(?,?)",stats.items())
    db.commit()
    return stats

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--input",type=Path,default=ROOT/"data/wikidata.jsonl")
    ap.add_argument("--output",type=Path,default=ROOT/"knowledge.sqlite3")
    args=ap.parse_args()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        file=Path(tmp)/"knowledge.db"
        db=sqlite3.connect(file)
        print(dict(build([json.loads(l) for l in args.input.read_text().splitlines()],db)))
        db.close()
        file.replace(args.output)
