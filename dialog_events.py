"""Small compositional readings for event clauses, independent of the pointer model."""
import re
from dialog_time import IncompleteCard


def form(morph, word, pos, *grams):
    return next((p for p in morph.parse(word) if p.is_known and p.tag.POS==pos
                 and all(g in p.tag for g in grams)),None)


def passive(encoder, words, question):
    # Past transitive plural without a named subject, with an unambiguous
    # singular patient. Do not turn the patient into the actor.
    if len(words) in (2,3):
        for i,w in enumerate(words):
            verb = form(encoder.morph,w,"VERB","indc","perf","tran","past","plur")
            if not verb:
                continue
            neg = i>0 and words[i-1]=="не"
            rest = words[:i-int(neg)]+words[i+1:]
            if len(rest)!=1 or not form(encoder.morph,rest[0],"NOUN","sing","accs"):
                continue
            if form(encoder.morph,rest[0],"NOUN","plur","nomn"):
                continue
            obj = encoder.noun_list(rest,"accs")
            if obj:
                return f"{'?' if question else '+'} {'!' if neg else ''}p {obj[0]} impers/{w}"
    # Keep both surfaces for coverage. Canonicalization drops only a past copula.
    if len(words) not in (3,4):
        return None
    m = encoder.morph
    aux = [w for w in words if (v:=form(m,w,"VERB","indc")) and v.normal_form=="быть"]
    part = [w for w in words if form(m,w,"PRTS","pssv")]
    if len(aux)!=1 or len(part)!=1:
        return None
    verb,adj = aux[0],part[0]
    left = words.copy()
    left.remove(verb)
    left.remove(adj)
    neg = "не" in left
    if neg:
        left.remove("не")
    subject = encoder.noun_list(left,"nomn")
    if len(subject)!=1:
        return None
    if neg and words.index("не")+1 not in (words.index(verb),words.index(adj)):
        raise IncompleteCard("Уточните, к чему относится отрицание.")
    a,b = form(m,verb,"VERB"),form(m,adj,"PRTS")
    if a.tag.number!=b.tag.number or (a.tag.gender and a.tag.gender!=b.tag.gender):
        raise IncompleteCard("Проверьте согласование причастия.")
    return f"{'?' if question else '+'} {'!' if neg else ''}p {subject[0]} {verb}/{adj}"


def predicate_index(fields):
    i = 1
    while i<len(fields) and fields[i].startswith(("@","%","^")):
        i += 1
    return i


def complements(encoder, words, question, prior=None):
    """Remove one governed phrase, then parse the event with its own location."""
    if len(words)<(2 if prior else 3) or not any(form(encoder.morph,w,"VERB","indc") for w in words):
        return None
    candidates = []
    for i,w in enumerate(words):
        if w in ("к","ко") and i+1<len(words):
            dest = encoder.noun_list(words[i+1:i+2],"datv")
            if dest:
                candidates.append((i,2,"к/datv",dest[0],False))
                continue
        if w in ("из","от","с","со") and i+1<len(words):
            source = encoder.noun_list(words[i+1:i+2],"gent")
            if source and not (w in ("с","со") and encoder.noun_list(words[i+1:i+2],"ablt")):
                candidates.append((i,2,("с" if w=="со" else w)+"/gent",source[0],False))
                continue
        if w in ("в","на","под","за","с","со") and i+1<len(words):
            companion = w in ("с","со")
            case = "ablt" if companion else "accs"
            obj = encoder.noun_list(words[i+1:i+2],case)
            # Share the location parser's case choice. Abbreviations and
            # unrelated locative homonyms cannot override an accusative.
            site = None if companion else encoder.place_phrase(words[i:i+2])
            if obj and (not site or site[2].tag.case=="accs"):
                target = obj[0]
                if site and site[2].tag.animacy=="inan":
                    target = target.lower()
                candidates.append((i,2,"с" if companion else w+"/acc",target,False))
        elif w!="ли" and not (i and form(encoder.morph,words[i-1],"PREP")):
            for case in ("datv","ablt"):
                obj = encoder.noun_list([w],case)
                if not obj:
                    continue
                ambiguous = bool(encoder.noun_list([w],"accs"))
                if not ambiguous or (case=="datv" and form(encoder.morph,w,"NOUN","anim","datv")):
                    candidates.append((i,1,case,obj[0],ambiguous))
    readings = set()
    for i,n,role,target,ambiguous in candidates:
        rest = words[:i]+words[i+n:]
        what = question and rest[:1]==["что"]
        if what:
            rest = rest[1:]
        site = encoder.place_phrase(rest)
        if site and site[2].tag.case=="accs":
            if not role.endswith("/gent"):
                continue
            site = None
        reading = (encoder.at_place(question,prior,site) if site else
                   encoder.simple_clause(rest,question,prior))
        if not reading or reading.joint or len(reading.lines)!=1:
            continue
        fields = reading.lines[0].split()
        k = predicate_index(fields)
        if fields[k].lstrip("!") not in ("p","r"):
            continue
        verb = form(encoder.morph,fields[k+2].split("/")[0],"VERB","indc")
        if not verb:
            continue
        if what:
            if fields[k].lstrip("!")!="p" or "tran" not in verb.tag:
                continue
            fields[k] = fields[k].replace("p","r")
            fields.append("что")
        # A transitive verb may govern a prepositional phrase without
        # an overt direct object. Keep intransitive motion in the ordinary
        # clause parser so the same atom is available inside conditions.
        if role in ("из/gent","от/gent","к/datv") and fields[k].lstrip("!")=="p":
            continue
        if role.endswith("/acc") and "tran" not in verb.tag:
            continue
        # A dative homonym needs an independently parsed direct object.
        if ambiguous and (fields[k].lstrip("!")!="r" or "tran" not in verb.tag):
            continue
        fields.insert(k,"^"+role+":"+target)
        readings.add(" ".join(fields))
    if len(readings)>1:
        raise IncompleteCard("Уточните, кому и что передали.")
    return next(iter(readings),None)


