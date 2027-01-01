"""Open question syntax and rendering. Only C has access to proof and memory."""
import re

import dialog_time as timing
import dialog_events
from dialog_assembly import group
from dialog_time import IncompleteCard

PREFIX = {"где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём"}
ROLES = {"на кого":"на/acc", "на что":"на/acc", "кому":"datv", "с кем":"с", "чем":"ablt"}
TARGETS = PREFIX | {"кто","что","кого"} | {"^"+role+":"+q.split()[-1] for q,role in ROLES.items()}
# The user's "я" is "ты" when nerve answers, and the other way round.
SPEAKER = {"я":"ты","ты":"я","мы":"вы","вы":"мы","меня":"тебя","тебя":"меня"}
CASES = {"вдоль":"gent","у":"gent","в":"loct","на":"loct","за":"ablt","под":"ablt","перед":"ablt",
         "над":"ablt","возле":"gent","около":"gent"}


def parse_object(encoder, body):
    """"Что ...?" asks for the object of one event or a possession."""
    if not re.fullmatch(r"[а-яёa-z0-9\s]+",body):
        raise IncompleteCard("Спросите об одном поле одного события.")
    words = body.split()[1:]
    if len(words)==3 and words[0]=="у" and words[2]=="есть":
        owner = encoder.noun_list(words[1:2],"gent")
        if owner:
            return [f"? h {owner[0]} что"]
    # With an explicit object gap, the nominative after the verb is
    # the actor, not a second missing object.
    site = encoder.place_phrase(words)
    rest = site[0] if site else words
    j = int(rest[:1]==["не"])
    if (len(rest)==j+2 and encoder.noun_list(rest[-1:],"nomn") and
            dialog_events.form(encoder.morph,rest[j],"VERB","indc","tran")):
        words = [rest[-1]]+rest[:-1]
        if site:
            words += [site[1],site[2].word]
    special = dialog_events.complements(encoder,["что"]+words,True)
    if special:
        return [special]
    reading = encoder.clause(words,True)
    if reading and not reading.joint and len(reading.lines)==1:
        # Without its object the clause reads as a property of the subject.
        m = re.fullmatch(r"\? ((?:%\S+ )?)(!?)p (\S+) (\S+)",reading.lines[0])
        if m:
            return [f"? {m[1]}{m[2]}r {m[3]} {m[4]} что"]
    raise IncompleteCard("Уточните событие и его участников.")


