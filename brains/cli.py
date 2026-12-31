"""Interactive planner. Persistent edits are explicit, atomic and reversible."""
from dataclasses import replace
import re
import sqlite3
import sys
from actions import explain
from cases import TOKEN
from graph import SUITS, World, edges, routes, IS, LOC, AT
from plan import Planner, Memory, Language, WORDS
from personal import Personal, database, describe, key, MIN_WEIGHT
from teaching import example, natural, confirmation, valid_class, draft
from tools import criteria, parse_reply, noun
from travel import inspect, alternatives as option_list
from reading import Review, safe

HELP="/learn файл · /report · /skipped · /yes · /no · /links · /undo · /delete номер · /facts · /reset · /cancel · /guess связь | понятие · /quit"

class Session:
    def __init__(self,store,partial=False,assisted=False):
        self.store=store
        raw=World(edges())
        self.fallback=None
        self.classes={e.tail for e in (*raw.edges,*routes()) if e.rel==IS}
        self.base=raw.edges
        if partial or assisted:
            from links import split
            visible,_=split(raw.edges)
            if assisted:
                from suggest import Proposals
                self.fallback=Proposals(visible)
            self.base=visible.edges
        self.base+=routes()+tuple(criteria())
        self.known=set(raw.nodes)
        self.memory=Memory()
        self.reading=None
        self.clear()
        self.reload()

    def clear(self):
        self.last_answer=None
        self.pending=None
        self.review=None
        self.proof=()
        self.aspect=None
        self.correction=False
        self.comparison=None
        self.prompt=""

    def reload(self):
        weights=self.store.changes()
        self.adjusted=[replace(e,weight=weights[key(e)]) if key(e) in weights else e for e in self.base]
        self.user=self.store.items()
        self.references={}
        for _,head,rel,tail,path,num,sentence,_ in self.store.citations():
            self.references.setdefault((head,rel,tail),[]).append(
                f"из текста · {safe(path)}, предложение №{num} — «{safe(sentence)}»")
        self.invalid=set()
        active=[e for e in self.adjusted if e.weight>=MIN_WEIGHT]
        root=World(active)
        for i,e in self.user:
            if e.rel==IS and not valid_class(root,e.head,e.tail,self.classes):
                self.invalid.add(i)
            elif e.weight>=MIN_WEIGHT:
                active.append(e)
        all_edges=self.adjusted+[e for _,e in self.user]
        vocab=self.known.union(x for e in all_edges for x in (e.head,e.tail))
        self.existing={key(e) for e in all_edges}
        self.planner=Planner(World(active),Language(vocab),self.fallback)
        self.planner.blocked=self.existing.difference(key(e) for e in active)
        self.planner.memory=self.memory
        self.planner.actions.disabled=self.store.disabled_aspects()
        self.planner.actions.decisions=self.store.aspect_decisions()
        for _,head,rel,tail,_,_,sentence,_ in self.store.citations():
            if rel in (LOC,AT):
                loc=self.planner.cases.location(TOKEN.findall(sentence.casefold()))
                if loc and loc[0]==tail:
                    self.planner.prepositions.setdefault((head,rel,tail),set()).add(loc[2])

    def ask(self,text,selection=None):
        self.planner.confirmation=selection or self.comparison
        try:
            a=self.planner.ask(text)
        finally:
            self.planner.confirmation=None
        self.last_answer=a  # Keep the unabridged proof for the unified console.
        self.proof=tuple(dict.fromkeys(e for e in a.evidence if e.weight and key(e) in self.existing))
        self.aspect=a.aspect
        self.pending=(text,a.gap) if a.gap else None
        self.prompt=""
        if a.gap:
            gap=a.gap
            if gap.kind=="aspect":
                self.prompt=a.chain[-1]
                return self.prompt
            help_text={"ride":"Пример ответа — «да» или «нет».",
                       "choice":"Пример ответа — «"+(gap.options[0] if gap.options else "да")+"».",
                       "tools":"Например, «ножницы и нож» или «важен ровный край»."}
            if gap.kind in help_text:
                self.prompt=help_text[gap.kind]+" /cancel — выйти."
            else:
                self.prompt=example(gap)+" После ответа покажу, что сохранить. /cancel — выйти."
        out=str(a)+("\n"+self.prompt if self.prompt else "")
        sources=dict.fromkeys(c for e in self.proof for c in self.references.get(key(e),()))
        if sources:
            out+="\n"+"\n".join(sources)
        if a.gap:
            self.prompt=a.chain[-1]+" "+self.prompt
        return out

    def repeat(self):
        if self.correction:
            return self.pick_prompt()
        if self.review:
            return confirmation(self.review)
        return self.prompt

    def pick_prompt(self):
        lines=[f"{i}. {natural(e)} ({e.weight:g})" for i,e in enumerate(self.proof,1)]
        if self.aspect:
            lines.append(f"{len(lines)+1}. {explain(self.aspect)} — отключить только пару, сохранить вес факта")
        return "Какая связь неверна?\n"+"\n".join(lines)+"\nНапример, «1». /cancel — ничего не менять."

    def rate(self,proof,positive):
        rows=self.store.feedback(proof,positive)
        self.clear()
        self.reload()
        return ("Подтверждено." if positive else "Изменена только указанная связь.")+"\n"+"\n".join(map(describe,rows))

    def teach(self,text,gap=None):
        try:
            self.review=draft(text,gap,self.planner,self.classes,self.existing)
        except ValueError as exc:
            return str(exc)+" "+(self.prompt or "Например, «игла это инструмент, ей можно прошить».")
        return confirmation(self.review)

    def confirm(self,reply):
        if reply in ("нет","/no"):
            if any(e.rel==SUITS for e in self.review):
                self.clear()
            else:
                # Allow a corrected explanation, without repeating the original question.
                self.review=None
                self.prompt="Можно уточнить ответ или выйти через /cancel." if self.pending else ""
            return "Ничего не записано."
        if reply not in ("да","/yes"):
            return confirmation(self.review)
        rows=self.review
        ids=self.store.add(rows)
        original=self.pending[0] if self.pending else None
        comparison=self.comparison
        self.clear()
        self.reload()
        out="\n".join(f"Сохранено №{i} — {describe(e)}" for i,e in zip(ids,rows))
        if original:
            self.comparison=comparison
            out+="\n"+self.ask(original)
        return out

    def show(self):
        changed=self.store.changes()
        items=[f"№{i} {describe(e)}"+(" — неверный класс, не используется" if i in self.invalid else "")
               for i,e in self.user]
        items.extend(describe(e) for e in self.adjusted if key(e) in changed)
        items.extend(f"Отключена видовая пара — {a} = {b}"
                     for a,b in sorted(self.planner.actions.disabled))
        for (a,b,obj,role),ok in sorted(self.planner.actions.decisions.items()):
            status="да" if ok else "нет"
            items.append(f"Видовая пара {a} = {b} · {role} · {obj} — {status}")
        for triple,refs in self.references.items():
            items.append(" → ".join(triple)+"\n  "+"\n  ".join(refs))
        return "\n".join(items) or "Пользовательских связей нет."

    def learn(self,name):
        try:
            report=Review.load(name,self.planner,self.classes)
        except (OSError,UnicodeError,RuntimeError,ValueError) as exc:
            return "Не удалось открыть текст UTF-8. "+safe(str(exc))
        self.clear()
        self.reading=report
        return report.prompt(self.existing)

    def decide(self,reply):
        report=self.reading
        c=report.current
        if reply=="/cancel":
            report.stopped=True
            return "Остальные связи не записаны. "+report.summary()
        if reply in ("да","/yes"):
            known=key(c.edge) in self.existing
            result=self.store.accept(c,report.path,known)
            report.accepted+=1
            report.added+=result=="new"
            report.duplicates+=result=="duplicate"
            msg={"new":"Связь и источник сохранены.","source":"Добавлен источник. Вес не изменён.",
                 "duplicate":"Этот источник уже сохранён."}[result]
            if result!="duplicate":
                self.reload()
        elif reply in ("нет","/no"):
            msg="Пропущено."
        else:
            return report.prompt(self.existing)
        report.cursor+=1
        return msg+"\n"+report.prompt(self.existing)

    def handle(self,text):
        text=text.strip()
        if text in ("/report","/skipped"):
            if self.reading is None:
                return "Сначала укажите /learn файл."
            return self.reading.summary() if text=="/report" else self.reading.omissions()
        if self.reading and self.reading.current and text not in ("/links","/facts","/reset"):
            return self.decide(text.casefold().strip(" .!"))
        if text=="/learn" or text.startswith("/learn "):
            return self.learn(text[6:].strip())
        if not text:
            return self.repeat()
        if text=="/reset":
            if self.reading:
                self.reading.stopped=True
            self.clear()
            self.planner.memory=self.memory=Memory()
            return "Память разговора очищена. Связи пользователя сохранены."
        if text=="/facts":
            return "\n".join(self.memory.sources()) or "Фактов нет."
        if text=="/links":
            return self.show()
        if text=="/undo" or text.startswith("/delete "):
            idx=None
            if text!="/undo":
                raw=text.split(maxsplit=1)[-1].lstrip("№")
                if not raw.isdecimal() or len(raw)>18:
                    return "Укажите номер из /links."
                idx=int(raw)
            n=self.store.remove(idx)
            if not n:
                return "Нет такой пользовательской связи."
            self.clear()
            self.reload()
            if n=="source":
                return "Источник удалён. Прежняя связь сохранена."
            return "Связь удалена." if n==1 else f"Удалено связей — {n}."
        if text.startswith("/guess "):
            r,_,h=text[7:].partition("|")
            try:
                from links import guess
                choices=guess(h.strip().casefold(),r.strip().casefold())
                return "Предположение по обучающей части графа — "+", ".join(choices)
            except (ValueError,FileNotFoundError) as err:
                return str(err)
        if text=="/cancel":
            self.clear()
            return "Отменено."
        reply=text.casefold().strip(" .!")
        if "?" in text and not text.startswith("/"):
            following=self.pending and self.pending[1].kind=="tools"
            if following and not self.review and not self.correction:
                words=WORDS.findall(reply)
                # “ножницы или нож?” can be an answer to a comparison request.
                if not any(w in {"где","когда","кто","что","чем","как"} or
                           any(t.tag.POS=="INFN" for t in self.planner.lang.morph.parse(w)) for w in words):
                    reply=reply.rstrip("? ")
                else:
                    following=False
            else:
                following=False
            if not following:
                self.clear()
                return self.ask(text)
        if self.review:
            return self.confirm(reply)
        if self.correction:
            n=reply.lstrip("№")
            if self.aspect and n==str(len(self.proof)+1):
                a,b=self.aspect
                self.store.disable_aspect(self.aspect)
                self.clear()
                self.reload()
                return f"Отключена только пара {a} = {b}. Вес факта сохранён."
            if not n.isdecimal() or len(n)>6 or not 1<=int(n)<=len(self.proof):
                return self.pick_prompt()
            return self.rate([self.proof[int(n)-1]],False)
        if self.pending and self.pending[1].kind=="aspect" and reply in ("да","нет","/yes","/no"):
            original,gap=self.pending
            approved=reply in ("да","/yes")
            self.store.decide_aspect(gap.decision,approved)
            self.clear()
            self.planner.actions.decisions=self.store.aspect_decisions()
            if approved:
                return self.ask(original)
            return "неизвестно\nЗапомнил, что для этой задачи действия различаются."
        if text in ("/yes","/no"):
            if not self.proof and not (self.aspect and text=="/no"):
                return "Нет цепочки для оценки. "+self.repeat()
            if text=="/yes":
                return self.rate(self.proof,True)
            self.correction=True
            return self.pick_prompt()
        if text.startswith("/"):
            return HELP
        if self.pending:
            original,gap=self.pending
            if gap.kind=="aspect":
                return self.repeat()
            if gap.kind=="ride":
                if reply in ("да","на ходу","да, на ходу","можно","едет"):
                    state="yes"
                elif reply in ("нет","не на ходу","нет, не на ходу","нельзя","не едет"):
                    state="no"
                elif inspect(self.planner,WORDS.findall(reply),text,gap.key):
                    state=self.memory.motion[gap.key][0]
                    if state=="uncertain":
                        return "Этого недостаточно. Можно ехать своим ходом? "+self.prompt
                else:
                    return "Можно ехать своим ходом? "+self.prompt
                return self.ask(original,(gap.key,state))
            if gap.kind=="choice":
                if reply=="нет":
                    return self.handle("/cancel")
                if reply=="да" and len(gap.options)==1:
                    reply=gap.options[0]
                if reply not in gap.options:
                    return "Выберите один способ — "+option_list(gap.options)+". "+self.prompt
                return self.ask(original,("choice",reply))
            if gap.kind=="tools":
                if reply=="нет":
                    return self.handle("/cancel")
                lang=self.planner.lang
                alternatives=parse_reply(lang,reply)
                if alternatives:
                    if not all(alternatives) or len(set(alternatives))!=len(alternatives):
                        return "Уточните разные варианты. "+self.prompt
                    self.comparison=("tools",alternatives,[],None)
                elif noun(lang,reply) in gap.options:
                    self.comparison=("tools",gap.options,[],noun(lang,reply))
                else:
                    self.comparison=("tools",gap.options,WORDS.findall(reply),None)
                return self.ask(original)
            if reply in ("нет","не знаю","неизвестно"):
                return self.handle("/cancel")
            return self.teach(text,gap)
        self.clear()
        if self.planner.remember(text):
            return "Запомнил."
        return self.teach(text)

def main():
    store=Personal(database())
    try:
        session=Session(store,"--partial" in sys.argv,"--assisted" in sys.argv)
        if sys.stdin.isatty():
            print("Цель и вопрос в одной строке. "+HELP)
        for line in sys.stdin:
            if line.strip()=="/quit":
                break
            try:
                out=session.handle(line)
                if out:
                    print(out)
            except (sqlite3.Error,ValueError) as exc:
                print("Не удалось выполнить запрос.",exc)
    finally:
        store.db.close()

if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
