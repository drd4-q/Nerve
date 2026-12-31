"""Look up whole actions without changing stored edges or trained relation IDs."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import re

from graph import AT, NEED, CAN, SUITS

@lru_cache(maxsize=1)
def lexicon():
    # OpenCorpora gives aspect, not semantic partners. Never infer pairs
    # from shared roots, prefixes or the fact that their aspects differ.
    import pymorphy3
    morph=pymorphy3.MorphAnalyzer()
    verbs,nouns={},{}
    for row in Path(__file__).with_name("aspects.tsv").read_text(encoding="utf8").splitlines():
        if not row or row.startswith("#"):
            continue
        a,b,n=row.split("\t")
        def tags(w,pos):
            return [p.tag for p in morph.parse(w) if p.is_known and p.tag.POS==pos and p.normal_form==w]
        def valency(w,aspect):
            return {t.transitivity for t in tags(w,"INFN") if t.aspect==aspect}
        if (not valency(a,"impf") & valency(b,"perf") or not tags(n,"NOUN")
                or a.endswith(("ся","сь"))!=b.endswith(("ся","сь"))
                or a in verbs or b in verbs or a==b or n in nouns):
            raise ValueError("Проверьте видовую пару и название действия — "+row)
        verbs[a]=verbs[b]=nouns[n]=a
    return verbs,nouns

class Actions:
    def __init__(self,cases,world):
        self.cases=cases
        self.verbs,self.nouns=lexicon()
        self.index=defaultdict(list)
        for e in world.edges:
            if e.rel not in (AT,NEED,CAN,SUITS):
                continue
            label=e.head if e.rel==AT else e.tail
            # NEED also represents a prerequisite *skill* in the base graph.
            if e.rel==NEED and label.split()[0] not in self.nouns:
                continue
            if e.rel==CAN and not e.origin:
                continue
            self.index[self.key(label)].append(e)

    def key(self,label):
        head,*words=label.split()
        nominal=head in self.nouns
        verb=self.nouns.get(head,self.verbs.get(head,head))
        # Keep the whole patient. Only change the case of a unique reading
        # (кипячение холодной воды -> кипятить холодную воду).
        if nominal and words:
            converted=self.accusative(words)
            if not converted:
                return (head,tuple(words))
            words=converted
        return (verb,tuple(words))

    def accusative(self,words):
        forms=set()
        for i,w in enumerate(words):
            heads=self.cases.forms(w,{"NOUN"},{"gent"})
            for h in heads:
                if i+1<len(words) and not self.cases.phrase(words[i+1:],"gent",True):
                    continue
                mods=[]
                for x in words[:i]:
                    mods.append([p for p in self.cases.forms(x,{"ADJF","PRTF"},{"gent"})
                                 if p.tag.number==h.tag.number and (h.tag.number=="plur" or p.tag.gender==h.tag.gender)])
                if any(not group for group in mods):
                    continue
                converted=[]
                tags={"accs",h.tag.number}
                if h.tag.number=="sing" and h.tag.gender:
                    tags.add(h.tag.gender)
                for group in mods+[[h]]:
                    targets={f.word for p in group if (f:=p.inflect(tags))}
                    if len(targets)!=1:
                        return None
                    converted.append(targets.pop())
                forms.add(tuple(converted+words[i+1:]))
        return next(iter(forms)) if len(forms)==1 else None

    def find(self,goal,relations):
        return tuple(e for e in self.index.get(self.key(goal),()) if e.rel in relations)

    def request(self,parts):
        """Isolate one goal and the alternatives, preserving the object boundary."""
        if len(parts)>2:
            return None,[]
        task=parts[0].casefold()
        choices=parts[-1].casefold() if len(parts)==2 else ""
        if not choices and re.search(r"\b(?:или|либо)\b",task):
            chunks=re.split(r"[,—–:]| - ",task)
            if len(chunks)!=2:
                return None,[]
            task,choices=chunks
        if not choices:
            # A question may follow a declaration on the same line.
            pieces=re.split(r",?\s+(?=чем\s+(?:мне |нам )?(?:лучше )?это сделать$)",task)
            if len(pieces)==2:
                task,choices=pieces
        options=re.split(r"\b(?:или|либо)\b",choices)
        names=[]
        if len(options)>1:
            for item in options:
                words=item.strip().split()
                if words[:1] in (["в"],["на"],["во"]):
                    name=self.cases.phrase(words[1:],"loct")
                else:
                    name=next((s for c in ("nomn","ablt","accs") if (s:=self.cases.phrase(words,c))),None)
                if not name:
                    return None,[]
                names.append(name)
        elif choices and not re.fullmatch(
                r"(?:что (?:мне |нам )?(?:лучше )?(?:взять|использовать|выбрать)|чем(?: мне| нам)?(?: лучше)?(?: это сделать)?)",choices):
            return None,[]
        words=task.strip().split()
        goals=[(i,p) for i,t in enumerate(words) for p in self.cases.parse(t) if p.is_known and p.tag.POS=="INFN"]
        if len(goals)!=1:
            return None,[]
        i,v=goals[0]
        if set(words[:i])-{"хочу","мне","я","нам","мы","хотим","надо","нужно","чем","можно","лучше","как","необходимо"}:
            return None,[]
        obj=words[i+1:]
        if obj and (v.tag.transitivity!="tran" or not self.cases.phrase(obj,"accs",True)):
            return None,[]
        return " ".join([v.normal_form]+obj),tuple(names)
