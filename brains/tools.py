"""Tool search and comparison. Weight is evidence strength, never utility."""
import re
from graph import AT, CAN, Edge
from personal import TEXT
from pathlib import Path

def criteria():
    for line in Path(__file__).with_name("criteria.tsv").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        skill,material,criterion,tool,weight=line.split("\t")
        yield Edge(tool,f"{skill} · {material}",criterion,float(weight),"условие задачи")

def noun(lang,token):
    if lang.word(token) in lang.vocab:
        return lang.word(token)
    analyses=lang.morph.parse(token)
    return next((p.normal_form for p in analyses if p.tag.POS=="NOUN"),token)

def option(lang,words):
    # The contrasted nouns come after the task itself, even in a single sentence.
    for t in reversed(words):
        if lang.morph.parse(t)[0].tag.POS=="NOUN" or lang.word(t) in lang.vocab:
            return noun(lang,t)
    return None

def parse_reply(lang,reply):
    parts=re.split(r"\s*(?:,|\bи\b|\bили\b|\bлибо\b)\s*",reply)
    return tuple(option(lang,x.split()) for x in parts) if len(parts)>1 else ()

def criterion(lang,words):
    # Keep unsupported criteria unresolved. Do not infer one from "лучше".
    if set(words) & {"не","без","нет","никакой","неважно"}:
        return set()
    forms={p.normal_form for t in words for p in lang.morph.parse(t)
           if p.tag.POS in ("ADJF","ADJS","ADVB","COMP","NOUN")} | set(words)
    if forms & {"ровно","ровность"}:
        forms.add("ровный")
    return forms

def choose(p,goal,requirement,options,tokens,end,*,direct=None,names=()):
    from plan import Answer, Gap, UNKNOWN, unknown, missing
    g,lang=p.world,p.lang
    need=requirement.head if requirement else goal
    prefix=[f"цель — {goal}"]
    if requirement:
        prefix.append("нужно уметь "+need)
    explicit=names
    hint=[]
    selected=None
    if len(options)==1 and "и" in options[0]:
        c=options[0]
        pos=c.index("и")
        if pos>0 and pos+1<len(c) and g.isa(lang.word(c[pos-1]),"предмет") and g.isa(lang.word(c[pos+1]),"предмет"):
            options=[c[:pos],c[pos+1:]]
    if len(options)>1 and not p.confirmation:
        explicit=tuple(option(lang,c) for c in options)
        if not all(explicit):
            return missing("tools",goal,"Какие средства вы имели в виду?",(),*prefix)
    if p.confirmation and p.confirmation[0]=="tools":
        explicit,hint,selected=p.confirmation[1:]
    # When a bare follow-up names a criterion, compare only the alternatives
    # actually under discussion. The patient is never itself a tool candidate.
    material=next((lang.word(t) for t in tokens[end:] if g.isa(lang.word(t),"материал")),None)
    scope=f"{need} · {material}"
    scoped={e.head for e in g.edges if e.rel==scope and e.tail=="подходит"}
    if direct is not None:
        scoped=set()
        tools=list(dict.fromkeys(explicit)) if explicit else sorted(direct)
    elif explicit:
        tools=list(dict.fromkeys(explicit))
    else:
        tools=sorted({e.head for e in g.inc.get((need,CAN),())
                      if (g.isa(e.head,"предмет") or (e.origin==TEXT and not g.isa(e.head,"живое существо")))
                      and (not scoped or e.head in scoped)})
    available=[x for x in tools if x not in p.memory.broken]
    for x in tools:
        if x in p.memory.broken:
            prefix.append(f"исключаю «{x}» (из разговора — «{p.memory.broken[x]}»)")
    if direct is not None:
        paths={x:tuple(direct[x]) for x in available if x in direct}
        if not paths:
            return unknown(*prefix,"Не знаю подходящего доступного варианта.")
    else:
        paths={x:path for x in available if (path:=p.path(x,CAN,need))}
    if not paths:
        if tools and not available:
            return unknown(*prefix,"Все названные средства недоступны. Что ещё можно взять?")
        new=next((x for x in available if x not in lang.vocab),None)
        if new:
            return missing(IS,new,f"Не знаю, что такое «{new}». К какому классу относится этот предмет?",
                           ("предмет",),*prefix)
        return missing(CAN,need,f"Какой предмет умеет выполнять действие «{need}»?",available,*prefix)
    if not explicit and scoped:
        paths={x:path+tuple(e for e in g.links(x,scope) if e.tail=="подходит") for x,path in paths.items()}
    # Require an explicit, scoped basis for a preference. If there are two
    # matching candidates, neither is automatically better.
    base=(requirement,) if requirement else ()
    if len(paths)>1:
        wanted=criterion(lang,hint or tokens)
        found=[e for x in paths for e in g.links(x,scope) if e.tail!="подходит" and e.tail in wanted]
        if selected in paths:
            paths={selected:paths[selected]}
            prefix.append("по вашему выбору")
        elif len(found)==1:
            e=found[0]
            prefix.append(f"для материала «{material}» учтён признак «{e.tail}»")
            paths={e.head:paths[e.head]+(e,)}
        else:
            reason="Не знаю, какой вариант лучше по такому условию." if hint else "Основания выбрать лучший вариант пока нет."
            proof=tuple(dict.fromkeys(base+tuple(e for path in paths.values() for e in path)))
            return Answer(UNKNOWN,"unknown",tuple(prefix+[reason,"Что важнее или какие средства сравнить?"]),
                          proof,gap=Gap("tools",goal,tuple(paths)))
    value,path=next(iter(paths.items()))
    other=[x for x in available if x!=value and
           (x not in direct if direct is not None else not p.path(x,CAN,need))]
    if other:
        ordinal="второй" if len(tools)==2 and tools[0]==value else "первый" if len(tools)==2 else "остальные"
        prefix.append(f"про {ordinal} не знаю — «"+"», «".join(other)+"»")
    caveat="средство исправно и подходит для этой задачи."
    if any(e.rel==AT for e in path):
        prefix.append("указано место выполнения действия")
        caveat="вам подходит тот же способ, что и в тексте."
    if any(e.rel==scope and e.tail!="подходит" for e in path):
        caveat="обычная бумага, ручная резка без направляющей. Это ориентир, точность не гарантирована."
    return Answer(value,"guess",tuple(prefix+[value]),base+path,caveat)
