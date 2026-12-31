"""Transport constraints. These observations apply to one session, never to the ontology."""
import re
from graph import MOVE, CAN

REPAIR={"починить","отремонтировать","ремонтировать"}
REFLEXIVE={"помыться":"помыть","вымыться":"вымыть","постричься":"постричь","подстричься":"подстричь"}
EXCLUDE=re.compile(r"\bбез (?:него|неё|нее|них)\b")
PRONOUN=re.compile(r"\bна (?:нём|нем|ней|них)\b")
FAULT=r"(?:сломан[а-яё]*|поломан[а-яё]*|неисправ[а-яё]*|сломал[асьия]+|поломал[асьия]+)"
FLAT=r"(?:спущен[а-яё]*|спустил[оаи]?|прокол[а-яё]*|сдул[а-яё]*)"

def alternatives(values):
    items=list(values)
    if len(items)<3:
        return " или ".join(items)
    return ", ".join(items[:-1])+" или "+items[-1]


def inspect(planner,words,source,target=None):
    """Bind a condition only to a unique carrier, or the theme of this request."""
    g=planner.world
    names={planner.lang.word(t) for t in words if g.isa(planner.lang.word(t),"транспорт")}
    if len(names)>1 or (target and names and target not in names):
        return False
    x=next(iter(names),target)
    if not x or not g.isa(x,"транспорт"):
        return False
    s=" ".join(words)
    if set(words)&{"если","вроде","возможно","ли","кажется","якобы","может","раньше","вчера","говорят","сказали"}:
        return False
    if "не заводится" in s or "не заводится" in s.replace(" больше "," ") or "не на ходу" in s or "не едет" in s:
        state="no"
    elif re.search(r"\b"+FLAT+r"\b",s) and any(t.startswith(("колес","колёс","шин","покрыш")) for t in words):
        state="flat"
    elif re.search(r"\b"+FAULT+r"\b",s) or "не работает" in s:
        # A fault, even a named component, does not say if the vehicle can move.
        state="uncertain"
    elif "на ходу" in s or "исправен" in s or "исправна" in s or "исправно" in s:
        if "не" in words:
            return False
        state="yes"
    else:
        return False
    old=planner.memory.motion.get(x)
    if state=="uncertain" and old and old[0] in ("no","flat"):
        return True
    planner.memory.motion[x]=(state,source)
    return True

def activity(lang,choice,methods):
    s=" ".join(choice)
    if EXCLUDE.search(s):
        return "без предмета",None
    if re.search(r"\b(?:вызвать|позвать|заказать|пригласить|вызову)\b",s) or s in ("мастера","эвакуатор"):
        for noun in ("мастера","эвакуатор"):
            if noun in choice:
                return "вызвать "+noun,None
    if "рядом" in choice and any(t.startswith(("вест","вед","кат","покат","провест")) for t in choice):
        return "вести рядом",None
    if PRONOUN.search(s) or "своим ходом" in s or re.search(r"\bсамоходом\b",s):
        return "своим ходом",None
    acts=list(lang.spans(choice,methods))
    if len(acts)==1:
        _,j,action=acts[0]
        return action,choice[j] if j<len(choice) else None
    if any(w in choice for w in ("поехать","ехать","доехать","поеду","доеду")) and "на" not in choice:
        return "своим ходом",None
    return None,None

