"""Canonical predicate keys for the Python dialog. No time or entity rewriting."""
import re
from functools import lru_cache


def comparative(morph, word):
    return next((p for p in morph.parse(word) if p.tag.POS=="COMP"), None)


def person_name(parses):
    """Among case-compatible names prefer a declension over a fixed homonym."""
    names = (p for p in parses if p.is_known and "Name" in p.tag and
             p.tag.number=="sing" and p.tag.case!="voct")
    return max(names,key=lambda p:("Fixd" not in p.tag,p.score),default=None)


def item_noun(parses, case):
    """Select a common noun licensed by its syntactic case, not the top POS."""
    options = [p for p in parses if p.is_known and p.tag.POS=="NOUN" and
               p.tag.case==case and "Abbr" not in p.tag]
    return max(options, key=lambda p:("Pltm" in p.tag,p.score,p.tag.animacy=="inan"),default=None)


# Lexical inverses share one ordered scale. Never infer an inverse
# merely from a different adjective or from a negated comparison.
# Map the reverse direction to the canonical one. Keys are the normal
# forms of COMP readings (pymorphy3 uses "высоко" for "выше").
INVERSE = {
    "дорогой": "дешёвый",
    "лёгкий": "тяжёлый",
    "низкий": "высоко",
    "короткий": "длинный",
    "младший": "старший",
    "молодой": "старший",
    "маленький": "большой",
    "узкий": "широкий",
    "тонкий": "толстый",
    "мелкий": "глубокий",
    "слабый": "сильный",
    "медленный": "быстрый",
    "поздний": "ранний",
    "близкий": "далёкий",
    "тихий": "громкий",
    "тёмный": "светлый",
    "холодный": "тёплый",
    "редкий": "частый",
}


def inverse_key(key):
    """Reverse a strict order without changing the compared event or its object."""
    if key.startswith("cmp/"):
        scale,sep,scope=key[4:].partition("/")
        if scale in INVERSE:
            return "cmp/"+INVERSE[scale]+sep+scope
    return None


