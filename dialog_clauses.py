"""Decompose asserted clauses only. Never lift a complement out of its scope."""
import re
from dialog_time import IncompleteCard, segments
from dialog_events import form

COORD = re.compile(r",\s*(?:а|но)\s+",re.I)
RELATIVE = re.compile(r"(.+?),\s*(котор[а-яё]+)\s+([^,]+)(?:,\s*(.+))?",re.I)
CAUSAL = re.compile(r",\s*потому\s+что\s+",re.I)
TEMPORAL = re.compile(r",\s*когда\s+",re.I)
REPORT = re.compile(r",\s*что\s+",re.I)
NONASSERTED = re.compile(r"\b(?:чтобы|если|бы|либо|или|будто|якобы|ли)\b|[«»\"]",re.I)


def relative(encoder, match):
    """The immediately preceding noun must agree with the relative pronoun."""
    left,rel,clause,tail = match.groups()
    morph = encoder.morph
    noun = left.split()[-1]
    candidates = set()
    for p in morph.parse(rel):
        if p.normal_form!="который" or p.tag.case not in ("nomn","accs"):
            continue
        for n in morph.parse(noun):
            if not n.is_known or n.tag.POS!="NOUN" or n.tag.number!=p.tag.number:
                continue
            if p.tag.number=="sing" and n.tag.gender!=p.tag.gender:
                continue
            if p.tag.animacy and n.tag.animacy!=p.tag.animacy:
                continue
            changed = n.inflect({p.tag.case,p.tag.number})
            if not changed:
                continue
            word = changed.word.capitalize() if noun.istitle() else changed.word
            if p.tag.case=="nomn":
                verbs = [form(morph,w,"VERB","indc") for w in clause.split()]
                if any(v and (v.tag.number!=n.tag.number or
                        (v.tag.gender and v.tag.gender!=n.tag.gender)) for v in verbs):
                    continue
                # If the relative pronoun is the subject, the remaining
                # words must form a complete predicate with that subject.
                candidate = word+" "+clause
                if encoder.clause(candidate.lower().split(),False):
                    candidates.add(candidate)
            else:
                # Either order is possible in a relative object clause.
                pair = clause.split()
                if len(pair)==2:
                    for actor,verb in (pair,pair[::-1]):
                        if (encoder.noun_list([actor.lower()],"nomn") and
                                form(morph,verb,"VERB","indc","tran")):
                            candidates.add(" ".join([actor,verb,word]))
    if len(candidates)!=1:
        raise IncompleteCard("Уточните, к кому относится придаточное предложение.")
    return [left+(" "+tail if tail else ""),candidates.pop()]


def split(encoder,text):
    if "," not in text or "?" in text or NONASSERTED.search(text) or REPORT.search(text):
        return None
    body = text.rstrip(" .!")
    match = RELATIVE.fullmatch(body)
    if match:
        return relative(encoder,match)
    if CAUSAL.search(body):
        return CAUSAL.split(body)
    if TEMPORAL.search(body) or body.lower().startswith("когда "):
        parts = (body[6:].split(",",1) if body.lower().startswith("когда ")
                 else TEMPORAL.split(body))
        # Future and habitual 'when' can describe hypothetical situations.
        for part in parts:
            verbs = [form(encoder.morph,w,"VERB","indc") for w in part.split()]
            if any(v and v.normal_form in ("спрашивать","спросить","сказать","уточнить",
                       "обсуждать","сообщить","помнить","знать") for v in verbs):
                raise IncompleteCard("Уточните, что произошло, а что обсуждалось.")
            if not any(v and "past" in v.tag for v in verbs):
                raise IncompleteCard("Уточните, какие события уже произошли.")
        return parts
    if COORD.search(body):
        parts = COORD.split(body)
        # Ellipsis with two explicit times is resolved in dated_draft.
        if len(segments(text))>1:
            return None
        # Preserve the existing shared-subject and coordinated-list parser.
        if len(parts)==2 and encoder.relation_lists(text,split=True):
            return None
        return parts
    return None


def modal(encoder,text):
    """Store a modal predicate together with its infinitive, never as the action alone."""
    words = text.lower().strip(" .!?").split()
    neg = words[1:2]==["не"]
    i = 1+int(neg)
    if len(words) not in (i+2,i+3):
        return None
    v = form(encoder.morph,words[i],"VERB","indc")
    if not v or v.normal_form not in ("хотеть","обещать","пообещать","уметь"):
        return None
    inf = form(encoder.morph,words[i+1],"INFN")
    actor = encoder.noun_list(words[:1],"nomn")
    if not inf or not actor:
        return None
    obj = []
    if len(words)==i+3:
        obj = encoder.noun_list(words[-1:],"accs")
        if "tran" not in inf.tag or not obj:
            return None
    kind = ("!" if neg else "")+("r" if obj else "p")
    sign = "?" if text.endswith("?") else "+"
    return " ".join([sign,kind,actor[0],v.word+"/"+inf.word]+obj)


