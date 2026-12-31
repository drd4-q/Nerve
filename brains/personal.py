"""Session-independent user assertions and local weight overrides."""
import os
from pathlib import Path
import sqlite3
from dataclasses import replace
from graph import Edge

SOURCE="от пользователя"
WEIGHT=.70
MIN_WEIGHT=.55

def database():
    return Path(os.environ.get("NERVE_BRAIN_DB",Path.home()/"ds/brain-user.sqlite3"))

def key(e):
    return e.head,e.rel,e.tail

def describe(e):
    weight=f"{e.weight:g}"
    source=e.origin or "исходный граф"
    weak=", слабая, не используется" if e.weight<MIN_WEIGHT else ""
    return f"{e.head} → {e.rel} → {e.tail} ({source}, вес {weight}{weak})"

class Personal:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS personal(
              id INTEGER PRIMARY KEY AUTOINCREMENT, head TEXT NOT NULL,
              rel TEXT NOT NULL, tail TEXT NOT NULL, weight REAL CHECK(weight>0 AND weight<=1),
              source TEXT NOT NULL, UNIQUE(head,rel,tail))""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS adjustments(
              head TEXT NOT NULL, rel TEXT NOT NULL, tail TEXT NOT NULL,
              weight REAL NOT NULL CHECK(weight>0 AND weight<=1), PRIMARY KEY(head,rel,tail))""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS additions(
              id INTEGER PRIMARY KEY, batch INTEGER NOT NULL)""")

    def items(self):
        return [(i,Edge(*data)) for i,*data in self.db.execute(
            "SELECT id, head, rel, tail, weight, source FROM personal ORDER BY id")]

    def changes(self):
        return {(h,r,t):w for h,r,t,w in self.db.execute("SELECT head,rel,tail,weight FROM adjustments")}

    def add(self,edges):
        ids=[]
        with self.db:
            for e in edges:
                i=self.db.execute("INSERT INTO personal(head,rel,tail,weight,source) VALUES(?,?,?,?,?)",
                                  (*key(e),e.weight,SOURCE)).lastrowid
                ids.append(i)
                self.db.execute("INSERT INTO additions VALUES(?,?)",(i,ids[0]))
        return ids

    def remove(self,idx):
        with self.db:
            if idx is None:
                row=self.db.execute("SELECT MAX(id) FROM personal").fetchone()
                if row[0] is None:
                    return False
                group=self.db.execute("SELECT id FROM additions WHERE batch=(SELECT batch FROM additions WHERE id=?)",
                                      row).fetchall()
                rows=group or [row]
            else:
                rows=[(idx,)]
            n=self.db.executemany("DELETE FROM personal WHERE id=?",rows).rowcount
            self.db.executemany("DELETE FROM additions WHERE id=?",rows)
            return n

    def feedback(self,proof,positive):
        revised=[]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            user={key(e):e for _,e in self.items()}
            changes=self.changes()
            for e in proof:
                k=key(e)
                current=user[k].weight if k in user else changes.get(k,e.weight)
                if current!=e.weight or (e.origin==SOURCE and k not in user):
                    raise ValueError("Граф изменился. Задайте вопрос ещё раз.")
                w=round(min(1.,current+.05) if positive else max(.01,current-.50),3)
                if k in user:
                    self.db.execute("UPDATE personal SET weight=? WHERE head=? AND rel=? AND tail=?",(w,*k))
                else:
                    self.db.execute("INSERT OR REPLACE INTO adjustments VALUES(?,?,?,?)",(*k,w))
                revised.append(replace(e,weight=w))
        return revised