class PredicateKeys:
    def __init__(self, morph):
        self.morph = morph

    @lru_cache(maxsize=4096)
    def base(self, word):
        if not word.isalpha():
            return word
        parses = self.morph.parse(word)
        # Short passive forms describe a state, not an actor doing the action.
        passive = next((p for p in parses if p.is_known and p.tag.POS=="PRTS"),None)
        if passive:
            return "pass/"+passive.normal_form
        if parses[0].tag.POS=="INFN":
            return parses[0].normal_form
        verb = next((p for p in parses if p.is_known and p.tag.POS=="VERB"
                     and "indc" in p.tag),None)
        # A prediction and a completed event are separate predicates.
        if verb and verb.tag.tense=="futr":
            return "fut/"+verb.normal_form
        return verb.normal_form if verb else word

    def action(self, token, kind):
        head,*tail = token.split("/")
        if head=="impers" and kind=="p" and len(tail)==1:
            return "pass/"+self.base(tail[0])
        if head=="grnd" and len(tail)==1:
            return next((p.normal_form for p in self.morph.parse(tail[0])
                         if p.is_known and p.tag.POS=="GRND"),token)
        if len(tail)==1 and kind=="p":
            copula = next((p for p in self.morph.parse(head) if p.tag.POS=="VERB"
                           and p.normal_form=="быть"),None)
            if copula:
                # Undated past states are distinct from present states.
                tense = {"past":"past/", "futr":"fut/"}.get(copula.tag.tense,"")
                return tense+self.base(tail[0])
        if head in ("cmp","pass","past","fut","when","upon"):
            return token
        if kind=="p" and not tail:
            # With a subject but no object prefer "стоять" over the
            # impersonal and transitive analyses of the same surface form.
            candidates = [p for p in self.morph.parse(head) if p.is_known and
                          p.tag.POS=="VERB" and "indc" in p.tag]
            if any("Impe" in p.tag for p in candidates):
                ordinary = next((p for p in candidates if "intr" in p.tag and "Impe" not in p.tag),None)
                if ordinary:
                    return ("fut/" if ordinary.tag.tense=="futr" else "")+ordinary.normal_form
        comp = comparative(self.morph,head) if kind=="r" else None
        if comp or (kind=="r" and head in ("более","менее")):
            # The lexical item identifies the scale. Order flags come from
            # one property, independently of the particular adjective.
            if comp:
                head = comp.normal_form
            elif tail:
                adjective = next((p for p in self.morph.parse(tail[0])
                                  if p.tag.POS in ("ADJF","ADJS","ADVB")),None)
                if adjective:
                    tail[0] = adjective.normal_form
            head = "cmp/"+head
        else:
            head = self.base(head)
        if tail and len(tail[0])>1 and head not in ("cmp/более","cmp/менее"):
            tail[0] = self.base(tail[0])
        return "/".join([head]+tail)

    @lru_cache(maxsize=2048)
    def item(self, token):
        # Keep plural agreement in the draft until the verb has been parsed.
        # Group names, people and plural-only nouns retain their own identity.
        word,_,tag = token.partition(":")
        if tag!="мн" or not word.isalpha() or not word.islower():
            return token
        form = item_noun(self.morph.parse(word),"nomn")
        if not form or form.tag.animacy!="inan" or "Pltm" in form.tag:
            return token
        gender = {"masc":"м","femn":"ж","neut":"ср"}.get(form.tag.gender)
        return form.normal_form+":"+gender+"+мн" if gender else token

    def command(self, line):
        """Apply the same keys to facts, questions and every atom of a rule."""
        parts = line.split()
        if not parts or parts[0] not in ("+","?"):
            return line
        i = 1
        while i<len(parts) and (parts[i].startswith(("@","%","^","R:")) or parts[i] in ("U","if","где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём")):
            i += 1
        start = 1
        premise = parts[1:2]==["if"]
        while i+2<len(parts):
            if parts[i].startswith("@"):
                i += 1
                continue
            kind = parts[i].lstrip("!")
            if kind in ("p","h","r","m"):
                parts[i+1] = self.item(parts[i+1])
                if kind=="h" or (kind=="r" and i+3<len(parts)):
                    j = i+2+(kind=="r")
                    parts[j] = self.item(parts[j])
            # A numeric bound uses the exact operator name in nerve.properties.
            numeric = (kind=="r" and i+3<len(parts) and
                       re.fullmatch(r"[+-]?[0-9]+(?:[.,][0-9]+)?",parts[i+3].split(":")[0]))
            if kind in ("p","r","s") and not numeric:
                token = parts[i+2]
                key = self.action(token,kind)
                if key.startswith("past/pass/") and any(
                        w.startswith("@") or w=="когда" for w in parts[start:i]):
                    # A dated result still matches the active occurrence at
                    # the same time, including a request for its date.
                    key = key.removeprefix("past/")
                if premise and key.startswith("fut/"):
                    # Only an affirmative, unqualified perfective event is
                    # satisfied by its completed counterpart. A future fact
                    # or the conclusion of a plan must not discharge it.
                    completed = (not parts[i].startswith("!") and "/" not in token and
                                 any(p.tag.tense=="futr" and p.tag.aspect=="perf"
                                     for p in self.morph.parse(token)))
                    key = ("upon/" if completed else "when/")+key[4:]
                if kind=="r" and i+3<len(parts) and (reverse:=inverse_key(key)):
                    parts[i+1],parts[i+3] = parts[i+3],parts[i+1]
                    key = reverse
                parts[i+2] = key
            i += 4 if kind=="r" else 3
            if i>=len(parts) or parts[i] not in ("&",">"):
                break
            if parts[i]==">":
                premise = False
            i += 1
            start = i
        return " ".join(parts)