def plan(p,goal,requirement,options,tokens,end,reflexive,unbound):
    from plan import best, Answer, unknown, missing, PREP, IS
    g,lang=p.world,p.lang
    places={lang.word(t) for i,t in enumerate(tokens) if i and tokens[i-1] in PREP-{"у"} and g.isa(lang.word(t),"место")}
    repair=goal in REPAIR
    while end<len(tokens) and re.fullmatch(FAULT,tokens[end]):
        end+=1
    pronouns={"его","её","ее","их"}
    direct=end<len(tokens) and tokens[end] in pronouns
    before=end>=2 and tokens[end-2] in pronouns
    if not reflexive and (direct or before):
        referents=set(p.memory.where)|set(p.memory.motion)|set(p.memory.broken)
        if len(referents)!=1:
            return unknown("Уточните, какой предмет имеется в виду?")
        name=next(iter(referents))
        tokens=tokens[:end]+[lang.form(name,"accs")]+tokens[end+int(direct):]
    if not reflexive and (end>=len(tokens) or tokens[end] in PREP):
        return unknown("Над каким предметом нужно выполнить действие?")
    obj="человек" if reflexive else lang.word(tokens[end])
    surface="себя" if reflexive else tokens[end]
    if not any(g.isa(obj,x) for x in ("предмет","живое существо")):
        nouns=[q for q in lang.morph.parse(surface) if q.tag.POS=="NOUN"]
        if nouns:
            name=nouns[0].normal_form
            return missing(IS,name,f"Не знаю класс «{name}». Что это за предмет или живое существо?",
                           ("предмет","живое существо"))
        return unknown("Что именно нужно доставить?")
    if len(places)>1 or (not places and not repair):
        return unknown("Где именно нужно выполнить действие?")
    dst=next(iter(places),None)
    prefix=[f"цель — {goal} {surface}"]
    if dst:
        prefix.append(lang.presence(obj,dst))
        if obj in p.memory.where:
            where,source,phrase=p.memory.where[obj]
            if where==dst and phrase.split()[0]==lang.place(dst).split()[0]:
                return Answer("уже на месте","fact",tuple(prefix+["из разговора — «"+source+"»"]),(requirement,))
    else:
        prefix.append("для ремонта нужны предмет и мастер в одном месте")
    if not 1<=len(options)<=3:
        return unknown(*prefix,"Какие способы доставки сравнить?")
    if unbound:
        for words,source in unbound:
            if not inspect(p,words,source,obj):
                return unknown(*prefix,"К какому предмету относится неисправность?")
    if any(re.fullmatch(FAULT,t) for t in tokens[:end+1]):
        inspect(p,tokens[:end+1]," ".join(tokens[:end+1]),obj)
    if p.confirmation and p.confirmation[0]=="choice":
        options=[p.confirmation[1].split()]
    if p.confirmation and p.confirmation[0]==obj:
        state=p.confirmation[1]
        p.memory.motion[obj]=(state,{"yes":obj+" на ходу","no":obj+" не на ходу",
                                   "flat":"спущено колесо — "+obj}[state])
    state,source=p.memory.motion.get(obj,("unspecified",""))
    if source:
        prefix.append("из разговора — «"+source+"»")
    elif repair and g.isa(obj,"транспорт"):
        prefix.append("ремонт может быть связан с неисправностью транспорта")
    methods={e.head for e in g.edges if e.rel==MOVE and (e.head.startswith("на ") or e.head=="пешком" or
             any(q.tag.POS=="INFN" for q in lang.morph.parse(e.head)))}
    paths={}
    blocked=[]
    pending=[]
    unattached=[]
    other_objects={lang.word(t) for opt in options for t in opt if lang.word(t)!=obj and g.isa(lang.word(t),"предмет")}
    for opt in options:
        action,arg=activity(lang,opt,methods)
        if action=="без предмета":
            if other_objects or reflexive:
                return unknown(*prefix,"Какой предмет вы хотите оставить?")
            prefix.append(f"без предмета «{obj}» переместится только человек")
            continue
        if action=="своим ходом":
            if not g.isa(obj,"транспорт") or other_objects:
                return unknown(*prefix,"На чём именно собираетесь ехать?")
            action="на "+lang.form(obj,"loct")
        if not action and any(t=="на" and lang.word(next_word)==obj for t,next_word in zip(opt,opt[1:])) and g.isa(obj,"транспорт"):
            action="на "+lang.form(obj,"loct")
        if not action:
            # Unrecognised actions are never silently taken as failed alternatives.
            verbs=[t for t in opt if t not in (goal,*REFLEXIVE) and
                   any(q.tag.POS=="INFN" for q in lang.morph.parse(t))]
            for verb in verbs:
                # A verb with an explicit, different patient cannot establish
                # delivery of the target. Don't solicit a generic link for it.
                after=opt[opt.index(verb)+1:]
                nouns=[w for w in after if lang.nominal(w,{"accs"})]
                if not nouns or lang.word(nouns[0])==obj:
                    unattached.append(verb)
            continue
        if action=="вызвать мастера":
            if repair and not dst:
                path=p.path(action,MOVE,"мастер")
                skill=p.path("мастер",CAN,"ремонтировать")
                if path and skill:
                    paths[action]=path+skill
            else:
                blocked.append("вызов мастера не доставляет сам предмет в указанное место")
            continue
        if action.startswith("на ") or action=="пешком":
            vehicle=lang.word(action.split()[1]) if action.startswith("на ") else None
            path=p.path(action,MOVE,obj)
            if vehicle==obj:
                if state in ("no","flat") or vehicle in p.memory.broken:
                    blocked.append("своим ходом ехать нельзя по указанному состоянию")
                    continue
                if state!="yes":
                    return missing("ride",obj,f"На ходу ли {obj}? Можно ли ехать своим ходом?",(),*prefix)
                if not path:
                    pending.append(action)
            if vehicle and p.memory.motion.get(vehicle,("",))[0] in ("no","flat","uncertain"):
                continue
            if path:
                paths[action]=path
            elif action=="пешком" and p.path(action,MOVE,"человек"):
                prefix.append("пешком доберётся человек, доставка предмета не доказана")
            continue
        if arg and lang.word(arg)!=obj and arg not in {"его","её","ее","их","с","в","до","к","на","самому","самой"}:
            continue

        if action=="вести рядом" and state=="flat":
            blocked.append("со спущенным колесом возможность катить не подтверждена")
            continue
        if action=="нести" and g.isa(obj,"автотранспорт"):
            continue
        path=best((e,)+parents for y,parents in g.parents(obj)
                  for e in g.links(action,MOVE) if e.tail==y)
        if not path and arg and lang.word(arg)==obj:
            pending.append(action)
        if path:
            name=action if action in {"нести","вести рядом","вызвать эвакуатор"} else action+" "+surface
            paths[name]=path
    if unattached or pending:
        names=tuple(dict.fromkeys(unattached+pending))
        return missing(MOVE,obj,f"Не знаю, что перемещает «{obj}». Какое действие это делает из вариантов «{'», «'.join(names)}»?",names,*prefix)
    if len(paths)!=1:
        if paths:
            return missing("choice",obj,"Подходят несколько способов. Какой выбрать — "+alternatives(paths)+"?",tuple(paths),*prefix)
        other_methods=[]
        if g.isa(obj,"ручной транспорт"):
            if state!="flat":
                other_methods.append("вести рядом")
            other_methods.append("нести")
        if g.isa(obj,"автотранспорт"):
            other_methods.append("вызвать эвакуатор")
        if repair and not dst:
            other_methods.append("вызвать мастера")
        if other_methods:
            return missing("choice",obj,"Рассмотреть другие способы — "+alternatives(other_methods)+"?",
                           tuple(other_methods),*prefix,*blocked)
        return unknown(*prefix,*blocked,"Как доставить сам предмет?")
    value,path=next(iter(paths.items()))
    if value=="вызвать мастера":
        prefix.append("доставить мастера к предмету — "+value)
        caveat="возможен выезд и ремонт на месте."
    else:
        prefix.append(f"способ доставить {surface} — {value}")
        caveat={"нести":"предмет по силам перенести.",
                "вести рядом":"колёса свободно катятся, предметом можно управлять вручную.",
                "вызвать эвакуатор":"эвакуатор доступен и подходит для этого транспорта."}.get(value,
                "предмет ещё не на месте и выбранный способ доступен.")
    if not dst and value!="вызвать мастера":
        caveat+=" Предполагается, что предмет нужно доставить в пункт ремонта."
    return Answer(value,"guess",tuple(prefix),(requirement,)+path,caveat)
