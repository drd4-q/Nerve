"""Validate competing interpretations and test their effect on provable answers."""
import re

from dialog_guard import fields, TOKEN


def noun_forms(morph, token, lemma, case):
    return [p for p in morph.parse(token) if p.is_known and p.tag.POS=="NOUN"
            and "Abbr" not in p.tag and p.tag.case==case
            and p.normal_form==lemma.lower()]


def reversed_roles(text, line, morph):
    """A transitive clause may have two animate participants with syncretic cases."""
    match = re.fullmatch(r"([+?] (?:@\S+ )?!?r) (\S+) (\w+) (\S+)",line)
    if not match:
        return
    prefix,actor,verb,obj = match.groups()
    tokens = TOKEN.findall(text.lower())
    if len(tokens)!=3+int("!r" in prefix) or verb not in tokens:
        return
    verbs = [p for p in morph.parse(verb) if p.is_known and p.tag.POS=="VERB"
             and "indc" in p.tag and "tran" in p.tag]
    if not verbs:
        return
    for word in (actor,obj):
        lemma = word.partition(":")[0]
        def fits(token):
            subjects = noun_forms(morph,token,lemma,"nomn")
            objects = noun_forms(morph,token,lemma,"accs")
            return any(s.tag.animacy=="anim" and s.tag.number==v.tag.number==o.tag.number
                       and v.tag.gender in (None,s.tag.gender)
                       for s in subjects for v in verbs for o in objects)
        if not any(fits(token) for token in tokens):
            return
    return f"{prefix} {obj} {verb} {actor}"


def plausible(text, first, other, words):
    """Compare like speech acts. An unmarked clause cannot gain a source,
    lose a governing preposition, or turn a dative into a direct object."""
    if len(first)!=len(other) or first[0][0]!=other[0][0]:
        return False
    def frame(lines):
        return sorted(tuple(t for t in line.split() if t.startswith(("@","%","^","R:"))
                            or t in ("U","if","&",">","где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём")) for line in lines)
    if frame(first)!=frame(other) or not words.agreement(other):
        return False
    left,right = fields(first)[0],fields(other)[0]
    if sorted((a.kind,a.neg) for a in left)!=sorted((a.kind,a.neg) for a in right):
        return False
    def governed(atoms):
        return sorted(a.action.split("/")[-1] for a in atoms if
                      a.action.endswith(("/к","/с","/на","/из","/в")))
    if governed(left)!=governed(right):
        return False
    if words.signature(first)==words.signature(other):
        return False
    tokens = TOKEN.findall(text.lower())
    for a in right+left:
        if a.kind=="r" and any("tran" in p.tag for p in words.morph.parse(a.action)):
            if not any(noun_forms(words.morph,t,a.value,"accs") or
                       (a.neg and noun_forms(words.morph,t,a.value,"gent")) for t in tokens):
                return False
        if a.kind in ("p","r") and not any(noun_forms(words.morph,t,a.subject,"nomn") for t in tokens):
            return False
    return True


def different_outcome(backend, first, other):
    """Ask both ways without committing a turn. For a statement, compare
    answers reachable after each possible insertion into the same memory."""
    asking = first[0].startswith("?")
    probes = tuple(dict.fromkeys("?"+line[1:] for line in first+other))

    def simulate(lines):
        backend.send("/begin")
        try:
            if not asking:
                for line in lines:
                    _,applied = backend.send(line)
                    if backend.waiting or len(applied)!=1 or not applied[0][0]:
                        return None
            answers = []
            for line in (lines if asking else probes):
                reply,_ = backend.send(line)
                if backend.waiting:
                    return None  # ordinary reference resolution has priority
                label = reply.strip().partition("\n")[0]
                answers.append(label if backend.proof and label in ("да","нет") else None)
            return answers
        finally:
            backend.send("/rollback")

    x,y = simulate(first),simulate(other)
    return x is not None and y is not None and x!=y and any(x+y)


def no_answer(backend, drafts):
    """Suppress an hour or group prompt only for two fully checked questions."""
    backend.send("/begin")
    try:
        for draft in drafts:
            for line in draft.bound or draft.lines:
                if not line.startswith("? "):
                    return False
                answer,rows = backend.send(line)
                if backend.waiting or not rows or backend.problem or answer.strip()!="неизвестно":
                    return False
        return True
    finally:
        backend.send("/rollback")