def parse(encoder, text):
    body = text.rstrip("?!, ").lower().strip()
    asked = re.sub(r"^а\s+","",body)
    if asked.startswith("что ") and text.endswith("?"):
        if order:=encoder.comparison(asked.split(),True):
            return order.lines
    if asked.startswith("во сколько ") and text.endswith("?"):
        timed=parse(encoder,"когда "+asked[len("во сколько "):]+"?")
        if not timed or len(timed)!=1 or not timed[0].startswith("? когда "):
            raise IncompleteCard("Уточните событие, для которого нужен час.")
        return [timed[0].replace("? когда ","? во-сколько ",1)]
    # Resolve prepositional questions before matching a bare instrument.
    asked = re.sub(r"\bна\s+ч[её]м\b","на-чём",asked)
    asked = re.sub(r"\bна\s+ком\b","на-ком",asked)
    # A phrase like "выше, чем ..." is a comparison, not a request
    # for an instrument. Keep the entire interrogative phrase together.
    for marker,role in ROLES.items():
        match = re.search(r"\b"+marker+r"\b",asked)
        if not match or text.endswith(".") or (match.start() and not text.endswith("?")):
            continue
        if marker=="чем" and match.start() and ("," in asked or any(
                p.tag.POS=="COMP" for w in asked.split() for p in encoder.morph.parse(w))):
            continue
        body_without_role = (asked[:match.start()]+" "+asked[match.end():]).strip()
        if not re.fullmatch(r"[а-яёa-z0-9\s]+",body_without_role):
            raise IncompleteCard("Спросите об одном участнике события.")
        words = body_without_role.split()
        # In a verb-initial question the actor may follow the object.
        # Use nominative vs accusative and name morphology to choose order.
        if (len(words)==3 and dialog_events.form(encoder.morph,words[0],"VERB","tran") and
                encoder.noun_list(words[1:2],"accs") and encoder.noun_list(words[2:],"nomn") and
                (not encoder.noun_list(words[1:2],"nomn") or
                 dialog_events.form(encoder.morph,words[2],"NOUN","Name","nomn"))):
            words = [words[2],words[0],words[1]]
        # In a role question, preserve the full possessor/subject just
        # as in a statement. Never use a bare noun to answer it.
        subject = group(encoder.morph,words[:2]) if len(words)>2 else None
        if subject:
            words=[subject[1]]+words[2:]
        reading = encoder.clause(words,True)
        if not reading or reading.joint or len(reading.lines)!=1:
            raise IncompleteCard("Уточните действие и участников.")
        fields = reading.lines[0].split()
        k = dialog_events.predicate_index(fields)
        if (any(f.startswith("^") for f in fields) or fields[k].lstrip("!") not in ("p","r")
                or not dialog_events.form(encoder.morph,fields[k+2],"VERB","indc")):
            raise IncompleteCard("Уточните, об участнике какого действия идёт речь.")
        if subject:
            full,head = subject
            if fields[k+1].split(":")[0].casefold()!=head:
                raise IncompleteCard("Уточните составное имя участника.")
            fields[k+1]=full+fields[k+1][len(head):]
        fields.insert(k,"^"+role+":"+marker.split()[-1])
        return [" ".join(fields)]
    if not text.endswith(".") and (text.endswith("?") or
            asked.split()[:1] in (["что"],["кого"])):
        words = asked.split()
        holes = [x for x in words if x in ("что","кого")]
        if len(holes)==1:
            hole = holes[0]
            words.remove(hole)
            site = encoder.place_phrase(words)
            core = site[0] if site else words
            # A finite predicate with no overt nominative has a subject
            # gap. The interrogative may precede or follow the predicate.
            if hole=="что" and not any(encoder.noun_list([w],"nomn")
                    for w in core if w!="не" and not dialog_events.form(encoder.morph,w,"VERB","indc")):
                reading = encoder.clause(["что"]+words,True)
                if reading and len(reading.lines)==1 and not reading.joint:
                    return reading.lines
            result = parse_object(encoder,"что "+" ".join(words))
            if hole=="кого":
                if not re.search(r" !?r .* что$",result[0]):
                    raise IncompleteCard("Уточните действие с участником.")
                result = [result[0][:-3]+"кого"]
            return result
    markers = re.findall(r"\b(?:кто|где|когда|куда|откуда|на-ком|на-чём)\b(?!-то)",asked)
    if not markers or not (text.endswith("?") or asked.split()[:1]==markers[:1] and not text.endswith(".")):
        return None
    if len(markers)!=1 or not re.fullmatch(r"(?:(?:что|кто)-то|на-ком|на-чём|[а-яёa-z0-9\s])+",asked):
        raise IncompleteCard("Спросите об одном поле одного события.")
    target = markers[0]
    words = asked.split()
    words.remove(target)
    if target=="кто":
        words.insert(0,target)
    if target=="когда" and (event:=dialog_events.reference(encoder,words)):
        return [event]
    reading = encoder.clause(words,True)
    if not reading and target=="где" and len(words)==1:
        if dialog_events.form(encoder.morph,words[0],"VERB","indc","intr","past","neut"):
            return [f"? где p ~ {words[0]}"]
        # A bare request for a location corresponds to a locative existential.
        nouns = encoder.noun_list(words,"nomn")
        if nouns:
            return [f"? где p {nouns[0]} есть"]
    if not reading or reading.joint or len(reading.lines)!=1:
        raise IncompleteCard("Уточните событие и его участников.")
    line = reading.lines[0]
    if target=="кто":
        if not re.search(r" !?[phmr] кто ",line):
            raise IncompleteCard("Уточните, кто совершает действие.")
        return [line]
    if target in ("где","на-ком","на-чём") and line.startswith("? %"):
        raise IncompleteCard("Место одновременно задано и запрашивается.")
    return ["? "+target+" "+line[2:]]


