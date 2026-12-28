"""Data-only audit. No model/optimizer construction or learning."""
import hashlib
import json
import random
import re
import sys
from collections import Counter
from build_dialog import BASE, OUT, parse, PREPS, NAMES, FRAMES, save, surface_prep
sys.path.insert(0,str(BASE))
import model as model
from corpus import load, memory, check_card
from tiny import encode, torch


def key(text):
    return " ".join(re.findall(r"[а-я0-9]+",text.casefold().replace("ё","е")))


def prior_texts():
    return {key(r["text"]) for src in ["train.jsonl","augment/train_mimo.jsonl","dialog500/train_mimo.jsonl"]
            for r in load(BASE/src)}


def validate(row):
    c,=row["cards"]
    check_card(c,[])
    t=model.toks(row)
    a=c["claim"]
    ptr,=row["_ptr"]
    pos=row["positions"]
    ex=row["annotations"]
    def word(k):
        return t[pos[k]].lower()
    assert set(pos.values())==set(range(2,len(t)-1)) and len(set(pos.values()))==len(pos)
    assert set(pos)<=set("s v o arg prep site adj adv neg at time particle query".split())
    assert (t[-1]=="?")== (row["mode"]=="question")
    assert ptr==[pos["s"],pos["v"] if a["action"] else 0,pos.get("o",pos["v"]),0,0,0,0]
    for v,j in zip(model.lex(c),ptr,strict=True):
        if not v:
            assert not j
        else:
            assert 2<=j<len(t)-1 and (v==t[j].lower() or
                   any(p.is_known and p.normal_form==v for p in parse(t[j]))),(v,t[j])
    assert a["subject"]==word("s")
    assert bool(a["action"])==("o" in pos)
    assert (a["action"] or a["value"])==word("v")
    assert a["neg"]==("neg" in pos)==("не" in [x.lower() for x in t])
    if a["neg"]:
        assert word("neg")=="не" and pos["neg"]+1==pos["v"]
    if "particle" in pos:
        assert word("particle")=="ли" and pos["particle"]==pos["v"]+1
    held=int(row["id"].split("-")[1])
    names=NAMES[held]
    verb=[p for p in parse(word("v")) if p.is_known and p.tag.POS=="VERB" and "past" in p.tag]
    assert verb
    subject=a["subject"]
    if subject not in ("я","ты"):
        masc=subject in ("он","кто") or subject.capitalize() in names[0].split()
        assert masc or subject=="она" or subject.capitalize() in names[1].split()
        assert any(p.tag.gender==("masc" if masc else "femn") for p in verb)
    def case_of(k,base,case):
        return [p for p in parse(word(k)) if p.is_known and p.tag.POS=="NOUN" and
                p.normal_form==base and p.tag.case==case]
    if "o" in pos and a["value"] not in ("что","кого"):
        obj=case_of("o",a["value"],PREPS[ex["governed"]] if "governed" in ex else "accs")
        assert obj,("object",word("o"),a)
        if "adj" in pos:
            assert pos["adj"]+1==pos["o"]
            assert any(p.tag.POS in ("ADJF","PRTF") and p.tag.case=="accs" and
                       p.tag.number==o.tag.number and p.tag.gender==o.tag.gender for p in parse(word("adj")) for o in obj)
    if "query" in pos:
        assert row["mode"]=="question" and pos["query"]==2
        assert ex["query"]==word("query")=={"motion":"куда","carry":"куда","source":"откуда",
                "tool":"чем","recipient":"кому","place":"где"}[row["group"]]
        assert not {"participant","place","governed"}.intersection(ex)
    if "governed" in ex:
        assert word("prep")==ex["governed"] and pos["prep"]+1==pos["o"]
    assert ("arg" in pos)==("participant" in ex)
    if "arg" in pos:
        other=ex["participant"]
        role=other["role"]
        prep,_,ending=role.partition("/")
        if ending:
            assert word("prep")==surface_prep(prep,word("arg")) and pos["prep"]+1==pos["arg"]
        assert case_of("arg",other["object"],PREPS[prep] if ending else role)
    assert ("site" in pos)==("place" in ex)
    if "site" in pos:
        prep=ex["place"]["relation"]
        assert ("в" if word("prep")=="во" else word("prep"))==prep
        assert pos["prep"]+1==pos["site"]
        case={"на":"loct","в":"loct","у":"gent","за":"ablt","под":"ablt"}[prep]
        assert case_of("site",ex["place"]["object"],case)
    assert ("prep" in pos)==bool({"governed","place"}.intersection(ex) or "/" in ex.get("participant",{}).get("role",""))
    assert ex.get("residual",[])==[t[i].lower() for k,i in sorted(pos.items(),key=lambda p:p[1]) if k in ("adv","adj")]
    if c["time"]>=0:
        assert word("at")=="в" and pos["at"]+1==pos["time"]
        assert word("time")==ex["clock"]==f'{c["time"]//60:02}:{c["time"]%60:02}'
    else:
        assert "at" not in pos and (word("time") if "time" in pos else None)==ex.get("relative")
    # Verify role combinations independently against a lexical frame.
    def compatible(frame):
        if not any(v.normal_form==frame[0] for v in verb):
            return False
        if "o" in pos and word("o") not in ("что","кого") and row["group"] not in ("meeting","motion"):
            if word("o")!=frame[-1 if row["group"]=="objects" else 1]:
                return False
        if "query" in pos:
            return True
        if row["group"]=="tool":
            return word("arg")==frame[2]
        if row["group"]=="objects":
            return word("adj")==frame[1]
        if row["group"]=="place":
            return word("site")==frame[2] and word("prep")==frame[1]
        return True
    frames=FRAMES[row["group"]]
    assert any(compatible(f) for f in (frames[-4:] if held else frames[:-4]))


def run():
    seen=prior_texts()
    ids=set()
    torch.set_num_threads(2)
    ops=torch.load(BASE/"tiny7000/model.pt",map_location="cpu",weights_only=True)["ops"]
    for name,total in [("train_mimo",3600),("reserve",400)]:
        file=OUT/(name+".jsonl")
        data=load(file)
        assert len(data)==total
        for row in data:
            assert key(row["text"]) not in seen and row["id"] not in ids
            seen.add(key(row["text"]))
            ids.add(row["id"])
            validate(row)
        for i in range(0,len(data),128):
            batch=data[i:i+128]
            assert memory(batch)==len(batch)
            # Build target tensors only. No neural network is instantiated.
            vec=encode(batch,ops,"cpu",training=True)
            for r,v in zip(batch,vec[-3][:,0].tolist(),strict=True):
                assert v[:7]==r["_ptr"][0]
                assert v[7]==(r["positions"]["time"] if r["cards"][0]["time"]>=0 else 0)
        print(name,len(data),file.stat().st_size,hashlib.sha256(file.read_bytes()).hexdigest())
        print(Counter(r["group"] for r in data),Counter(r["mode"] for r in data))
        print(Counter(k for r in data for k in r["annotations"]))
        print("neg",sum(r["cards"][0]["claim"]["neg"] for r in data),
              "pron",sum(r["cards"][0]["claim"]["subject"] in ("я","ты","он","она") for r in data))
        if name=="train_mimo":
            save(OUT/"sample30.jsonl",random.Random(57017).sample(data,30))


if __name__=="__main__":
    run()
