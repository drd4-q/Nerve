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
    """Store the intention itself, with its infinitive inside the predicate."""
    words = text.lower().strip(" .!?").split()
    neg = words[1:2]==["не"]
    i = 1+int(neg)
    if len(words) not in (i+2,i+3):
        return None
    v = form(encoder.morph,words[i],"VERB","indc")
    if not v or v.normal_form not in ("хотеть","обещать","пообещать"):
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
