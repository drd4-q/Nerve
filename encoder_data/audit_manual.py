"""Independent, manually aligned test fixtures. No text parser supplies the labels."""
from audit_fields import AI, OUT, ui, M, json, Counter, encode, enc, guard, ops, fields, restore, probe, keys, diff


def compile_row(text, specs):
    row=dict(text=text,previous="",cards=[],positions=[],annotations=[],_ptr=[],
             mode="question" if text.endswith("?") else "statement")
    words=[w.lower() for w in M.toks(row)]
    def anchor(slot):
        surface,_,lemma=slot.partition(":")
        surface,_,occurrence=surface.partition("#")
        ids=[i for i,w in enumerate(words) if w==surface]
        return ids[int(occurrence or 1)-1],lemma or surface

    if len(specs)>3:
        raise ValueError("Больше трёх событий")
    for spec in specs:
        s,v,o,*tags=spec.split()
        if s=="-":raise ValueError("Безличное событие и наречное место")
        subject,u=anchor(s)
        verb,a=anchor(v.lstrip("!"))
        obj,val=anchor(o) if o!="-" else (0,"")
        mode="RELATION" if obj else "PROPERTY"
        c=M.card(M.atom(mode,u,val or a,v.startswith("!"),a if obj else ""))
        row["cards"].append(c)
        row["_ptr"].append([subject,verb if obj else 0,obj or verb,0,0,0,0])
        ex,loc={},{}
        row["positions"].append(loc)
        row["annotations"].append(ex)
        seen=set()
        for tag in tags:
            k,z=tag.split("=")
            if k in seen:
                raise ValueError({"t":"Два времени в одном событии","a":"Два дополнительных участника",
                                  "q":"Два искомых поля"}[k])
            seen.add(k)
            if k=="mode":raise ValueError("Вопрос и утверждение в одной реплике")
            if k in ("duration","owner","quant"):
                raise ValueError({"owner":"Связь принадлежности внутри события",
                                  "duration":"Длительность","quant":"Квантор"}[k])
            if k=="c":
                h,m=map(int,z.split(":"))
                c["time"]=60*h+m
                ex["clock"]=z
                assert z in words
            elif k in ("t","g","q"):
                ex[{"t":"relative","g":"governed","q":"query"}[k]]=z
                if "_" in z:raise ValueError("Составное вопросительное поле")
                loc[{"t":"time","g":"governed","q":"query"}[k]]=anchor(z)[0]
            elif k in ("a","l"):
                role,slot=z.split(",")
                ix,n=anchor(slot)
                if k=="a":
                    ex["participant"]=dict(role=role,object=n)
                    loc["arg"]=ix
                    if "/" in role:loc["arg_prep"]=anchor(role.split("/")[0])[0]
                else:
                    ex["place"]=dict(relation=role,object=n)
                    loc["site"]=ix
                    loc["site_prep"]=anchor(role)[0]
            elif k in ("x","j"):
                loc["adv" if k=="x" else "adj"]=anchor(z)[0]
                ex.setdefault("residual",[]).append(z)
            else:raise AssertionError(tag)
    return row


def audit():
    fixture=(AI/'encoder_data/manual100.txt').read_text().splitlines()
    tests=[]
    lines=[]
    backend=ui.Backend(AI/'nerve',False)
    for line in fixture:
        if line.startswith("["):
            group=line[1:-1]
            continue
        text,spec=line.split("|")
        record=dict(group=group,text=text,spec=spec,status="",reason="")
        tests.append(record)
        try:
            row=compile_row(text,spec.split(";"))
            y,p,e,m,x=[t[0].tolist() for t in encode([row],ops,'cpu',training=True)[-5:]]
            enc.pair=(y,[[max(0,i) for i in pp] for pp in p],
                      [[max(0,i) for i in ee] for ee in e],m,x)
            d=enc.pointer(text,"")
            expected=[fields(dict(mode=row["mode"],cards=[c],annotations=ex))
                      for c,ex in zip(row["cards"],row["annotations"],strict=True)]
            record["gold"]=expected
            record["commands"]=[]
            for cmd,rest in zip(d.lines,d.descriptions(),strict=True):
                wire=keys.command(cmd)
                if rest:wire=wire[:2]+"~"+",".join(rest)+" "+wire[2:]
                record["commands"].append(wire)
                lines.append(wire)
            d.guard=guard
            try:d.preview(backend,d.lines,show=False)
            except ValueError as err:record["guard"]=str(err)
        except ValueError as err:
            record.update(status="format",reason=str(err))
    assert not backend.close()
    assert len(tests)==len({r["text"] for r in tests})==100
    replies=iter(probe(lines))
    for test in tests:
        if test["status"]:continue
        actual=[restore(next(replies)) for _ in test["commands"]]
        test["actual"]=actual
        mismatch=[diff(a or {},b) for a,b in zip(actual,test["gold"],strict=True)]
        if any(mismatch):
            test.update(status="loss",reason=mismatch)
        elif test.get("guard"):
            test.update(status="guard",reason=test["guard"])
        else:test["status"]="ok"
    assert next(replies,None) is None
    (OUT/'manual100.jsonl').write_text(''.join(json.dumps(t,ensure_ascii=False)+'\n' for t in tests))
    print(Counter((r['group'],r['status']) for r in tests))
    for i,r in enumerate(tests,1):
        if r["status"]!="ok":print(i,r["status"],r["text"],r["reason"])

if __name__=="__main__":
    audit()
