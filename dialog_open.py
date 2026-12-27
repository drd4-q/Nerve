"""Open question syntax and rendering. Only C has access to proof and memory."""
import re

import dialog_time as timing
from dialog_time import IncompleteCard

TARGETS = {"кто", "где", "когда"}
CASES = {"в":"loct","на":"loct","за":"ablt","под":"ablt","перед":"ablt",
         "над":"ablt","возле":"gent","около":"gent"}


def parse(encoder, text):
    body = text.rstrip("?!").lower().strip()
    markers = re.findall(r"\b(?:кто|где|когда)\b", body)
    if not markers or not (text.endswith("?") or body.split()[:1]==markers[:1] and not text.endswith(".")):
        return None
    if len(markers)!=1 or not re.fullmatch(r"[а-яёa-z0-9\s]+",body):
        raise IncompleteCard("Спросите об одном поле одного события.")
    target = markers[0]
    words = body.split()
    if target!="кто":
        words.remove(target)
    reading = encoder.clause(words,True)
    if not reading and target=="где" and len(words)==1:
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


def place(raw, morph):
    prep, noun = raw.split(":",1)
    case = CASES.get(prep)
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


def render(line,morph,calendar):
    _,target,*items = line.rstrip("\n").split("\t")
    answers = []
    for idx,value in zip(items[::2],items[1::2],strict=True):
        if target=="где":
            answers.append(place(value,morph))
        elif target=="когда":
            answers.append(moment(value,calendar.get(int(idx),{})))
        else:
            answers.append(value.replace("+"," и "))
    return ", ".join(dict.fromkeys(answers))+"\n"