def reference(encoder,words):
    """An event reference selects a past occurrence, never its object."""
    if len(words)!=3 or "это" not in words:
        return None
    rest = words.copy()
    rest.remove("это")
    for i,w in enumerate(rest):
        verb = form(encoder.morph,w,"VERB","past","indc")
        if verb and verb.normal_form in ("делать","сделать"):
            actors = encoder.noun_list([rest[1-i]],"nomn")
            if len(actors)==1:
                return f"? когда r {actors[0]} {w} это"
    return None


def gerund(encoder,text,missing_actor):
    """Two predications, a single controller. Do not infer causality."""
    body = text.lower().strip(" .!?")
    if "," not in body or not re.fullmatch(r"[а-яё ,]+",body):
        return None
    parts = [x.split() for x in body.split(",")]
    if len(parts)!=2 or not all(parts):
        return None
    for k,phrase in enumerate(parts):
        neg = phrase[0]=="не"
        if len(phrase)<=int(neg):
            continue
        g = form(encoder.morph,phrase[int(neg)],"GRND")
        if not g:
            continue
        main = parts[1-k]
        verbs = [v for w in main if (v:=form(encoder.morph,w,"VERB","indc"))]
        if (len(verbs)!=1 or verbs[0].tag.tense!="past" or text.endswith("?")
                or verbs[0].normal_form=="быть"):
            raise IncompleteCard("Уточните основное действие и исполнителя.")
        v = verbs[0]
        # An omitted subject is explicitly requested, not inferred from the patient.
        omitted = main[:1]==[v.word] or main[:2]==["не",v.word]
        if omitted and v.tag.number!="sing":
            raise IncompleteCard("Назовите участников.")
        head = encoder.clause(main,False,missing_actor if omitted else None)
        if not head or len(head.lines)!=1 or head.joint or len(head.actors)!=1:
            raise IncompleteCard("Назовите одного исполнителя обоих действий.")
        actor = head.actors[0]
        rest = phrase[1+int(neg):]
        # Parse complements with the finite form, then restore the actual gerund.
        finite = g.inflect({"past","indc","plur"} if v.tag.number=="plur" else
                           {"past","indc","sing",v.tag.gender})
        if not finite:
            raise IncompleteCard("Не удалось разобрать сопутствующее действие.")
        clause = (["не"] if neg else [])+[finite.word]+rest
        second = encoder.clause(clause,False,head)
        if not second or len(second.lines)!=1 or second.joint:
            raise IncompleteCard("Уточните дополнения второго действия.")
        fields = second.lines[0].split()
        kind = predicate_index(fields)
        if fields[kind+1]!=actor or fields[kind+2]!=finite.word:
            raise IncompleteCard("Неясно, кто совершил второе действие.")
        fields[kind+2] = "grnd/"+g.word
        return [head.lines[0]," ".join(fields)]
    return None


def focus(draft,morph):
    """Keep only a confirmed main event. Questions never become antecedents."""
    # The gerund parser explicitly identifies the main clause. Bind its
    # index to the ID actually committed, after all references are resolved.
    if draft.main_event is not None:
        idx,card = draft.applied[draft.main_event]
        a = card["claim"]
        return idx if (card["source"]=="FACT" and not a["neg"]
                       and a["kind"] in ("PROPERTY","RELATION")) else 0
    events = []
    for line,(idx,card) in zip(draft.lines,draft.applied):
        atom = card["claim"]
        if not idx or card["source"]!="FACT" or atom["neg"] or "grnd/" in line:
            continue
        if atom["kind"] not in ("PROPERTY","RELATION"):
            continue
        fields = line.split()
        if fields[0]!="+":
            continue
        i = predicate_index(fields)
        if fields[i] not in ("r","p"):
            continue
        finite = form(morph,fields[i+2],"VERB","indc","past")
        if finite and finite.normal_form!="быть":
            events.append(idx)
    return events[0] if len(events)==1 else 0
