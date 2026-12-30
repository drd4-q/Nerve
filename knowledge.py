"""Small indexed Wikidata slice. All answers are checked by the C reasoner."""
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
from build_knowledge import key,valid,ROOT

UNKNOWN = "неизвестно"
CAPITAL = "столица"
COUNTRY = "страна"
MAX_IMPORT = 64

@dataclass(frozen=True)
class Query:
    subject: str
    relation: str
    value: str
    neg: bool=False
    mode: str="check"

    def command(self,sign="?",kind=None):
        op=kind or ("r" if self.relation else "m")
        fields=[sign,("!" if self.neg else "")+op,self.subject]
        if self.relation:
            fields.append(self.relation)
        return " ".join(fields+[self.value])


class Knowledge:
    def __init__(self,path=ROOT/"knowledge.sqlite3"):
        self.db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
        self.db.execute("PRAGMA cache_size=-256")
        self.loaded=0

    def close(self):
        self.db.close()

    def lookup(self,word):
        k=key(word)
        exact=self.db.execute("SELECT name FROM entity WHERE name=?",(k,)).fetchone()
        if exact:
            return exact[0]
        rows=self.db.execute("""SELECT name FROM word JOIN entity ON entity=id
                                WHERE word=? AND whole=1 LIMIT 2""",(k,)).fetchall()
        return rows[0][0] if len(rows)==1 else None

    def label(self,k):
        row=self.db.execute("SELECT label FROM entity WHERE name=?",(k,)).fetchone()
        return row[0] if row else k.replace("-"," ").capitalize()

    def search(self,word):
        ids=self.db.execute("SELECT DISTINCT entity FROM word WHERE word=? LIMIT 32",(key(word),))
        found=set()
        for (q,) in ids:
            for row in self.db.execute("""SELECT a.label,f.k,f.p,b.label,f.statement
                    FROM fact f JOIN entity a ON a.id=f.s JOIN entity b ON b.id=f.o
                    WHERE f.s=? OR f.o=? LIMIT 64""",(q,q)):
                if row not in found:
                    found.add(row)
                    yield row

    def parse(self,text):
        """Closed grammar. Only complete, undated geographic and class statements."""
        s=" ".join(text.casefold().strip().rstrip("?.!").split())
        s=re.sub(r" +[-–—] +|[–—]"," — ",s).strip()
        if not re.fullmatch("[а-яё —-]+",s) or len(s)>180:
            return None
        ask=text.endswith("?")
        def term(raw):
            return self.lookup(raw) or (key(raw) if valid(raw) else "")
        def pair(a,p,b,neg):
            x,y=term(a),term(b)
            if not x or not y or x==y or (not self.lookup(a) and not self.lookup(b) and not p):
                return None
            if not ask and not (self.lookup(a) or self.lookup(b)):
                return None
            # Unknown names are allowed as conversational overrides. Do not
            # silently absorb an unparsed clause into a multiword name.
            if any(" " in t and not self.lookup(t) for t in (a,b)):
                return None
            return Query(x,p,y,bool(neg)),ask
        m=re.fullmatch(r"(?:(?:какая |как называется )?столица (?:у )?|какой город (?:является столицей|— столица) )(.+)",s)
        if m and " — " not in m[1] and "какой страны" not in s and (ask or not text.endswith(".")):
            return Query(term(m[1]),CAPITAL,"",mode="open"),True
        m=re.fullmatch(r"(?:в какой стране (?:находится |расположен )?|где находится )(.+)",s)
        if m and (s.startswith("в какой") or self.lookup(m[1])):
            return Query(term(m[1]),COUNTRY,"",mode="open"),True
        m=re.fullmatch(r"(?:(.+?) (?:— )?столица какой страны|столица какой страны (.+))",s)
        if m:
            return Query("",CAPITAL,term(m[1] or m[2]),mode="reverse"),True
        m=re.fullmatch(r"к какому классу (?:животных )?относится (.+)",s)
        if m:
            return Query(term(m[1]),"","",mode="class"),True
        m=re.fullmatch(r"(?:что такое|кто так(?:ой|ая|ие)) (.+)",s)
        if m and (self.lookup(m[1]) or ask):
            return Query(term(m[1]),"","",mode="type"),True
        m=re.fullmatch(r"столица (.+?) — (?:это )?(не )?(.+)",s)
        if m:
            return pair(m[1],CAPITAL,m[3],m[2])
        m=re.fullmatch(r"(.+?) (?:— )?(?:это )?(не )?(?:столица|является столицей) (.+)",s)
        if m:
            return pair(m[3],CAPITAL,m[1],m[2])
        m=re.fullmatch(r"(.+?) (не )?(?:находится |расположен )?в (.+)",s)
        if m and self.lookup(m[1]):
            dest=self.lookup(m[3])
            if dest and not self.db.execute("""SELECT 1 FROM fact JOIN entity ON s=id
                    WHERE name=? AND k='m' AND o='Q6256'""",(dest,)).fetchone():
                return None
            if dest:
                return pair(m[1],COUNTRY,m[3],m[2])
        m=re.fullmatch(r"(.+?) не (?:является |относится к )(.+)",s)
        if m:
            return pair(m[1],"",m[2],True)
        m=re.fullmatch(r"(.+?) (?:— (?:это )?|это |является |относится к )(не )?(.+)",s)
        if m:
            return pair(m[1],"",m[3],m[2])
        if ask or " не " in s:
            words=s.split()
            for i in range(1,len(words)):
                left=" ".join(words[:i])
                right=" ".join(words[i:])
                if self.lookup(left) and self.lookup(right.removeprefix("не ")) and (ask or right.startswith("не ")):
                    return pair(left,"",right.removeprefix("не "),right.startswith("не "))
        return None

    def edges(self,name,p,reverse=False):
        a,b=("o","s") if reverse else ("s","o")
        return self.db.execute(f"""SELECT f.k,y.name,y.class,f.statement FROM entity x
            JOIN fact f ON f.{a}=x.id JOIN entity y ON f.{b}=y.id
            WHERE x.name=? AND f.p=? ORDER BY y.name LIMIT ?""",(name,p,MAX_IMPORT+1)).fetchall()

    def answer(self,q,backend):
        """Load a bounded neighbourhood temporarily, then discard even on failure."""
        self.loaded=0
        if not q.subject and not (q.mode=="reverse" and q.value):
            return UNKNOWN
        local=[]
        for c in backend.records.values():
            if (c["source"]!="FACT" or c["time"]!=-1 or c.get("place") or
                    c.get("participant") or c.get("when") or c["missing"]):
                continue
            a=c["claim"]
            if a["kind"] not in ("RELATION","MEMBER"):
                continue
            local.append(Query(key(a["subject"]),a["action"],key(a["value"]),a["neg"]))
        try:
            backend.send("/begin")
            result = self._resolve(q,backend,local)
            if result==UNKNOWN and backend.full:
                if q.mode=="check":
                    if backend.problem:
                        result += "\n"+backend.problem
                    elif not q.relation:
                        result += f"\nНе установлено, относится ли «{self.label(q.subject)}» к группе «{self.label(q.value)}»."
                    else:
                        result += "\nНет данных, верно ли «"+backend.words.line(q.command())+"»."
                else:
                    what = {"class":"класс","type":"тип","reverse":"страну",
                            "open":"столицу" if q.relation==CAPITAL else "страну"}[q.mode]
                    name = self.label(q.subject or q.value)
                    if q.mode=="open" and q.relation==CAPITAL:
                        result += "\nНе удалось установить столицу "+backend.words.noun(name,"gent")+"."
                    else:
                        result += f"\nНе удалось установить {what} для «{name}»."
            return result
        finally:
            backend.send("/rollback")

    def _resolve(self,q,backend,local):
        sources={}
        targets=set()
        evidence=[]
        # In document sessions answers must follow from local premises.
        edges = (lambda *args: ()) if backend.document else self.edges
        def add(edge,kind,guid):
            if self.loaded>=MAX_IMPORT:
                return False
            out,applied=backend.send(edge.command("+",kind))
            if len(applied)!=1 or not applied[0][0]:
                return False
            sources[applied[0][0]]=(edge,guid)
            self.loaded+=1
            return True
        def blocked(edge):
            return any(x.subject==edge.subject and x.relation==edge.relation and
                       (x.value==edge.value or (edge.relation and not x.neg)) for x in local)
        if q.mode=="check":
            targets.add((q.subject,q.value))
        if q.relation:
            reverse=q.mode=="reverse"
            for x in local:
                if x.relation==q.relation and not x.neg and q.mode!="check" and (
                        x.value==q.value if reverse else x.subject==q.subject):
                    targets.add((x.subject,x.value))
            for k,other,_,guid in edges(q.value if reverse else q.subject,q.relation,reverse):
                edge=Query(other,q.relation,q.value) if reverse else Query(q.subject,q.relation,other)
                if blocked(edge) or (q.mode=="check" and q.value!=other):
                    continue
                if not add(edge,k,guid):
                    return UNKNOWN
                targets.add((edge.subject,edge.value))
        else:
            # The initial taxon stands for an arbitrary member of that
            # taxon. Its ancestors are ordinary SUBSET premises.
            pending=[q.subject]
            denied={x.value for x in local if not x.relation and x.neg and x.subject==q.subject}
            for x in local:
                if not x.relation and not x.neg and x.subject==q.subject and x.value not in denied:
                    isclass=self.db.execute("SELECT class FROM entity WHERE name=?",(x.value,)).fetchone()
                    if isclass and isclass[0] and q.subject in pending:
                        pending.remove(q.subject)
                    pending.append(x.value)
                    if q.mode=="type" or (q.mode=="class" and isclass and isclass[0]):
                        targets.add((q.subject,x.value))
            seen=set()
            while pending:
                name=pending.pop()
                if name in seen or name in denied or name==q.value:
                    continue
                seen.add(name)
                for k,parent,isclass,guid in edges(name,""):
                    if parent in denied or (name!=q.subject and k!="b"):
                        continue
                    edge=Query(name,"",parent)
                    first=name==q.subject
                    if not blocked(edge) and not add(edge,"m" if first else "b",guid):
                        return UNKNOWN
                    if (q.mode=="class" and isclass) or (q.mode=="type" and first):
                        targets.add((q.subject,parent))
                    if q.mode!="type" and not (q.mode=="class" and isclass):
                        pending.append(parent)
        replies=[]
        reasons=[]
        used={}
        for s,o in sorted(targets):
            check=Query(s,q.relation,o,q.neg)
            reply,_=backend.send(check.command())
            answer=reply.strip().splitlines()[0] if reply.strip() else ""
            if not backend.proof or answer not in ("да","нет") or (q.mode!="check" and answer!="да"):
                continue
            evidence.extend(backend.proof)
            replies.append(answer if q.mode=="check" else self.label(s if q.mode=="reverse" else o))
            if q.mode=="check" and backend.full:
                if not any(i in sources for i in backend.proof) and (direct:=backend.direct_reason()):
                    return answer+"\n"+direct
                reasons = [backend.evidence[i] for i in backend.proof if i not in sources and i in backend.evidence]
            for i in backend.proof:
                if i in sources:
                    used[i]=sources[i]
        if not replies:
            return UNKNOWN
        result=", ".join(dict.fromkeys(replies))
        if used:
            proof=[]
            for edge,guid in used.values():
                a,b=self.label(edge.subject),self.label(edge.value)
                if edge.relation:
                    proof.append(f"{a} → {edge.relation} → {b}")
                elif proof and proof[-1].endswith(" → "+a):
                    proof[-1]+=" → "+b
                else:
                    proof.append(a+" → "+b)
            if q.mode=="check" and backend.full:
                reasons.append("в Wikidata есть связь «"+" · ".join(proof)+"»")
            else:
                result+="\nИз базы Wikidata · "+" · ".join(proof)
        if reasons:
            result+="\n"+backend.words.reason(reasons)
        if refs:=backend.citations(evidence):
            result+="\n"+refs.rstrip()
        return result
