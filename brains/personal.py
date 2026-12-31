"""Only explicit answers about general relations go to the persistent overlay."""
import os
from pathlib import Path
import re
import sqlite3
from graph import Edge, IS, NEED, CAN, MOVE, LOC

SOURCE="от пользователя"
WEIGHT=.70

def database():
    return Path(os.environ.get("NERVE_BRAIN_DB",Path.home()/"ds/brain-user.sqlite3"))

class Personal:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS personal(
              id INTEGER PRIMARY KEY AUTOINCREMENT, head TEXT NOT NULL,
              rel TEXT NOT NULL, tail TEXT NOT NULL, weight REAL CHECK(weight>0 AND weight<=1),
              source TEXT NOT NULL, UNIQUE(head,rel,tail))""")

    def items(self):
        return [(i,Edge(*data)) for i,*data in self.db.execute(
            "SELECT id, head, rel, tail, weight, source FROM personal ORDER BY id")]

    def add(self,e):
        with self.db:
            return self.db.execute("INSERT INTO personal(head,rel,tail,weight,source) VALUES(?,?,?,?,?)",
                                   (e.head,e.rel,e.tail,e.weight,SOURCE)).lastrowid

    def remove(self,idx):
        with self.db:
            if idx is None:
                return self.db.execute("DELETE FROM personal WHERE id=(SELECT MAX(id) FROM personal)").rowcount
            return self.db.execute("DELETE FROM personal WHERE id=?",(idx,)).rowcount

def describe(e):
    return f"{e.head} → {e.rel} → {e.tail} ({e.origin}, вес {e.weight:g})"

def explanation(gap, text, planner):
    # No unchecked free text or arbitrary facts. A gap fixes two slots of the triple.
    kind,key=gap.kind,gap.key
    lang,g=planner.lang,planner.world
    value,sep,w=text.casefold().strip(" .!").partition("@")
    weight=float(w.strip().replace(",",".")) if sep else WEIGHT
    if not 0<weight<=1:
        raise ValueError("Вес должен быть больше нуля и не больше единицы.")
    value=" ".join(value.split())
    if not re.fullmatch(r"[а-яё]+(?: [а-яё]+){0,3}",value) or set(value.split())&{
            "да","нет","не","или","если","возможно","наверно","наверное","кажется","может","неизвестно","без"}:
        raise ValueError("Ответьте одним понятием или отмените вопрос.")
    if kind==NEED:
        if value!="присутствие объекта" and not any(p.tag.POS=="INFN" for p in lang.morph.parse(value.split()[0])):
            raise ValueError("Назовите действие в начальной форме.")
        e=Edge(value,kind,key,weight,SOURCE)
    elif kind in (CAN,MOVE):
        value=value.removesuffix(" умеет "+key).removesuffix(" перемещает "+key)
        if kind==CAN:
            value=lang.word(value)
            if value not in gap.options:
                raise ValueError("Выберите одно из предложенных средств.")
        elif value not in gap.options:
            raise ValueError("Выберите одно из предложенных действий.")
        e=Edge(value,kind,key,weight,SOURCE)
    else:
        value=lang.word(re.sub(r"^(?:на|в|во) ","",value))
        if kind==LOC and not g.isa(value,"место"):
            raise ValueError("Укажите обычное место из словаря.")
        if kind==IS and (not any(g.isa(value,x) for x in gap.options) or g.isa(value,key)):
            raise ValueError("Уточните класс, циклы запрещены.")
        e=Edge(key,kind,value,weight,SOURCE)
    if e.head==e.tail or any(x.tail==e.tail for x in g.links(e.head,e.rel)):
        raise ValueError("Такая связь уже есть или ведёт в саму себя.")
    return e
