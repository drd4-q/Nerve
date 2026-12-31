"""Interactive reasoning, with transient observations and a persistent user graph."""
import sqlite3
import sys
from graph import World, edges, routes
from plan import Planner, Memory, Language, WORDS
from travel import inspect
from personal import Personal, database, explanation, describe

class Session:
    def __init__(self,store,partial=False,assisted=False):
        self.store=store
        raw=World(edges())
        self.fallback=None
        if partial or assisted:
            from links import split
            visible,_=split(raw.edges)
            if assisted:
                from suggest import Proposals
                self.fallback=Proposals(visible)
            self.base=visible.edges+routes()
        else:
            self.base=raw.edges+routes()
        self.known=set(raw.nodes)
        self.memory=Memory()
        self.pending=None
        self.reload()

    def reload(self):
        g=World(self.base+tuple(e for _,e in self.store.items()))
        self.planner=Planner(g,Language(self.known.union(g.nodes)),self.fallback)
        self.planner.memory=self.memory

    def ask(self,text,confirmation=None):
        self.planner.confirmation=confirmation
        try:
            a=self.planner.ask(text)
        finally:
            self.planner.confirmation=None
        self.pending=(text,a.gap) if a.gap else None
        out=str(a)
        if a.gap and a.gap.kind not in ("ride","choice"):
            out+="\nОтвет добавит общую связь в граф «от пользователя». Вес 0,70, другой вес через @. /cancel — отмена."
        elif a.gap:
            out+="\nТолько для этого разговора. /cancel — отмена."
        return out

    def handle(self,text):
        text=text.strip()
        if text=="/reset":
            self.pending=None
            self.planner.memory=self.memory=Memory()
            return "Память разговора очищена. Связи пользователя сохранены."
        if text=="/facts":
            return "\n".join(self.memory.sources()) or "Фактов нет."
        if text=="/links":
            return "\n".join(f"№{i} {describe(e)}" for i,e in self.store.items()) or "Пользовательских связей нет."
        if text=="/undo" or text.startswith("/delete "):
            idx=None
            if text!="/undo":
                raw=text.split(maxsplit=1)[-1].lstrip("№")
                if not raw.isdecimal() or len(raw)>18:
                    return "Укажите номер из /links."
                idx=int(raw)
            if not self.store.remove(idx):
                return "Нет такой пользовательской связи."
            self.pending=None
            self.reload()
            return "Связь удалена."
        if text.startswith("/guess "):
            r,_,h=text[7:].partition("|")
            try:
                from links import guess
                choices=guess(h.strip().casefold(),r.strip().casefold())
                return "Предположение по обучающей части графа — "+", ".join(choices)
            except (ValueError,FileNotFoundError) as err:
                return str(err)
        if not text or text=="/cancel":
            self.pending=None
            return "Отменено."
        if text.startswith("/"):
            return "/links · /undo · /delete номер · /facts · /reset · /cancel · /guess связь | понятие · /quit"
        if "?" in text:
            self.pending=None
            return self.ask(text)
        if self.pending:
            original,gap=self.pending
            reply=text.casefold().strip(" .!")
            if gap.kind=="ride":
                if reply in ("да","на ходу","да, на ходу","можно","едет"):
                    state="yes"
                elif reply in ("нет","не на ходу","нет, не на ходу","нельзя","не едет"):
                    state="no"
                elif inspect(self.planner,WORDS.findall(reply),text,gap.key):
                    state=self.memory.motion[gap.key][0]
                    if state=="uncertain":
                        return "Этого недостаточно. Можно ехать своим ходом? Ответьте «да», «нет» или /cancel."
                else:
                    return "Можно ехать своим ходом? Ответьте «да», «нет» или /cancel."
                return self.ask(original,(gap.key,state))
            if gap.kind=="choice":
                if reply=="нет":
                    self.pending=None
                    return "Отменено."
                if reply=="да" and len(gap.options)==1:
                    reply=gap.options[0]
                if reply not in gap.options:
                    return "Выберите один способ — "+" или ".join(gap.options)+"?"
                return self.ask(original,("choice",reply))
            if reply in ("нет","не знаю","неизвестно"):
                self.pending=None
                return "Отменено."
            try:
                edge=explanation(gap,text,self.planner)
                idx=self.store.add(edge)
            except (ValueError,sqlite3.IntegrityError) as err:
                return f"{err} Повторите ответ или /cancel."
            self.reload()
            return f"Сохранено №{idx} — {describe(edge)}. /undo отменит добавление.\n"+self.ask(original)
        if self.planner.remember(text):
            return "Запомнил."
        return "неизвестно — уточните факт или задайте вопрос."

def main():
    store=Personal(database())
    try:
        session=Session(store,"--partial" in sys.argv,"--assisted" in sys.argv)
        if sys.stdin.isatty():
            print("Цель и вопрос в одной строке. /facts /links /undo /delete номер /cancel /reset /quit")
        for line in sys.stdin:
            if line.strip()=="/quit":
                break
            try:
                print(session.handle(line))
            except sqlite3.Error as exc:
                print("Ошибка базы связей. Проверьте /links.",exc)
    finally:
        store.db.close()

if __name__=="__main__":
    main()
