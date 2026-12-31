"""Small goal planner. Only literal statements can add to the session."""
from dataclasses import dataclass, field, replace
from copy import deepcopy
from functools import lru_cache
from math import prod
import re
import pymorphy3
from graph import LOC, CAN, NEED, MOVE, IS, World, edges, routes
import travel

HERE = "присутствие объекта"
UNKNOWN = "неизвестно"
WORDS = re.compile(r"[а-яё]+|[0-9]+")
PREP = {"в","во","на","у","до","к"}
AMBIG = {"если","якобы","кажется","возможно","наверное","наверно","может","будто",
         "сказал","сказала","сказали","говорят","или","либо","предположим","хочу","хотел"}

@dataclass(frozen=True)
class Gap:
    kind: str
    key: str
    options: tuple = ()

@dataclass(frozen=True)
class Answer:
    value: str
    status: str
    chain: tuple
    evidence: tuple = ()
    assumption: str = ""
    gap: Gap | None = None

    def __str__(self):
        label = "Предположение — " if self.status=="guess" else ""
        parts = [label+self.value, " → ".join(self.chain)]
        if self.assumption:
            parts.append("Допущение — "+self.assumption)
        for e in self.evidence:
            weight = f"{e.weight:g}" if e.weight else "предположение модели"
            if e.origin:
                weight+=f", {e.origin}"
            parts.append(f"  {e.head} — {e.rel} → {e.tail} ({weight})")
        return "\n".join(parts)

def unknown(*reason):
    return Answer(UNKNOWN,"unknown",reason)

def missing(kind,key,question,options=(),*prefix):
    return Answer(UNKNOWN,"unknown",(*prefix,question),gap=Gap(kind,key,tuple(options)))

@dataclass
class Memory:
    motion: dict = field(default_factory=dict)
    where: dict = field(default_factory=dict)
    broken: dict = field(default_factory=dict)
    excluded: dict = field(default_factory=dict)

    def sources(self):
        return list(dict.fromkeys(x[1] for x in self.where.values())) + list(self.broken.values()) + list(self.excluded.values()) + [v[1] for v in self.motion.values()]

class Language:
    """Only a vocabulary and a morphology dictionary, with no embeddings."""
    def __init__(self, vocab):
        self.morph = pymorphy3.MorphAnalyzer()
        self.vocab = set(vocab)
        self.multi = {tuple(x.split()) for x in vocab if " " in x}
        self.lengths = sorted({len(xs) for xs in self.multi},reverse=True)

    @lru_cache(maxsize=4096)
    def word(self, token):
        if token in self.vocab or token in PREP:
            return token
        for p in self.morph.parse(token):
            if p.normal_form in self.vocab:
                return p.normal_form
            if p.tag.POS in ("NOUN","ADJF","PRTF"):
                for tags in ({"nomn","sing"},{"nomn","plur"}):
                    q=p.inflect(tags)
                    if q and q.word in self.vocab:
                        return q.word
        return token

    def nominal(self, token, cases):
        # The grammatical roles of a direct statement do not depend on any
        # paths to the root of the ontology. Tokens must belong to the lexicon.
        return self.word(token) in self.vocab and any(
            p.tag.POS in ("NOUN","ADJF","PRTF") and p.tag.case in cases
            for p in self.morph.parse(token))

    def spans(self, tokens, allowed):
        i=0
        while i<len(tokens):
            for n in self.lengths+[1]:
                if i+n>len(tokens):
                    continue
                raw=" ".join(tokens[i:i+n])
                key=raw if raw in allowed else " ".join(self.word(t) for t in tokens[i:i+n])
                if key in allowed:
                    yield i,i+n,key
                    i+=n
                    break
            else:
                i+=1

    def form(self, x, case):
        for p in self.morph.parse(x):
            if p.tag.POS not in ("NOUN","ADJF","PRTF"):
                continue
            q=p.inflect({case})
            if q:
                return q.word
        return x

    def presence(self, x, dst):
        p=self.morph.parse(x)[0]
        gender="plur" if p.tag.number=="plur" else p.tag.gender
        emphatic,modal={"femn":("сама","должна"),"neut":("само","должно"),
                       "plur":("сами","должны")}.get(gender,("сам","должен"))
        return f"{emphatic} {x} {modal} оказаться {self.place(dst)}"

    def place(self,x):
        return ("на " if x in {"кухня","улица","автомойка","почта"} else "в ")+self.form(x,"loct")

def best(paths):
    # All observed paths outrank a path that uses a guessed link.
    return max(paths, key=lambda path:prod(e.weight for e in path),default=None)

