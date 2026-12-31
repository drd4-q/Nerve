"""Read-only extraction. Only a review decision can turn a candidate into a graph edge."""
from dataclasses import dataclass, field
from pathlib import Path
import re
import sys
import unicodedata

from cases import Cases
from graph import Edge, IS, CAN, MOVE, NEED, LOC
from personal import TEXT, TEXT_WEIGHT, key
from teaching import valid_class, natural

# Reuse the document splitter without importing the dialogue encoder.
sys.path.append(str(Path(__file__).resolve().parents[1]))
from dialog_document import sentences

W=r"[а-яё]+"
PHRASE=rf"{W}(?: {W})?"
NEG={"не","нет","никогда","нельзя","без","ни","вместо"}
HEDGE={"если","бы","якобы","возможно","наверное","ли","будто","говорят","вроде","вряд",
       "кажется","иногда","почти","или","либо","только","кроме","исключительно"}
TIME={"сейчас","вчера","завтра","сегодня","потом","однажды","теперь","уже","раньше"}
ABILITY=r"(?:можно|удобно)"
LOC_VERBS=r"(?:лежит|лежат|стоит|стоят|находится|находятся|хранится|хранятся|висит|висят)"

def safe(text):
    return "".join(" " if unicodedata.category(c) in {"Cc","Cf","Zl","Zp"} else c for c in text)

@dataclass(frozen=True)
class Candidate:
    edge: Edge
    number: int
    sentence: str

class Grammar:
    def __init__(self,planner,classes):
        self.lang=planner.lang
        self.world=planner.world
        self.classes=classes
        self.cases=Cases(self.lang)

    def noun(self,word,case):
        if not word:
            return None
        variants=[p for p in self.lang.morph.parse(word)
                  if p.is_known and p.tag.POS=="NOUN" and p.tag.case==case
                  and not {"Name","Surn","Patr","Abbr"}.intersection(p.tag.grammemes)]
        if not variants:
            return None
        for p in variants:
            if p.normal_form in self.lang.vocab:
                return p.normal_form
        return variants[0].normal_form

    def label(self,word):
        # In an explicit definition, an out-of-dictionary term can be introduced
        # verbatim. Never guess how to inflect an unknown word in other roles.
        label=self.noun(word,"nomn")
        if not label and not self.lang.morph.word_is_known(word):
            if any(p.tag.POS=="NOUN" and p.tag.case=="nomn" for p in self.lang.morph.parse(word)):
                return word
        return label

    def action(self,phrase):
        verb,_,obj=phrase.partition(" ")
        if not any(p.is_known and p.tag.POS=="INFN" for p in self.lang.morph.parse(verb)):
            return None
        if obj and not self.noun(obj,"accs"):
            return None
        return phrase

    def relation(self,s):
        # Match the entire clause. Keep the argument on transitive abilities.
        m=re.fullmatch(rf"({W})(?: это |\s*[—–-]\s*(?:это )?)({W})",s)
        if m:
            return self.label(m[1]),IS,self.noun(m[2],"nomn")
        m=re.fullmatch(rf"({W}) (является|являются|относятся к|относится к) ({W})",s)
        if m:
            return self.label(m[1]),IS,self.noun(m[3],"datv" if m[2].endswith(" к") else "ablt")
        m=re.fullmatch(rf"({W}) (?:умеет|умеют|может|могут|способен|способна|способно|способны) ({PHRASE})",s)
        if m:
            return self.noun(m[1],"nomn"),CAN,self.action(m[2])
        m=re.fullmatch(rf"({W}) {ABILITY} ({PHRASE})",s)
        if m and self.noun(m[1],"ablt"):
            return self.noun(m[1],"ablt"),CAN,self.action(m[2])
        m=re.fullmatch(rf"{ABILITY} ({PHRASE}) ({W})",s)
        if m:
            return self.noun(m[2],"ablt"),CAN,self.action(m[1])
        m=re.fullmatch(rf"({W}) {ABILITY} ({W}) ({W})",s)
        if m:
            return self.noun(m[3],"ablt"),CAN,self.action(m[2]+" "+m[1])
        m=re.fullmatch(rf"({W}) (?:перемещает|перемещают|перевозит|перевозят|доставляет|доставляют) ({W})",s)
        if m:
            return self.noun(m[1],"nomn"),MOVE,self.noun(m[2],"accs")
        m=re.fullmatch(rf"чтобы ({PHRASE}),? (?:нужно|надо|необходимо) (?:уметь )?({PHRASE})",s)
        if m:
            return self.action(m[2]),NEED,self.action(m[1])
        # A concrete position in a story is not a default location.
        if "обычно" in s.split():
            body=" ".join(w for w in s.split() if w!="обычно")
            m=re.fullmatch(rf"({W}) {LOC_VERBS} (?:в|во|на) ({W})",body)
            if m:
                return self.noun(m[1],"nomn"),LOC,self.lang.word(m[2]) if self.lang.nominal(m[2],{"loct","loc2"}) else None
            m=re.fullmatch(rf"(?:в|во|на) ({W}) {LOC_VERBS} ({W})",body)
            if m:
                return self.noun(m[2],"nomn"),LOC,self.lang.word(m[1]) if self.lang.nominal(m[1],{"loct","loc2"}) else None
        return None

    def extract(self,text):
        s=" ".join(text.casefold().split()).rstrip(".!")
        words=set(re.findall(W,s))
        if "?" in s:
            return (),"вопрос"
        if words & NEG:
            return (),"отрицание или исключение"
        if words & HEDGE or any(t in s for t in ('«','»','"','“','”')):
            return (),"условие, оговорка или чужие слова"
        if words & TIME:
            return (),"разовое событие или время"
        if not s or not re.fullmatch(r"[а-яё ,—–-]+",s):
            return (),"служебная строка или неподдерживаемая пунктуация"
        parsed=self.cases.extract(s)
        if parsed:
            if any(r==IS and not valid_class(self.world,x,y,self.classes) for x,r,y in parsed):
                return (),"несовместимая категория"
            return tuple(Edge(*t,TEXT_WEIGHT,TEXT) for t in parsed),""
        m=re.fullmatch(rf"(.+?), (?:и )?(им|ей|ею|ими|он|она|оно|они) (.+)",s)
        if m:
            first=self.relation(m[1])
            if not first or first[1]!=IS or not all(first):
                return (),"неясная ссылка"
            pron=m[2]
            gender={"им":"masc","ей":"femn","ею":"femn","он":"masc","она":"femn","оно":"neut"}.get(pron)
            forms=self.lang.morph.parse(first[0])
            if not any(p.tag.POS=="NOUN" and p.tag.case=="nomn" and
                       (p.tag.number=="plur" if not gender else p.tag.number=="sing" and
                        (p.tag.gender==gender or pron=="им" and p.tag.gender=="neut")) for p in forms):
                return (),"не согласовано местоимение"
            second=re.fullmatch(rf"(?:можно|умеет|умеют|может|могут) ({PHRASE})",m[3])
            if not second:
                return (),"не разобрана вторая часть"
            triples=[first,(first[0],CAN,self.action(second[1]))]
        else:
            triples=[self.relation(s)]
        found=[]
        for t in triples:
            if not t:
                return (),"не распознана конструкция"
            x,r,y=t
            if not x or not y or x==y:
                return (),"неясны участники, падеж или действие"
            if r==IS and not valid_class(self.world,x,y,self.classes):
                return (),"неизвестная или несовместимая категория"
            if r==LOC and not self.world.isa(y,"место"):
                return (),"место вне словаря"
            found.append(Edge(x,r,y,TEXT_WEIGHT,TEXT))
        return tuple(found),""