def place(raw, morph, source="", modifiers=()):
    prep, noun = raw.split(":",1)
    if prep=="наречие":
        return noun
    prep,_,role = prep.partition("/")
    case = {"acc":"accs","gent":"gent","datv":"datv"}.get(role,CASES.get(prep))
    if case and "/" in noun:
        from dialog_items import inflect
        return prep+" "+inflect(morph,noun.replace("/"," "),case)
    if case and source:
        # Reuse the attested case and number. Both "столу" and "столе"
        # have locative readings, but they are not interchangeable.
        words = re.findall(r"[^\W\d_]+",source)
        expected=[prep,*(w.casefold() for w in modifiers)]
        for i,b in enumerate(words):
            if i<len(expected) or [w.casefold() for w in words[i-len(expected):i]]!=expected:
                continue
            if any(p.is_known and p.tag.POS=="NOUN" and
                    p.normal_form==noun.lower() and (p.tag.case==case or
                    (case=="loct" and p.tag.case=="loc2")) for p in morph.parse(b)):
                return prep+" "+b
    if case:
        form = next((p for p in morph.parse(noun) if p.tag.POS=="NOUN"
                     and p.normal_form==noun.lower() and p.is_known),None)
        if form:
            cases = ("loc2","loct") if case=="loct" else (case,)
            for tag in cases:
                result = form.inflect({tag})
                if result:
                    noun = result.word
                    if "Geox" in form.tag or "Name" in form.tag:
                        noun = noun.capitalize()
                    break
    return prep+" "+noun


def participant(role,noun,morph):
    prep,case = {"на/acc":("на ","accs"),"на/anim":("на ","accs"),"с":("с ","ablt"),
                 "datv":("","datv"),"ablt":("","ablt")}[role]
    # Personal pronouns change perspective in the answer.
    personal = {"мне":"тебе","тебе":"мне","нам":"вам","вам":"нам",
                "мной":"тобой","мною":"тобой","тобой":"мной","тобою":"мной",
                "нами":"вами","вами":"нами", "меня":"тебя","тебя":"меня"}
    people = role in ("datv","с","на/anim")
    if noun in personal:
        if not people:
            return None
        word = personal[noun]
        return ("со " if prep=="с " and word=="мной" else prep)+word
    forms = [p for p in morph.parse(noun) if p.tag.POS=="NOUN"
             and p.normal_form==noun.lower() and p.is_known]
    for form in sorted(forms,key=lambda p:("Name" in p.tag and noun.istitle(),p.score),reverse=True):
        if (people and form.tag.animacy=="inan") or (not people and form.tag.animacy=="anim"):
            continue
        inflected = form.inflect({case})
        if inflected:
            word = inflected.word
            return prep+(word.capitalize() if noun.istitle() else word)
    return None if forms else prep+noun


def moment(raw,calendar):
    m = timing.from_token("@"+raw)
    parts = []
    if m.day!="-":
        delta = (timing.date.fromisoformat(m.day)-timing.TODAY).days
        parts.append(calendar.get(m.day) or next((k for k,v in timing.DAYS.items() if v==delta),m.day))
    if m.clock!="-":
        hour = timing.HOURS[int(m.clock[1:])] if m.clock.startswith("~") else m.clock
        parts.append("в "+hour)
    elif m.part!="-":
        parts.append(next(k for k,v in timing.PARTS.items() if v==m.part))
    return " ".join(parts)


def date_words(text,morph):
    """Reuse the speaker's calendar wording only for the same resolved day."""
    result = {}
    for clause in timing.segments(text):
        for match in timing.CALENDAR.finditer(clause):
            try:
                day = timing.calendar_day(match,clause,morph,timing.TODAY)
            except IncompleteCard:
                continue
            result[day.isoformat()] = match[0].lower()
    return result


def qualify(answer,target,raw,card):
    """Project just the modifiers of the returned slot, in source order."""
    if target in ("кто","у-кого","что/nom"):
        role="subject"
    elif target in ("что","что/acc","кого","кто/value","что/value"):
        role="value"
    elif target in ("где","на-ком","на-чём"):
        role="place"
    elif target in ("куда","откуда"):
        arg=card.get("participant",{})
        role="participant" if arg.get("object")==raw.partition(":")[2].lower() else "value"
    elif target in ROLES.values() or target=="на/anim":
        role="participant"
    else:
        return answer
    info=card.get("qualifiers",{})
    if role=="value" and info.get("count") and info.get("unit"):
        return info["count"][0]+" "+info["unit"][0]
    words=info.get(role,[])
    if not words:
        return answer
    prefix=""
    if target in ("где","на-ком","на-чём","куда","откуда","у-кого","с","на/acc","на/anim"):
        prep,space,answer=answer.partition(" ")
        prefix=prep+space
    return prefix+" ".join([*(w.lower() for w in words),answer])


