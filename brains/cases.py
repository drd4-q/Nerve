"""Extract whole, case-marked arguments. Never infer a missing object by deletion."""
from functools import lru_cache
from itertools import product
import re
from graph import IS, LOC, CAN, NEED, AT

# Verb classes are semantic constraints. Their forms and positions come from morphology.
STATIVE={"стоять","лежать","висеть","находиться","храниться","размещаться","располагаться","быть","сидеть"}
STORAGE={"хранить","держать","складывать","размещать"}
PURPOSE={"нужный","необходимый","требоваться","служить"}
MODAL={"можно","удобно","удобнее","легко"}
LOCATIVE={"loct","loc2"}
PROPER={"Name","Surn","Patr","Abbr"}
SPLIT={",","и"}
TOKEN=re.compile(r"[а-яё]+|[,—–-]")

class Cases:
    def __init__(self,lang):
        self.lang=lang
        self.parse=lru_cache(maxsize=4096)(lang.morph.parse)

    def forms(self,w,pos,cases):
        return [p for p in self.parse(w) if p.tag.POS in pos and p.tag.case in cases
                and not PROPER.intersection(p.tag.grammemes) and p.is_known]

    def phrase(self,words,case,keep=False):
        """Agree modifiers with the head. Preserve complements such as genitives."""
        if not words or len(words)>9:
            return None
        cases=LOCATIVE if case=="loct" else {case}
        for i,word in enumerate(words):
            heads=self.forms(word,{"NOUN"},cases)
            if case=="loct" and len({p.normal_form for p in heads})>1:
                return None
            if case=="loct" and not heads:
                heads=[p for p in self.forms(word,{"ADJF"},cases) if p.normal_form in self.lang.vocab]
            if not i and len(words)==1 and self.parse(word)[0].tag.POS=="ADJF" and self.lang.word(word) not in self.lang.vocab:
                return None
            heads.sort(key=lambda p:p.normal_form not in self.lang.vocab)
            for h in heads:
                modifiers=[]
                for prev in words[:i]:
                    q=next((a for a in self.forms(prev,{"ADJF","PRTF"},cases)
                            if a.tag.number==h.tag.number and (a.tag.number=="plur" or a.tag.gender==h.tag.gender)
                            and "Apro" not in a.tag),None)
                    if not q:
                        break
                    modifiers.append(q)
                if len(modifiers)!=i:
                    continue
                tail=words[i+1:]
                if tail and not self.phrase(tail,"gent",True):
                    continue
                if keep or case=="nomn" and modifiers:
                    return " ".join(words)
                # A multiword name keeps number and gender on both adjective and noun.
                if modifiers:
                    inflected=[a.inflect({"nomn"}) for a in modifiers+[h]]
                    if not all(inflected):
                        continue
                    return " ".join([a.word for a in inflected]+tail)
                return " ".join([h.normal_form]+tail)
        return None

    def series(self,words,case,keep=False):
        names=[]
        start=0
        for i in range(len(words)+1):
            if i<len(words) and words[i] not in SPLIT:
                continue
            name=self.phrase(words[start:i],case,keep)
            if not name:
                return []
            names.append(name)
            start=i+1
        return names

    def verbs(self,words):
        result=[]
        for i,w in enumerate(words):
            ps=[p for p in self.parse(w) if p.is_known and p.tag.POS in {"VERB","INFN"}]
            # An unmarked noun homograph is not an extra predicate.
            if not ps or (self.parse(w)[0].tag.POS=="NOUN" and self.parse(w)[0].score>ps[0].score):
                continue
            v=next((p for p in ps if p.normal_form in STATIVE),ps[0])
            result.append((i,v))
        return result

    def predicates(self,words):
        """A noun homograph can be an infinitive with an explicit patient."""
        verbs=self.verbs(words)
        if verbs:
            return verbs
        return [(i,p) for i,w in enumerate(words) for p in self.parse(w)
                if p.is_known and p.tag.POS=="INFN" and p.tag.transitivity=="tran"
                and self.phrase(words[:i]+words[i+1:],"accs",True)]

    def location(self,words):
        """Return both arguments and the original prepositional phrase."""
        pp=[i for i,w in enumerate(words) if w in {"в","во","на"}]
        if len(pp)!=1:
            return None
        i=pp[0]
        for j in range(min(i+9,len(words)),i+1,-1):
            name=self.phrase(words[i+1:j],"loct")
            if name:
                return name,words[:i]+words[j:]," ".join(words[i:j])
        return None

    def needs(self,words):
        if words.count("для")!=1:
            return []
        purpose=[i for i,w in enumerate(words) if any(p.normal_form in PURPOSE and
                 (p.tag.POS=="ADJS" or p.tag.POS=="VERB" and p.tag.tense=="pres")
                 for p in self.parse(w))]
        if len(purpose)!=1:
            return []
        i,j=purpose[0],words.index("для")
        if j==0:
            goal,items=words[1:i],words[i+1:]
        elif i==0:
            items,goal=words[1:j],words[j+1:]
        elif i==j-1:
            items,goal=words[:i],words[j+1:]
        elif i==len(words)-1:
            items,goal=words[:j],words[j+1:i]
        else:
            return []
        y=self.phrase(goal,"gent")
        if not y:
            return []
        return [(x,NEED,y) for x in self.series(items,"nomn")]

    def relative(self,words):
        if "где" not in words:
            return []
        i=words.index("где")
        if i<3 or words[i-1]!=",":
            return []
        head=words[:i-1]
        if head[-1]!="место" or not any(t in {"это","—","–","-"} for t in head):
            return []
        x=self.phrase([t for t in head[:-1] if t not in {"это","—","–","-"}],"nomn")
        if not x:
            return []
        rest=words[i+1:]
        if rest[:1]==["мы"]:
            rest=rest[1:]
        events=self.activity(rest,place=x)
        return [(x,IS,"место")]+events

    def activity(self,words,place=None):
        modals=[t for t in words if t in MODAL]
        words=[w for w in words if w not in MODAL]
        verbs=self.predicates(words) if modals else self.verbs(words)
        if len(verbs)!=1 or len(modals)>1:
            return []
        i,v=verbs[0]
        if modals:
            if v.tag.POS!="INFN":
                return []
        elif not (v.tag.tense=="pres" and v.tag.number=="plur" and
                  (v.tag.person=="3per" or place and v.tag.person=="1per")):
            return []
        if place:
            rest=words[:i]+words[i+1:]
            objects=self.series(rest,"accs",True) if rest else [""]
            if rest and v.tag.transitivity!="tran":
                return []
            return [((v.normal_form+" "+o).strip(),AT,place) for o in objects]
        # Argument order is free. Enumerate contiguous instrumental groups and
        # accept a unique assignment consuming every remaining word.
        parses=set()
        for left,right in ((0,i),(i+1,len(words))):
            for a in range(left,right):
                for b in range(a+1,right+1):
                    tools=self.series(words[a:b],"ablt")
                    if not tools:
                        continue
                    rest=[w for j,w in enumerate(words) if j!=i and not a<=j<b]
                    args=self.series(rest,"accs",True) if rest else [""]
                    if not args or (rest and v.tag.transitivity!="tran") or len(tools)>1 and len(args)>1:
                        continue
                    parses.add(tuple((t,CAN,(v.normal_form+" "+o).strip()) for t,o in product(tools,args)))
        return list(parses.pop()) if len(parses)==1 else []

    def located(self,words,place):
        if MODAL.intersection(words):
            return self.activity(words,place)
        verbs=self.verbs(words)
        if not verbs:
            return [(n,LOC,place) for n in self.series(words,"nomn")]
        if len(verbs)!=1:
            return []
        i,v=verbs[0]
        if v.tag.tense=="pres" and v.normal_form in STATIVE:
            return [(n,LOC,place) for n in self.series(words[:i]+words[i+1:],"nomn")]
        if v.tag.tense=="pres" and v.normal_form in STORAGE:
            if not i and v.tag.number=="plur":
                names=self.series(words[i+1:],"accs")
            elif i==len(words)-1 and v.tag.number=="plur":
                names=self.series(words[:i],"accs")
            elif self.phrase(words[:i],"nomn"):
                names=self.series(words[i+1:],"accs")
            else:
                names=[]
            return [(n,LOC,place) for n in names]
        return self.activity(words,place)

    def clause(self,words):
        if words[:1] in (["а"],["и"],["но"]):
            words=words[1:]
        if words[:1]==["вот"]:
            words=words[1:]
        words=[w for w in words if w!="обычно"]
        if not words:
            return []
        if "где" in words:
            return self.relative(words)
        if "для" in words:
            return self.needs(words)
        loc=self.location(words)
        if loc:
            return self.located(loc[1],loc[0])
        return self.activity(words)

    def extract(self,s):
        words=TOKEN.findall(s)
        if not words or len(words)>70 or set(words)&{"ли","что","будет","хотят","пусть","например"}:
            return []
        # A comma in a nominal list is not a clause boundary.
        clauses=[]
        start=0
        for i,w in enumerate(words):
            if w=="," and self.verbs(words[start:i]) and self.verbs(words[i+1:]):
                clauses.append(words[start:i])
                start=i+1
        clauses.append(words[start:])
        links=[e for c in clauses for e in self.clause(c) if e[0]!=e[2]]
        return list(dict.fromkeys(links))

    def specific_question(self,words):
        """Return the exact predicate with its object. Never match only a prefix."""
        if not words or words[0] not in {"где","чем","что"}:
            return None
        rest=[t for t in words[1:] if t not in {"обычно","можно"}]
        if words[0]=="что" and "для" in rest:
            if any(p.normal_form in PURPOSE for t in rest for p in self.parse(t)):
                i=rest.index("для")
                if i==1 and any(p.normal_form in PURPOSE for p in self.parse(rest[0])):
                    goal=self.phrase(rest[i+1:],"gent")
                    if goal:
                        return NEED,goal
            return None
        verbs=self.predicates(rest)
        if len(verbs)!=1:
            return None
        i,v=verbs[0]
        if v.tag.POS!="INFN" and not (v.tag.tense=="pres" and v.tag.number=="plur" and v.tag.person=="3per"):
            return None
        objects=rest[:i]+rest[i+1:]
        arg=self.phrase(objects,"accs",True) if objects else ""
        if arg is None:
            return None
        goal=(v.normal_form+" "+arg).strip()
        if words[0]=="где" and v.normal_form not in STATIVE|STORAGE:
            return AT,goal
        if words[0]=="чем":
            return CAN,goal
        return None
