"""Parse a short explanation into uncommitted graph edges."""
import re
from graph import SUITS, AT, Edge, IS, LOC, CAN, MOVE, NEED
from personal import SOURCE, WEIGHT
from tools import noun

WORD=r"[а-яё]+"
LABEL=rf"{WORD}(?: {WORD}){{0,3}}"
CLASS=rf"({WORD})(?:\s*[—–-]\s*(?:это )?| это )({LABEL})"
SKILL=rf"({WORD}) (?:можно|умеет|может|способен|способна|способно) ({LABEL})"
PRONOUN={"ей","ею","им","ими","он","она","они","оно"}

def example(gap):
    if gap.kind==IS:
        return "Например, «предмет» или «инструмент». Можно сразу добавить, что он умеет."
    if gap.kind==CAN:
        if gap.options:
            return f"Например, «{gap.options[0]}», если это средство подходит."
        return "Например, «игла — инструмент, ей можно прошить»."
    if gap.kind==MOVE:
        return f"Пример ответа — «{gap.options[0]}»."
    if gap.kind==LOC:
        return "Пример ответа — «в гараже»."
    if gap.target:
        return "Можно назвать действие или предмет. Например, «резать» или «ножницы»."
    return "Например, «резать» или «игла это инструмент, ей можно прошить»."

def natural(e):
    if e.rel==IS:
        return f"{e.head} — это {e.tail}"
    if e.rel==CAN:
        return f"«{e.head}» умеет {e.tail}"
    if e.rel==SUITS:
        return f"«{e.head}» подходит для цели «{e.tail}»"
    if e.rel==AT:
        return f"место действия «{e.head}» — {e.tail}"
    if e.rel==NEED:
        if e.origin=="из текста":
            return f"«{e.head}» нужно для «{e.tail}»"
        return f"чтобы {e.tail}, нужно {e.head}"
    if e.rel==MOVE:
        return f"«{e.head}» перемещает «{e.tail}»"
    if e.rel==LOC:
        return f"обычное место для «{e.head}» — {e.tail}"
    return f"{e.head} → {e.rel} → {e.tail}"

def confirmation(rows):
    if len(rows)==1 and rows[0].rel==SUITS:
        e=rows[0]
        return (f"{e.head.capitalize()} подходит для этого? да/нет\n"
                f"Цель — {e.tail}. Источник — {SOURCE}, вес {e.weight:g}. Пример ответа — «да».")
    return "Правильно ли, что "+" и ".join(natural(e) for e in rows)+"? да/нет\n"+ \
           f"Источник — {SOURCE}, вес {rows[0].weight:g}. Пример ответа — «да»."

def valid_class(g,x,y,classes):
    return (x!=y and y in classes and not g.isa(y,x) and
            not (g.isa(x,"предмет") and (g.isa(y,"живое существо") or g.isa(y,"место"))))

