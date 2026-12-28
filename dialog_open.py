"""Open question syntax and rendering. Only C has access to proof and memory."""
import re

import dialog_time as timing
import dialog_events
from dialog_time import IncompleteCard

ROLES = {"на что":"на/acc", "кому":"datv", "с кем":"с", "чем":"ablt"}
TARGETS = {"кто", "где", "когда", "что"} | {"^"+role+":"+q.split()[-1] for q,role in ROLES.items()}
# The user's "я" is "ты" when nerve answers, and the other way round.
SPEAKER = {"я":"ты","ты":"я","мы":"вы","вы":"мы","меня":"тебя","тебя":"меня"}
CASES = {"у":"gent","в":"loct","на":"loct","за":"ablt","под":"ablt","перед":"ablt",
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
        reading = encoder.clause(body_without_role.split(),True)
        if not reading or reading.joint or len(reading.lines)!=1:
            raise IncompleteCard("Уточните действие и участников.")
        fields = reading.lines[0].split()
        k = dialog_events.predicate_index(fields)
        if (any(f.startswith("^") for f in fields) or fields[k].lstrip("!") not in ("p","r")
                or not dialog_events.form(encoder.morph,fields[k+2],"VERB","indc")):
            raise IncompleteCard("Уточните, об участнике какого действия идёт речь.")
        fields.insert(k,"^"+role+":"+marker.split()[-1])
        return [" ".join(fields)]
    if asked.split()[:1]==["что"] and not text.endswith("."):
        return parse_object(encoder,asked)
    markers = re.findall(r"\b(?:кто|где|когда)\b(?!-то)", body)
    if not markers or not (text.endswith("?") or body.split()[:1]==markers[:1] and not text.endswith(".")):
        return None
    if len(markers)!=1 or not re.fullmatch(r"(?:(?:что|кто)-то|[а-яёa-z0-9\s])+",body):
        raise IncompleteCard("Спросите об одном поле одного события.")
    target = markers[0]
    words = asked.split()
    if target!="кто":
        words.remove(target)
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
    if target=="где" and line.startswith("? %"):
        raise IncompleteCard("Место одновременно задано и запрашивается.")
    return ["? "+target+" "+line[2:]]


def place(raw, morph, source=""):
    prep, noun = raw.split(":",1)
    prep,_,role = prep.partition("/")
    case = "accs" if role=="acc" else CASES.get(prep)
    if case and source:
        # Reuse the attested case and number. Both "столу" and "столе"
        # have locative readings, but they are not interchangeable.
        words = re.findall(r"[^\W\d_]+",source)
        for a,b in zip(words,words[1:]):
            if a.casefold()==prep and any(p.is_known and p.tag.POS=="NOUN" and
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
    prep,case = {"на/acc":("на ","accs"),"с":("с ","ablt"),
                 "datv":("","datv"),"ablt":("","ablt")}[role]
    # Personal pronouns change perspective in the answer.
    personal = {"мне":"тебе","тебе":"мне","нам":"вам","вам":"нам",
                "мной":"тобой","мною":"тобой","тобой":"мной","тобою":"мной",
                "нами":"вами","вами":"нами", "меня":"тебя","тебя":"меня"}
    people = role in ("datv","с")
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
        parts.append("в "+m.clock)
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


def render(line,morph,calendar,utterances=None):
    _,target,*items = line.rstrip("\n").split("\t")
    answers = []
    for idx,value in zip(items[::2],items[1::2],strict=True):
        if target in ROLES.values():
            answer = participant(target,value,morph)
            if answer:
                answers.append(answer)
        elif target in ("что","что/acc"):
            noun,_,tag = value.partition(":")
            if noun in SPEAKER:
                answers.append(SPEAKER[noun])
                continue
            case = "accs" if target=="что/acc" else "nomn"
            forms = [p for p in morph.parse(noun) if p.is_known and p.tag.POS=="NOUN"
                     and "Abbr" not in p.tag and p.normal_form==noun.lower()]
            form = max(forms,key=lambda p:(noun.istitle() and "Name" in p.tag,p.score),default=None)
            changed = form and form.inflect({case,"plur"} if tag=="мн" else {case})
            word = changed.word if changed else noun
            answers.append(word.capitalize() if noun.istitle() else word)
        elif target=="asof":
            day = timing.from_token("@"+value).day
            delta = (timing.date.fromisoformat(day)-timing.TODAY).days
            label = next((k for k,v in timing.DAYS.items() if v==delta),day)
            answers.append(f"да (по факту за {label})")
        elif target=="где":
            answers.append(place(value,morph,(utterances or {}).get(int(idx),"")))
        elif target=="когда":
            answers.append(moment(value,calendar.get(int(idx),{})))
        else:
            answers.append(" и ".join(SPEAKER.get(v,v) for v in value.split("+")))
    return (", ".join(dict.fromkeys(answers)) or "неизвестно")+"\n"