# Offline encoder experiment. A split is not a proof of either clause.
EXTENDED_RELATIVE = re.compile(
    r"(.+?),\s*(?:([а-яё]+)\s+)?(котор[а-яё]+)\s+([^,]+)(?:,\s*(.+))?",re.I)
GOVERNMENT = {"у":{"gent"}, "от":{"gent"}, "из":{"gent"}, "без":{"gent"},
              "к":{"datv"}, "через":{"accs"}, "о":{"loct"},
              "под":{"ablt","accs"}, "над":{"ablt"}, "с":{"ablt","gent"},
              "в":{"loct","accs"}, "на":{"loct","accs"}}


def agrees(noun, verb):
    return noun.tag.number==verb.tag.number and (
        not verb.tag.gender or noun.tag.gender==verb.tag.gender)


def expanded_relative(morph, match):
    left,link,rel,clause,tail = match.groups()
    noun = left.split()[-1]
    tokens = clause.split()
    verbs = [v for w in tokens if (v:=form(morph,w,"VERB","indc"))]
    if len(verbs)!=1:
        return None
    verb, = verbs
    preposition = (link or "").lower()
    cases = GOVERNMENT.get(preposition)
    if link and not cases:
        if not form(morph,link,"NOUN","nomn"):
            return None
        cases = {"gent"}  # the head of a possessive noun phrase
    readings = set()
    for n in morph.parse(noun):
        if n.tag.POS!="NOUN" or not n.is_known:
            continue
        for p in morph.parse(rel):
            if (p.normal_form!="который" or p.tag.number!=n.tag.number or
                    p.tag.number=="sing" and p.tag.gender!=n.tag.gender or
                    p.tag.animacy and p.tag.animacy!=n.tag.animacy):
                continue
            case = p.tag.case
            if cases and case not in cases:
                continue
            if not link:
                if case=="nomn" and not agrees(n,verb):
                    continue
                if case=="accs" and "tran" not in verb.tag:
                    continue
                if case not in ("nomn","accs","datv","ablt"):
                    continue
            changed = n.inflect({case,p.tag.number})
            if changed:
                word = changed.word.capitalize() if noun.istitle() and ("Name" in n.tag or "Surn" in n.tag or "Geox" in n.tag) else changed.word
                readings.add((case,word))
    if not readings:
        return None
    # A bare oblique relative can be both dative and instrumental.
    # Use a possible instrument only for transitive verbs with an
    # inanimate antecedent. Do not commit this hypothesis to memory.
    if {c for c,w in readings}=={"datv","ablt"} and "tran" in verb.tag and any(
            n.tag.animacy=="inan" for n in morph.parse(noun)):
        readings = {(c,w) for c,w in readings if c=="ablt"}
    words = {w for c,w in readings}
    if len(words)!=1:
        return None
    word = words.pop()
    if link:
        return " ".join([link,word,clause])
    if any(c=="nomn" for c,w in readings):
        # Syncretic nominative/accusative: preserve order, do not swap roles.
        return word+" "+clause
    if len(tokens)==1 and not tail and "accs" in dict(readings):
        actors = [w for w in left.split()[:-1] if any(
            p.tag.POS in ("NOUN","NPRO") and p.tag.case=="nomn" and agrees(p,verb)
            for p in morph.parse(w))]
        if len(actors)==1:
            return " ".join([actors[0],clause,word])
    if any(p.tag.case=="nomn" and p.tag.POS in ("NOUN","NPRO")
           for p in morph.parse(tokens[0])):
        return clause+" "+word
    return word+" "+clause


def split_for_encoder(encoder,text):
    """Generate inputs in predicate order for separate encoder calls only."""
    body = text.strip().rstrip(".?!")
    if NONASSERTED.search(body) or REPORT.search(body):
        return None
    end = "?" if text.strip().endswith("?") else "."
    match = EXTENDED_RELATIVE.fullmatch(body)
    if match:
        left,link,rel,clause,tail = match.groups()
        basic = RELATIVE.fullmatch(body)
        try:
            dependent = relative(encoder,basic)[1] if basic else None
        except IncompleteCard:
            dependent = None
        if not dependent:
            dependent = expanded_relative(encoder.morph,match)
        if not dependent:
            return None
        main = left+(" "+tail if tail else "")+end
        pair = [main,dependent+"."]
        return pair if any(form(encoder.morph,w,"VERB","indc")
                           for w in left.split()) else pair[::-1]
    units = COORD.split(body)
    if len(units)==2 and all(units):
        return [units[0]+".",units[1]+end]
    return None