def draft(text,gap,planner,classes,existing):
    lang,g=planner.lang,planner.world
    raw,sep,w=text.casefold().strip(" .!").partition("@")
    try:
        weight=float(w.strip().replace(",",".")) if sep else WEIGHT
    except ValueError:
        raise ValueError("Не понял вес. Например, @ 0,8.") from None
    if not 0<weight<=1:
        raise ValueError("Укажите вес больше 0 и не больше 1.")
    s=" ".join(raw.split())
    if set(re.findall(WORD,s)) & {"да","нет","не","или","если","возможно","наверно","наверное",
                                   "кажется","неизвестно","без","нельзя","иногда","вряд"}:
        raise ValueError("Нужно утвердительное объяснение без условий.")
    kind,k=(gap.kind,gap.key) if gap else (None,None)
    rows=[]
    def add(a,r,b):
        if a==b:
            raise ValueError("Начало и конец связи совпадают.")
        if r==IS and not valid_class(g,a,b,classes):
            raise ValueError(f"Не могу принять «{b}» как класс для «{a}». Нужна категория, например «инструмент» или «предмет».")
        if (a,r,b) in existing:
            if (a,r,b) in planner.blocked:
                raise ValueError("Такая связь уже отключена. Проверьте /links.")
            return
        rows.append(Edge(a,r,b,weight,SOURCE))

    def validate_action(action):
        if action!="присутствие объекта" and not any(p.tag.POS=="INFN" for p in lang.morph.parse(action.split()[0])):
            raise ValueError("Назовите действие в начальной форме, например «резать».")

    chunks=re.split(r"\s*,\s*(?:и )?| и (?=(?:ей|ею|он|она|им|ими) )",s)
    first=re.fullmatch(CLASS,chunks[0])
    skill=re.fullmatch(SKILL,chunks[-1])
    purpose=re.fullmatch(rf"чтобы ({LABEL}),? (?:нужно|надо) (?:уметь )?({LABEL})",s)
    if purpose:
        goal,action=purpose.groups()
        if gap and (kind!=NEED or goal!=k):
            raise ValueError("Укажите действие именно для текущей цели.")
        validate_action(goal)
        validate_action(action)
        if g.inc.get((goal,NEED),()):
            raise ValueError("У этой цели уже есть требование. Сначала проверьте прежнюю связь.")
        add(action,NEED,goal)
    elif first or skill:
        if len(chunks)!=int(bool(first))+int(bool(skill)):
            raise ValueError("Не понял часть фразы. Разделите объяснение на короткие утверждения.")
        subject=None
        if first:
            subject=noun(lang,first[1])
            add(subject,IS,lang.word(first[2]))
        if skill:
            who,what=skill.groups()
            name=subject if who in PRONOUN else noun(lang,who)
            if not name or (subject and subject!=name):
                raise ValueError("Уточните, какой предмет выполняет действие.")
            subject=name
            validate_action(what)
            add(subject,CAN,what)
            if kind==NEED and what!=k:
                add(what,NEED,k)
        if kind==IS and (subject!=k or not first or not any(g.isa(lang.word(first[2]),x) for x in gap.options)):
            raise ValueError(f"Нужен подходящий класс именно для «{k}».")
        if kind==CAN and (not skill or skill[2]!=k):
            raise ValueError(f"В вопросе требуется действие «{k}».")
        if kind==NEED and not skill:
            raise ValueError("Укажите также, что умеет предмет.")
        if kind in (MOVE,LOC):
            raise ValueError("Это не ответ на текущий вопрос.")
    elif gap and re.fullmatch(LABEL,s):
        if kind==NEED:
            item=planner.cases.phrase(s.split(),"nomn")
            if item and any(p.tag.POS=="INFN" for p in lang.morph.parse(s.split()[0])):
                raise ValueError("Это предмет или действие? Уточните, например «уметь печь».")
            if item:
                if not gap.target:
                    raise ValueError("Уточните цель вместе с предметом действия в новом вопросе.")
                add(item,SUITS,gap.target)
            else:
                action=s.removeprefix("уметь ")
                validate_action(action)
                add(action,NEED,k)
        elif kind==IS:
            y=lang.word(s)
            add(k,IS,y)
            if not any(g.isa(y,r) for r in gap.options):
                raise ValueError("Этот класс не подходит для указанной роли.")
        elif kind==LOC:
            y=lang.word(re.sub(r"^(?:на|в|во) ","",s))
            if not g.isa(y,"место"):
                raise ValueError("Укажите место из словаря.")
            add(k,LOC,y)
        elif kind==CAN:
            x=noun(lang,s)
            if gap.options and x not in gap.options:
                raise ValueError("Назовите одно из средств или объясните его действие целой фразой.")
            if not gap.options and not g.isa(x,"предмет"):
                raise ValueError("Укажите ещё и класс предмета.")
            add(x,CAN,k)
        elif kind==MOVE:
            if s not in gap.options:
                raise ValueError("Выберите одно из предложенных действий.")
            add(s,MOVE,k)
    else:
        raise ValueError("Не понял объяснение целиком.")
    if not rows:
        raise ValueError("Все эти связи уже есть.")
    return tuple(rows)
