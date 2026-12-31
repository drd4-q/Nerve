"""Session-independent user assertions and local weight overrides."""
import os
from pathlib import Path
import sqlite3
from dataclasses import replace
from graph import Edge

SOURCE="от пользователя"
WEIGHT=.70
TEXT="из текста"
TEXT_WEIGHT=.55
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

            self.db.execute("""CREATE TABLE IF NOT EXISTS citations(
              id INTEGER PRIMARY KEY AUTOINCREMENT, head TEXT NOT NULL, rel TEXT NOT NULL,
              tail TEXT NOT NULL, file TEXT NOT NULL, number INTEGER NOT NULL, sentence TEXT NOT NULL,
              created INTEGER, UNIQUE(head,rel,tail,file,number,sentence))""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS history(
              seq INTEGER PRIMARY KEY, batch INTEGER, citation INTEGER)""")

            self.db.execute("""CREATE TABLE IF NOT EXISTS disabled_aspects(
              impf TEXT NOT NULL, perf TEXT NOT NULL, PRIMARY KEY(impf,perf))""")

            self.db.execute("""CREATE TABLE IF NOT EXISTS aspect_decisions(
              impf TEXT NOT NULL, perf TEXT NOT NULL, patient TEXT NOT NULL, role TEXT NOT NULL,
              approved INTEGER NOT NULL CHECK(approved IN (0,1)),
              PRIMARY KEY(impf,perf,patient,role))""")

    def aspect_decisions(self):
        return {tuple(k):bool(ok) for *k,ok in self.db.execute(
                "SELECT impf,perf,patient,role,approved FROM aspect_decisions")}

    def decide_aspect(self,key,approved):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO aspect_decisions VALUES(?,?,?,?,?)",(*key,int(approved)))

    def disabled_aspects(self):
        return frozenset(self.db.execute("SELECT impf,perf FROM disabled_aspects"))

    def disable_aspect(self,pair):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO disabled_aspects VALUES(?,?)",pair)

    def citations(self):
        return self.db.execute("SELECT id,head,rel,tail,file,number,sentence,created FROM citations ORDER BY id").fetchall()

    def items(self):
        return [(i,Edge(*data)) for i,*data in self.db.execute(
            "SELECT id, head, rel, tail, weight, source FROM personal ORDER BY id")]

    def changes(self):
        return {(h,r,t):w for h,r,t,w in self.db.execute("SELECT head,rel,tail,weight FROM adjustments")}

    def _insert(self,edges):
        ids=[]
        for e in edges:
            i=self.db.execute("INSERT INTO personal(head,rel,tail,weight,source) VALUES(?,?,?,?,?)",
                              (*key(e),e.weight,e.origin or SOURCE)).lastrowid
            ids.append(i)
            self.db.execute("INSERT INTO additions VALUES(?,?)",(i,ids[0]))
        self.db.execute("INSERT INTO history(batch) VALUES(?)",(ids[0],))
        return ids

    def add(self,edges):
        with self.db:
            return self._insert(edges)

    def accept(self,candidate,path,known):
        e=candidate.edge
        values=(*key(e),path,candidate.number,candidate.sentence)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("""SELECT 1 FROM citations WHERE head=? AND rel=? AND tail=?
                                  AND file=? AND number=? AND sentence=?""",values).fetchone():
                return "duplicate"
            created=None if known else self._insert((e,))[0]
            ref=self.db.execute("""INSERT INTO citations(head,rel,tail,file,number,sentence,created)
                                   VALUES(?,?,?,?,?,?,?)""",(*values,created)).lastrowid
            if known:
                self.db.execute("INSERT INTO history(citation) VALUES(?)",(ref,))
            return "source" if known else "new"

    def remove(self,idx):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if idx is None:
                last=self.db.execute("SELECT batch,citation FROM history ORDER BY seq DESC LIMIT 1").fetchone()
                if last and last[1]:
                    self.db.execute("DELETE FROM citations WHERE id=?",(last[1],))
                    self.db.execute("DELETE FROM history WHERE citation=?",(last[1],))
                    return "source"
                if last:
                    rows=self.db.execute("SELECT id FROM additions WHERE batch=?",(last[0],)).fetchall()
                else:
                    # Databases created before the source history was introduced.
                    row=self.db.execute("SELECT MAX(id) FROM personal").fetchone()
                    if row[0] is None:
                        return False
                    rows=self.db.execute("SELECT id FROM additions WHERE batch=(SELECT batch FROM additions WHERE id=?)",
                                         row).fetchall() or [row]
            else:
                rows=[(idx,)]
            for row in rows:
                self.db.execute("""DELETE FROM citations WHERE (head,rel,tail) IN
                                   (SELECT head,rel,tail FROM personal WHERE id=?)""",row)
            n=self.db.executemany("DELETE FROM personal WHERE id=?",rows).rowcount
            self.db.executemany("DELETE FROM additions WHERE id=?",rows)
            self.db.execute("""DELETE FROM history
                               WHERE (batch IS NOT NULL AND batch NOT IN (SELECT batch FROM additions))
                               OR (citation IS NOT NULL AND citation NOT IN (SELECT id FROM citations))""")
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
                if current!=e.weight or (e.origin in (SOURCE,TEXT) and k not in user):
                    raise ValueError("Граф изменился. Задайте вопрос ещё раз.")
                w=round(min(1.,current+.05) if positive else max(.01,current-.50),3)
                if k in user:
                    self.db.execute("UPDATE personal SET weight=? WHERE head=? AND rel=? AND tail=?",(w,*k))
                else:
                    self.db.execute("INSERT OR REPLACE INTO adjustments VALUES(?,?,?,?)",(*k,w))
                revised.append(replace(e,weight=w))
        return revised
