"""20 mixed dialogues with isolated personal stores and the real C backend."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import unified as ui

def check(folder):
    samples=json.loads((ROOT/"tests/mixed_dialogues.json").read_text())
    assert len(samples)==20
    paths={}
    for name,text in dict(doc="Зонт в гараже. Олег купил хлеб.",skills="Салфеткой протирают экран.",
                          dress="Иглой шьют платья.").items():
        path=folder/(name+".txt")
        path.write_text(text)
        paths[name]=path
    backend=ui.Backend(ROOT/"nerve",False)
    encoder=None
    failures=[]
    turns=0
    try:
        for i,dialogue in enumerate(samples,1):
            backend.send("/reset")
            store=ui.Personal(":memory:")
            try:
                session=ui.Session(backend,store)
                session.facts.encoder=encoder
                console=ui.Console(session)
                for turn,(line,*expected) in enumerate(dialogue,1):
                    previous=session.brain.pending
                    out=session.handle(line.format(**paths))
                    shown=console.display(line,out,previous)
                    if session.brain.pending or session.choice:
                        assert all(x not in shown for x in ("неизвестно","→","Источник","\n")),shown
                        details=console.handle("/why")
                        assert details
                        if session.brain.pending and session.brain.pending[1].kind=="aspect":
                            assert "предложение №1" in details and "шить" in details,details
                    elif not session.brain.pending_turn():
                        assert shown==out,(shown,out)
                    turns+=1
                    if not all(e.casefold() in out.casefold() for e in expected) or (
                            expected[0] in ("да","нет","неизвестно") and out.splitlines()[0]!=expected[0]):
                        failures.append((i,turn,line,expected,out))
                    if os.getenv("MIXED_LOG"):
                        print(i,turn,line,"=>",repr(shown),flush=True)
                encoder=session.facts.encoder
                if i==len(samples):
                    presentation(session)
            finally:
                store.db.close()
    finally:
        backend.close()
    for row in failures:
        print("FAIL",row)
    print(len(samples)-len({r[0] for r in failures}),"/",len(samples),"диалогов,",turns-len(failures),"/",turns,"реплик")
    assert not failures


def presentation(session):
    """A read-only /why must preserve both the question and its eventual answer."""
    console=ui.Console(session)
    say=console.handle
    def short(line,*words):
        result=say(line)
        assert all(w in result for w in words),result
        assert not any(w in result for w in ("неизвестно","→","Источник","вес ","\n")),result
        return result

    say("/reset")
    assert say("/why")=="Пока нет объяснения."
    say("У меня сломан велосипед.")
    question="Мне нужно отремонтировать велосипед в мастерской. Ехать на нём или вести рядом?"
    prompt=short(question,"На ходу","да/нет")
    proof=say("/why")
    assert "У меня сломан велосипед" in proof and "→" in proof and "Источник" in proof,proof
    assert "/why" in say("/help") and proof==say("/why")
    assert short("не понял","На ходу")==prompt and say("/why")==proof
    short("да","на велосипеде","вести рядом")
    assert "велосипед на ходу" in say("/why")
    final=say("вести рядом")
    assert final.startswith("Предположение — вести рядом") and "→" in final and "Источник" in final,final
    assert say("/why")==final
    assert "Какая связь" in say("/no") and say("/why")==final
    say("/cancel")
    short("Чем лучше разрезать бумагу?","ножницы","нож")
    assert "умеет" in say("/why") and "Источник" in say("/why")
    assert say("ножницы").startswith("Предположение — ножницы")
    say("/reset")
    assert say("/why")=="Пока нет объяснения."
    short("Где молоток?","факт","совет")
    assert "молоток" in say("/why")
    assert "Предположение" in say("совет")
    say("Олег пришёл.")
    say("Дима пришёл.")
    short("Он пришёл?","Олег","Дима")
    say("/why")
    assert say("Дима").startswith("да\n")
    final=say("Кто купил зонтик?")
    assert final.startswith("неизвестно") and say("/why")==final,final
    print("OK — короткие уточнения, /why, выбор способа и инструмента, факты и сброс.")


def terminal(folder):
    """Exercise the no-argument executable and reopen the same isolated store."""
    import subprocess
    import sqlite3
    database=folder/"local.sqlite3"
    env=dict(os.environ,NERVE_BRAIN_DB=str(database),NERVE_FEEDBACK=str(folder/"feedback.jsonl"))
    def run(*lines):
        return subprocess.check_output([ROOT/"nerve"],env=env,cwd=ROOT,text=True,timeout=90,
                                       input="\n".join((*lines,"/quit","")))
    def snapshot():
        conn=sqlite3.connect(database)
        try:
            return list(conn.iterdump())
        finally:
            conn.close()
    doc=folder/"doc.txt"
    skills=folder/"skills.txt"
    out=run("/help","У меня сломан велосипед.","Ехать на велосипеде или идти пешком?",
            "нет","Велосипед на ходу?",f"/load {doc}",f"/learn {skills}")
    assert "/load" in out and "/learn" in out and "На ходу ли велосипед" in out,out
    assert "Не могу предложить поездку" in out and "\nнет\n" in out,out
    assert "Предположение — велосипед" not in out and "предложение №1" in out,out
    assert "На ходу ли велосипед? да/нет\nНе могу предложить поездку" in out,out
    assert not any("INSERT INTO" in line for line in snapshot())
    out=run("/facts",f"/learn {skills}","/why","да")
    assert out.startswith("Фактов нет.") and "сохранены" in out,out
    before=snapshot()
    out=run("Чем протереть экран?","/reset","/links")
    assert "Предположение — салфетка" in out and "предложение №1" in out,out
    assert snapshot()==before
    print("OK — запуск ./nerve, уточнение, подтверждение, перезапуск и сохранность связей.")

if __name__=="__main__":
    with TemporaryDirectory() as folder:
        ui.dialog.FEEDBACK=Path(folder)/"feedback.jsonl"
        check(Path(folder))
        terminal(Path(folder))