def render(line,morph,calendar,utterances=None,used=None,*,names_only=False,records=None):
    _,target,*items = line.rstrip("\n").split("\t")
    answers = []
    for idx,value in zip(items[::2],items[1::2],strict=True):
        if names_only and (target!="кто" or not value.istitle() or
                           not dialog_events.form(morph,value,"NOUN","Name","nomn")):
            continue
        before=len(answers)
        card=(records or {}).get(int(idx),{})
        def location():
            return place(value,morph,(utterances or {}).get(int(idx),""),
                         card.get("qualifiers",{}).get("place",()))
        if target=="у-кого":
            pronoun={"я":"тебя","ты":"меня","мы":"вас","вы":"нас"}.get(value)
            answers.append("у "+pronoun if pronoun else place("у:"+value,morph,(utterances or {}).get(int(idx),"")))
        elif target in ROLES.values() or target=="на/anim":
            answer = participant(target,value,morph)
            if answer:
                answers.append(answer)
        elif target in ("куда","откуда","на-ком","на-чём"):
            prep,noun = value.split(":",1)
            if target.startswith("на-"):
                animacy = "anim" if target=="на-ком" else "inan"
                if not any(p.tag.animacy==animacy and p.normal_form==noun.lower()
                           for p in morph.parse(noun) if p.tag.POS=="NOUN"):
                    continue
                answers.append(qualify(location(),target,value,card))
                if used is not None:used.append(int(idx))
                continue
            case = "gent" if target=="откуда" else "datv" if prep=="к" else "accs"
            forms = [p for p in morph.parse(noun) if p.tag.POS=="NOUN" and
                     p.normal_form==noun.lower() and p.is_known and "Abbr" not in p.tag]
            if forms and (changed:=forms[0].inflect({case})):
                word = changed.word
                answers.append(prep+" "+(word.capitalize() if noun.istitle() or "Geox" in forms[0].tag else word))
        elif target in ("что","что/acc","кого","что/nom","что/value"):
            noun,_,tag = value.partition(":")
            noun,link,dependent = noun.partition("/от/")
            if noun in SPEAKER:
                answers.append(SPEAKER[noun])
                if used is not None:used.append(int(idx))
                continue
            case = "accs" if target in ("что/acc","кого") else "nomn"
            forms = [p for p in morph.parse(noun) if p.is_known and p.tag.POS=="NOUN"
                     and "Abbr" not in p.tag and p.normal_form==noun.lower()]
            form = max(forms,key=lambda p:(noun.istitle() and "Name" in p.tag,p.score),default=None)
            if target=="кого" and (not form or form.tag.animacy!="anim"):
                continue
            if target in ("что/nom","что/value") and form and form.tag.animacy=="anim":
                form = next((p for p in forms if p.tag.animacy=="inan" and not noun.istitle()),None)
                if not form:
                    continue
            changed = form and form.inflect({case,"plur"} if tag=="мн" else {case})
            word = changed.word if changed else noun
            if "/" in noun:
                from dialog_items import inflect
                word=inflect(morph,noun.replace("/"," "),case)
            answers.append((word.capitalize() if noun.istitle() else word)+(" от "+dependent.replace("/"," ") if link else ""))
        elif target=="asof":
            day = timing.from_token("@"+value).day
            delta = (timing.date.fromisoformat(day)-timing.TODAY).days
            label = next((k for k,v in timing.DAYS.items() if v==delta),day)
            answers.append(f"да (по факту за {label})")
        elif target=="где":
            answers.append(location())
        elif target=="сколько":
            answers.append(value)
        elif target in ("когда","во-сколько"):
            answers.append(moment(value,calendar.get(int(idx),{})))
        else:
            head,_,dependent=value.partition("/")
            if (target=="кто" and len(items)==2 and dependent and
                    dialog_events.form(morph,head,"NOUN","anim","nomn") and
                    dialog_events.form(morph,dependent,"NOUN","Name","gent")):
                value=head+" "+dependent.capitalize()
            answers.append(" и ".join(SPEAKER.get(v,v).replace("/"," ") for v in value.split("+")))
        if len(answers)>before:
            answers[-1]=qualify(answers[-1],target,value,card)
            if used is not None:
                used.append(int(idx))
    if target=="сколько" and len(set(answers))>1:
        if used is not None:
            used.clear()
        return "неизвестно\n"
    return (", ".join(dict.fromkeys(answers)) or "неизвестно")+"\n"
