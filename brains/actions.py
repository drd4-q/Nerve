"""Look up whole actions without changing stored edges or trained relation IDs."""
from collections import defaultdict
from types import MappingProxyType
from functools import lru_cache
from pathlib import Path
import re

from graph import AT, NEED, CAN, SUITS
from personal import TEXT, SOURCE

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

def load_partners(rows,reviewed):
    """One lookup in either direction, never a transitive equivalence class."""
    lookup={}
    for v,a in reviewed.items():
        if v!=a:
            lookup[a]=lookup[v]=((a,v),None)
    for line in rows:
        if not line or line.startswith("#"):
            continue
        a,b,transitivity=line.split("\t")
        if (a==b or a in lookup or b in lookup or transitivity not in ("tran","intr")
                or not all(re.fullmatch("[а-яё]+",w) for w in (a,b))):
            raise ValueError("Некорректная или неоднозначная видовая пара — "+line)
        lookup[a]=lookup[b]=((a,b),transitivity)
    return MappingProxyType(lookup)

@lru_cache(maxsize=1)
def partners():
    rows=Path(__file__).with_name("aspects-strict.tsv").read_text(encoding="utf8").splitlines()
    return load_partners(rows,lexicon()[0])

@lru_cache(maxsize=1)
def full_partners():
    # Keep original pairs, including their orientation. Never follow two links.
    pairs=defaultdict(list)
    for line in Path(__file__).with_name("aspects-full.tsv").read_text(encoding="utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        a,b,source=line.split("\t")
        for v in (a,b):
            pairs[v].append((source,a,b))
    return {v:tuple(sorted(rows)) for v,rows in pairs.items()}

def explain(pair):
    a,b=pair
    return f"считаю, что {a} = {b} (из словаря)"

class Actions:
    def __init__(self,cases,world):
        self.cases=cases
        self.verbs,self.nouns=lexicon()
        self.partners=partners()
        self.disabled=frozenset()
        self.decisions={}
        self.patient=lru_cache(maxsize=1024)(self._patient)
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
            self.index[self.arguments(label)].append(e)

    def key(self,label):
        """Canonical key for the reviewed lexicon only."""
        verb,obj=self.arguments(label)
        return self.verbs.get(verb,verb),obj

    def arguments(self,label):
        head,*words=label.split()
        nominal=head in self.nouns
        verb=self.nouns.get(head,head)
        # Keep the whole patient. Only change the case of a unique reading
        # (кипячение холодной воды -> кипятить холодную воду).
        if nominal and words:
            converted=self.accusative(words)
            if not converted:
                return (head,tuple(words))
            words=converted
        return (verb,self.patient(tuple(words)))

    def _patient(self,words):
        """Singular accusative of a plural head and agreeing modifiers.
        Keep genitive dependents and reject ambiguous number conversions."""
        # Try the full adjective + noun phrase before an adjective homograph.
        for i in reversed(range(len(words))):
            w=words[i]
            if not all(self.cases.forms(x,{"ADJF","PRTF"},{"accs"}) for x in words[:i]):
                continue
            heads=self.cases.forms(w,{"NOUN"},{"accs"})
            if not heads:
                continue
            if i+1<len(words) and not self.cases.phrase(list(words[i+1:]),"gent",True):
                return words
            if any(h.tag.number!="plur" or "Pltm" in h.tag for h in heads):
                return words
            # Several readings of the same word (пироги). Only accept a
            # unique top analysis and verify the round trip through singular.
            best=max(h.score for h in heads)
            variants=set()
            for h in heads:
                if h.score!=best or not h.tag.gender:
                    continue
                singular=h.inflect({"accs","sing"})
                plural=singular and singular.inflect({"accs","plur"})
                if not plural or plural.word!=w:
                    return words
                mods=[]
                for x in words[:i]:
                    tags={"sing","accs",h.tag.gender}
                    forms={q.word for p in self.cases.forms(x,{"ADJF","PRTF"},{"accs"})
                           if p.tag.number=="plur" and "Apro" not in p.tag and (q:=p.inflect(tags))}
                    if len(forms)!=1:
                        return words
                    mods.append(forms.pop())
                variants.add((*mods,singular.word,*words[i+1:]))
            return variants.pop() if len(variants)==1 else words
        return words

    def alternatives(self,goal,relations):
        """Only a direct dictionary edge to an active, learned action.
        Decisions are specific to the pair, the patient and the argument role."""
        verb,obj=self.arguments(goal)
        if not obj or not self.cases.phrase(list(obj),"accs",True):
            return
        for source,a,b in full_partners().get(verb,()):
            pair=(a,b)
            if pair in self.disabled or pair==self.partners.get(verb,(None,))[0]:
                continue
            other=b if verb==a else a
            edges=self.index.get((other,obj),())
            if not edges or a.endswith(("ся","сь"))!=b.endswith(("ся","сь")):
                continue
            if not all(any(p.is_known and p.tag.POS=="INFN" and p.normal_form==v and
                           p.tag.aspect==aspect and p.tag.transitivity=="tran"
                           for p in self.cases.parse(v)) for v,aspect in ((a,"impf"),(b,"perf"))):
                continue
            for e in edges:
                if e.rel in relations and e.origin in (TEXT,SOURCE):
                    key=(a,b," ".join(obj),e.rel)
                    yield e,key,self.decisions.get(key)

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

    def matches(self,goal,relations):
        """Map original evidence to the optional pair needed to justify it."""
        verb,obj=self.arguments(goal)
        direct={e:None for e in self.index.get((verb,obj),()) if e.rel in relations}
        if not direct and self.decisions:
            for e,key,approved in self.alternatives(goal,relations):
                if approved:
                    direct[e]=key[:2]
        if verb not in self.partners:
            return direct
        pair,valency=self.partners[verb]
        if pair in self.disabled:
            return direct
        # An omitted patient for a transitive verb is not a match. An
        # intransitive verb must have no direct patient on either side.
        if valency=="tran" and (not obj or not self.cases.phrase(list(obj),"accs",True)):
            return direct
        if valency=="intr" and obj:
            return direct
        partner=pair[1] if verb==pair[0] else pair[0]
        # Prefer exact evidence for the same item and role. A pair must
        # never appear in feedback just because it was considered.
        exact={(e.rel,e.tail if e.rel==AT else e.head) for e in direct}
        for e in self.index.get((partner,obj),()):
            if e.rel in relations and (e.rel,e.tail if e.rel==AT else e.head) not in exact:
                direct[e]=pair
        return direct

    def find(self,goal,relations):
        """Return just the matching edges for callers that do not render a proof."""
        return tuple(self.matches(goal,relations))

    def request(self,parts):
        """Isolate one goal and the alternatives, preserving the object boundary."""
        if len(parts)>2:
            return None,[],None
        task=parts[0].casefold()
        choices=parts[-1].casefold() if len(parts)==2 else ""
        if not choices and re.search(r"\b(?:или|либо)\b",task):
            chunks=re.split(r"[,—–:]| - ",task)
            if len(chunks)!=2:
                return None,[],None
            task,choices=chunks
        if not choices:
            # A question may follow a declaration on the same line.
            pieces=re.split(r",?\s+(?=чем\s+(?:мне |нам )?(?:лучше )?это сделать$)",task)
            if len(pieces)==2:
                task,choices=pieces
        options=re.split(r"\b(?:или|либо)\b",choices)
        names=[]
        roles=set()
        if len(options)>1:
            for item in options:
                words=item.strip().split()
                if words[:1] in (["в"],["на"],["во"]):
                    roles.add(AT)
                    name=self.cases.phrase(words[1:],"loct")
                else:
                    name=self.cases.phrase(words,"nomn") or self.cases.phrase(words,"accs")
                    if not name:
                        roles.add(CAN)
                        name=self.cases.phrase(words,"ablt")
                if not name:
                    return None,[],None
                names.append(name)
        elif choices and not re.fullmatch(
                r"(?:что (?:мне |нам )?(?:лучше )?(?:взять|использовать|выбрать)|чем(?: мне| нам)?(?: лучше)?(?: это сделать)?)",choices):
            return None,[],None
        words=task.strip().split()
        goals=[(i,p) for i,t in enumerate(words) for p in self.cases.parse(t) if p.is_known and p.tag.POS=="INFN"]
        if len(goals)!=1:
            return None,[],None
        i,v=goals[0]
        if set(words[:i])-{"хочу","мне","я","нам","мы","хотим","надо","нужно","чем","можно","лучше","как","необходимо"}:
            return None,[],None
        obj=words[i+1:]
        if obj and (v.tag.transitivity!="tran" or not self.cases.phrase(obj,"accs",True)):
            return None,[],None
        if "чем" in words or "чем" in choices.split():
            roles.add(CAN)
        if len(roles)>1:
            return None,[],None
        return " ".join([v.normal_form]+obj),tuple(names),next(iter(roles),None)
