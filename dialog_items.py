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
            grams.add("inan")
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
def parse(morph,text,case="nomn"):
    """Keep every modifier. A dependent genitive stays in its original case."""
    words=text.split()
    if len(words)<2 or not all(w.isalpha() for w in words):
        return None
    readings={}
    for i,word in enumerate(words):
        forms=[n for n in morph.parse(word) if n.is_known and n.tag.POS=="NOUN"
               and n.tag.case==case and n.tag.animacy=="inan" and "Abbr" not in n.tag]
        # Prefer a plural-only object over a homonymous unit (часы / час).
        for n in [v for v in forms if "Pltm" in v.tag] or forms:
            mods=tuple(next((a for a in morph.parse(w) if modifier(a,n)),None) for w in words[:i])
            if not all(mods):
                continue
            tail=words[i+1:]
            if tail:
                dependent=tail[1:] if tail[0] in ("для","от") else tail
                if not dependent or not any(
                        q.is_known and q.tag.POS=="NOUN" and q.tag.case=="gent" and
                        all(any(modifier(a,q) for a in morph.parse(w)) for w in dependent[:-1])
                        for q in morph.parse(dependent[-1])):
                    continue
            item=Item(n,mods,tuple(tail))
            key=item.form("nomn")
            if key and item.form("accs"):
                readings[key]=item
    if len(readings)==1:
        return next(iter(readings.values()))


def inflect(morph,text,case):
    item=parse(morph,text)
    return (item.form(case) if item else None) or text