@dataclass
class Review:
    path: str
    count: int = 0
    proposed: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    cursor: int = 0
    stopped: bool = False
    accepted: int = 0
    added: int = 0
    duplicates: int = 0

    @classmethod
    def load(cls,name,planner,classes):
        name=name.strip()
        if name[:1] in ('"',"'") and name.endswith(name[0]):
            name=name[1:-1]
        path=Path(name).expanduser().resolve()
        if not path.is_file():
            raise ValueError("Укажите обычный текстовый файл UTF-8.")
        text=path.read_text(encoding="utf-8-sig")
        report=cls(str(path))
        grammar=Grammar(planner,classes)
        # Also accept a list of statements with one unpunctuated line per item.
        chunks=sentences(text) if re.search(r"[.!?…]",text) else (s.strip() for s in text.splitlines() if s.strip())
        for i,s in enumerate(chunks,1):
            report.count=i
            candidates,why=grammar.extract(s)
            if not candidates:
                report.skipped.append((i,s,why))
            report.proposed.extend(Candidate(e,i,s) for e in candidates)
        return report

    @property
    def current(self):
        return self.proposed[self.cursor] if not self.stopped and self.cursor<len(self.proposed) else None

    def prompt(self,existing):
        c=self.current
        if not c:
            return self.summary()
        known=key(c.edge) in existing
        msg="Связь уже есть. Добавить источник без изменения веса?" if known else f"Сохранить связь из текста с весом {TEXT_WEIGHT:g}?"
        return (f"Связь {self.cursor+1} из {len(self.proposed)} · {safe(self.path)}, предложение №{c.number}\n"
                f"«{safe(c.sentence)}»\n{natural(c.edge)}\n{msg} да/нет. Пример ответа — «да». /cancel — остановить.")

    def summary(self):
        types=len({key(c.edge) for c in self.proposed})
        return (f"Предложений {self.count}. Найдено связей {len(self.proposed)}, разных {types}. "
                f"Подтверждено {self.accepted}, новых {self.added}, повторных источников {self.duplicates}. "
                f"Отклонено {self.cursor-self.accepted}, без решения {len(self.proposed)-self.cursor}. "
                f"Пропущено предложений {len(self.skipped)}. Подробности — /skipped.")

    def omissions(self):
        return "\n".join(f"№{i} · {why} — {safe(s)}" for i,s,why in self.skipped) or "Нет пропусков."
