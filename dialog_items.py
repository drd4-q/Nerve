"""Agreeing Russian item names. Store one complete key in a Card noun slot."""
from dataclasses import dataclass
from functools import lru_cache
from dialog_modifiers import modifier


@dataclass(frozen=True)
class Item:
    head: object
    adjectives: tuple
    tail: tuple

    def form(self,case):
        n=self.head
        number="plur" if "Pltm" in n.tag else "sing"
        grams={case,number}
        noun=n.inflect(grams)
        if not noun:
            return None
        if number=="sing":
            grams.add(noun.tag.gender)
        if case=="accs" and (number=="plur" or noun.tag.gender=="masc"):
            grams.add(n.tag.animacy)
        mods=[p.inflect(grams) for p in self.adjectives]
        if not all(mods):
            return None
        return " ".join([p.word for p in mods]+[noun.word,*self.tail])

    def token(self):
        # Same slot convention as 'ключ/от/ящика'. Slashes cannot occur
        # in the input grammar. Backend.validate enforces the Card byte limit.
        gender={"masc":"м","femn":"ж","neut":"ср"}.get(self.head.tag.gender)
        tag=gender or "мн"
        if gender and self.head.tag.number=="plur":
            tag+="+мн"
        return self.form("nomn").replace(" ","/")+":"+tag


@lru_cache(maxsize=2048)
def parse(morph,text,case="nomn",*,animate=False):
    """Keep every modifier. A dependent genitive stays in its original case."""
    words=text.split()
    if len(words)<2 or not all(w.isalpha() for w in words):
        return None
    readings={}
    for i,word in enumerate(words):
        forms=[n for n in morph.parse(word) if n.is_known and n.tag.POS=="NOUN"
               and n.tag.case==case and n.tag.animacy==("anim" if animate else "inan") and "Abbr" not in n.tag]
        # Prefer a plural-only object over a homonymous unit (часы / час).
        for n in [v for v in forms if "Pltm" in v.tag] or forms:
            mods=tuple(next((a for a in morph.parse(w) if modifier(a,n)),None) for w in words[:i])
            if not all(mods):
                continue
            tail=words[i+1:]
            if tail:
                dependent=tail[1:] if tail[0] in ("для","от","из") else tail
                if not dependent or not any(
                        q.is_known and q.tag.POS=="NOUN" and q.tag.case=="gent" and
                        all(any(modifier(a,q) for a in morph.parse(w)) for w in dependent[:-1])
                        for q in morph.parse(dependent[-1])):
                    continue
            item=Item(n,mods,tuple(tail))
            key=item.form("nomn")
            if key and item.form("accs"):
                readings[key]=item
    # A full agreeing group outranks a nominal homonym followed by
    # an unmarked genitive (e.g. the noun reading of «синей»).
    agreeing={k:v for k,v in readings.items() if v.adjectives and not v.tail}
    if agreeing:
        readings=agreeing
    if len(readings)==1:
        return next(iter(readings.values()))


def inflect(morph,text,case):
    item=parse(morph,text) or parse(morph,text,animate=True)
    return (item.form(case) if item else None) or text


def spatial_genitive(morph,word):
    """Bare «у» cannot select a site if a person is a possible owner."""
    return {p.tag.animacy for p in morph.parse(word) if p.is_known and
            p.tag.POS=="NOUN" and p.tag.case=="gent"}=={"inan"}


def located_item(words,morph):
    """Use identical keys for statements and questions with a stative verb."""
    if item:=parse(morph," ".join(words)):
        return item,"есть"
    if len(words)<3:
        return None
    for i,w in enumerate(words):
        if not any(v.tag.tense=="pres" and v.normal_form in {"стоять","лежать","висеть","находиться","храниться"}
                   for v in morph.parse(w)):
            continue
        if item:=parse(morph," ".join(words[:i]+words[i+1:])):
            if any(v.tag.tense=="pres" and v.tag.person=="3per" and
                   v.tag.number==item.head.tag.number for v in morph.parse(w)):
                # With an explicit verb the ordinary clause parser binds
                # agreeing descriptions to their roles. Use it for BOTH
                # questions and facts, even if the location is unmodified.
                if item.adjectives and not item.tail:
                    return None
                return item,w
    return None


@lru_cache(maxsize=2048)
def location(morph,text):
    """Keep the complete name of a located item, separating only site modifiers."""
    words=text.rstrip(".?!").split()
    if len(words)<3 or not all(w.isalpha() for w in words):
        return None
    lower=[w.casefold() for w in words]
    ask=text.endswith("?")
    if ask and lower[0]=="где":
        if located:=located_item(lower[1:],morph):
            item,verb=located
            return f"? где p {item.token()} {verb}",()
        return None
    from dialog_open import CASES
    options=set()
    for i,prep in enumerate(lower):
        case=CASES.get(prep)
        if not case:
            continue
        # The location may precede or follow the verb.
        for j in range(i+1,len(words)):
            if prep=="у" and not spatial_genitive(morph,lower[j]):
                continue
            nouns=[p for p in morph.parse(lower[j]) if p.is_known and
                   p.tag.POS=="NOUN" and "Abbr" not in p.tag and
                   (p.tag.case==case or (case=="loct" and p.tag.case=="loc2"))]
            for noun in nouns:
                if not all(any(modifier(a,noun) for a in morph.parse(w)) for w in lower[i+1:j]):
                    continue
                if located:=located_item(lower[:i]+lower[j+1:],morph):
                    item,verb=located
                    sign="?" if ask else "+"
                    options.add((f"{sign} %{prep}:{noun.normal_form} p {item.token()} {verb}",
                                 tuple(range(i+1,j))))
    return next(iter(options)) if len(options)==1 else None