class Planner:
    def __init__(self, world=None, vocabulary=None, fallback=None):
        self.world=world or World((*edges(),*routes()))
        self.lang=(vocabulary if isinstance(vocabulary,Language) else Language(vocabulary or self.world.nodes))
        self.fallback=fallback
        self.confirmation=None
        self.memory=Memory()

    def remember(self, statement):
        t=WORDS.findall(statement.casefold())
        if not t or set(t)&AMBIG or "?" in statement or "," in statement:
            return False
        if t[0] in ("сейчас","теперь","сегодня"):
            t=t[1:]
        if len(t)<2:
            return False
        if not any(any(q.tag.POS=="INFN" for q in self.lang.morph.parse(w)) for w in t) and travel.inspect(self,t,statement):
            return True
        obj=self.lang.word(t[0])
        if not self.lang.nominal(t[0],{"nomn"}):
            return False
        rest=" ".join(t[1:])
        if rest in ("не работает","не на ходу","сломан","сломана","сломано","сломаны"):
            self.memory.broken[obj]=statement
            return True
        if rest in ("на ходу","работает","исправен","исправна","исправно","исправны"):
            self.memory.broken.pop(obj,None)
            return True
        m=re.fullmatch(r"(?:(?:уже|сейчас|теперь) )?(не )?(?:(?:лежит|стоит|находится|сидит) )?(не )?(в|на|у|во) ([а-яё]+)",rest)
        if not m or (m[1] and m[2]):
            return False
        location=self.lang.word(m[4])
        cases={"gent"} if m[3]=="у" else {"loct","loc2"}
        if not self.lang.nominal(m[4],cases):
            return False
        phrase=m[3]+" "+m[4]
        if m[1] or m[2]:
            self.memory.excluded[obj,location]=statement
            if self.memory.where.get(obj,[None])[0]==location:
                self.memory.where.pop(obj)
        else:
            self.memory.excluded.pop((obj,location),None)
            self.memory.where[obj]=(location,statement,phrase)
        return True

    def path(self, head, rel, tail):
        return best(p+(e,) for h,p in self.world.parents(head)
                    for e in self.world.links(h,rel) if e.tail==tail)

    def lookup(self, tokens):
        words=[self.lang.word(t) for t in tokens]
        subject=[x for x in words if x in self.memory.where or self.world.isa(x,"предмет")
                 or self.world.isa(x,"живое существо")]
        if not subject and len(tokens)==2 and tokens[0]=="где":
            nouns=[q for q in self.lang.morph.parse(tokens[1]) if q.tag.POS=="NOUN" and q.tag.case=="nomn"]
            if nouns and words[1] not in self.lang.vocab:
                x=nouns[0].normal_form
                return missing(IS,x,f"Какой класс у «{x}»?",("предмет","живое существо"))
        if len(subject)!=1 or "не" in tokens or set(tokens)&{"якобы","если","раньше","вчера","завтра","был","была","будет"}:
            return unknown("Нужен один предмет поиска.")
        obj=subject[0]
        if obj in self.memory.where:
            # Only the plain location query may assert a fact. Do not ignore
            # extra predicates such as “где купили ...” or a different time.
            if [x for x in words if x not in {"где","теперь","сейчас","лежит","стоит","находится"}]!=[obj]:
                return unknown("Уточните, о каком месте речь.")
            _,source,phrase=self.memory.where[obj]
            return Answer(phrase,"fact",(f"найти «{obj}»","из разговора — «"+source+"»"))
        choices={x for x in words if self.world.isa(x,"место")}
        matches=[e for e in self.world.links(obj,LOC) if (not choices or e.tail in choices)
                 and (obj,e.tail) not in self.memory.excluded]
        if not matches and not self.world.links(obj,LOC):
            return missing(LOC,obj,f"Нет связи «{obj} → находится → ?». Где обычно искать этот предмет?")
        if len(matches)!=1:
            return unknown(f"Нет однозначного места для «{obj}». Какое место имеется в виду?")
        e=matches[0]
        return Answer(self.lang.place(e.tail),"guess",(f"найти «{obj}»", "проверить обычное место",
                      self.lang.place(e.tail)),(e,),"предмет не переложили. Факта о его месте нет.")

    def choose(self, goal, requirement, options, tokens, end, reflexive, unbound):
        if requirement.head==HERE:
            return travel.plan(self,goal,requirement,options,tokens,end,reflexive,unbound)
        need=requirement.head
        prefix=[f"цель — {goal}", "нужно уметь "+need]
        if len(options)!=2:
            return unknown(*prefix,"Какие два средства сравнить?")
        tools=[]
        for choice in options:
            names=[self.lang.word(t) for t in choice if self.world.isa(self.lang.word(t),"предмет")]
            if len(names)!=1:
                candidates=[t for t in choice if self.lang.word(t) not in self.lang.vocab and
                            self.lang.morph.parse(t)[0].tag.POS=="NOUN"]
                if not names and len(candidates)==1:
                    x=self.lang.morph.parse(candidates[0])[0].normal_form
                    return missing(IS,x,f"Нет связи «{x} → является → ?». К какому классу предметов это относится?",
                                   ("предмет",),*prefix)
                return unknown(*prefix,"Уточните названия двух предметов.")
            tools.append(names[0])
        available=[x for x in tools if x not in self.memory.broken]
        paths={x:path for x in available if (path:=self.path(x,CAN,need))}
        if not paths:
            if not available:
                return unknown(*prefix,"Оба средства недоступны. Что ещё можно взять?")
            return missing(CAN,need,"Нет связи «? → умеет → "+need+"». Что обычно умеет это делать — "+
                           " или ".join(available)+"?",available,*prefix)
        if self.confirmation and self.confirmation[0]=="choice" and self.confirmation[1] in paths:
            paths={self.confirmation[1]:paths[self.confirmation[1]]}
        if len(paths)>1:
            return missing("choice",goal,"Подходят несколько вариантов. Какой предпочитаете — "+
                           " или ".join(paths)+"?",tuple(paths),*prefix)
        value,path=next(iter(paths.items()))
        return Answer(value,"guess",tuple(prefix+[value]),(requirement,)+path,
                      "средство исправно и подходит для этой задачи.")

    def solve(self, text):
        parts=[]
        for sentence in re.split(r"[.!?\n]+",text):
            # A fault clause followed by a goal can share the same sentence.
            left, comma, right=sentence.partition(",")
            if comma and re.search(r"\b(?:не заводится|не на ходу|на ходу|"+travel.FLAT+"|"+travel.FAULT+r")\b",left.casefold()):
                if not set(WORDS.findall(left.casefold())) & (AMBIG|{"надо","нужно","ли"}):
                    parts.append(left.strip())
                    sentence=right
            if sentence.strip():
                parts.append(sentence.strip())
        if text.count("?")>1 or ("?" in text and not text.strip().endswith("?")):
            return unknown("Задайте один вопрос.")
        if not parts:
            return unknown("Нет вопроса.")
        last=WORDS.findall(parts[-1].casefold())
        rest=[]
        unbound=[]
        for p in parts[:-1]:
            if self.remember(p):
                continue
            words=WORDS.findall(p.casefold())
            if re.search(r"\b(?:"+travel.FLAT+"|"+travel.FAULT+r")\b",p.casefold()) and not any(
                    any(q.tag.POS=="INFN" for q in self.lang.morph.parse(t)) for t in words):
                unbound.append((words,p))
            else:
                rest.append(p)
        if not last:
            return unknown("Нет вопроса.")
        if any(set(WORDS.findall(p.casefold())) & (AMBIG-{"хочу"}) for p in rest):
            return unknown("Уточните условия или источник сведений.")
        if "где" in last:
            if any("не" in WORDS.findall(p.casefold()) for p in rest):
                return unknown("Какое место исключено?")
            return self.lookup(last)
        body=" ".join(rest+[parts[-1]]).casefold()
        tokens=WORDS.findall(body)
        if set(WORDS.findall(travel.EXCLUDE.sub("",body))) & {"не","нет","нельзя","если","без","кроме"}:
            return unknown("Как учесть это ограничение?")
        allowed={e.tail for e in self.world.edges if e.rel==NEED}
        allowed.update(travel.REFLEXIVE)
        matches=list(self.lang.spans(tokens,allowed))
        if not matches:
            goals=[t for t in tokens if any(p.tag.POS=="INFN" for p in self.lang.morph.parse(t))
                   and not self.world.links(t,MOVE)]
            if goals:
                goal=goals[0]
                return missing(NEED,goal,f"Нет связи «? → нужно для → {goal}». Что нужно уметь делать для этой цели? "
                               "Назовите действие или «присутствие объекта».")
        if len(matches)!=1:
            return unknown("Какова одна основная цель?")
        _,j,verb=matches[0]
        goal=travel.REFLEXIVE.get(verb,verb)
        req=self.world.inc.get((goal,NEED),())
        if not req:
            return missing(NEED,goal,f"Что нужно для цели «{goal}»?")
        if len(req)!=1:
            return unknown("Какое требование цели нужно выполнить?")
        if travel.EXCLUDE.search(body) and req[0].head!=HERE:
            return unknown("Какой предмет исключается?")
        choices=re.split(r"\b(?:или|либо)\b",parts[-1].casefold())
        return self.choose(goal,req[0],[WORDS.findall(x) for x in choices],tokens,j,goal!=verb,unbound)

    def ask(self,text):
        answer=self.solve(text)
        if not self.fallback or answer.status!="unknown" or (answer.gap and answer.gap.kind in ("ride","choice")):
            return answer
        # Each proposal is tested in isolation. No search over subsets of hidden data.
        # The fallback may only produce a suggestion. It never changes the session.
        candidates={}
        for edge in self.fallback(text,self.lang):
            probe=Planner(World(self.world.edges+(edge,)),self.lang)
            probe.memory=deepcopy(self.memory)
            guess=probe.solve(text)
            if guess.status!="guess":
                continue
            proof=guess.evidence if edge in guess.evidence else (edge,)+guess.evidence
            candidates.setdefault(guess.value,replace(guess, evidence=proof,
                assumption=guess.assumption+" Одна связь предложена моделью."))
            if len(candidates)>1:
                return unknown("Разные догадки дают разные планы.")
        return next(iter(candidates.values()),answer)
