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
                    repairs(session,folder)
                    item_names(session,folder)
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


def repairs(session,folder):
    console=ui.Console(session)
    say=console.handle
    def check(line,expected):
        out=say(line)
        assert expected in out,(line,expected,out)
        return out

    cases=[
        ("у меня сломался велосипед, куда мне идти?", "велосипед","Велосипед сломан?","да"),
        ("Разбился у меня телефон, что делать?", "телефон","Телефон разбит?","да"),
        ("Часы у меня сломались, где?", "часы","Часы сломаны?","да"),
        ("У меня перестал работать чайник, куда пойти?", "чайник","Чайник работает?","нет"),
        ("Лампа сломалась у меня, что мне делать?", "лампу","Лампа сломана?","да"),
        ("Порвалась у меня рубашка, куда обратиться?", "рубашку","Рубашка порвана?","да"),
        ("У меня разбилось зеркало, что с ним делать?", "зеркало","Зеркало разбилось?","да"),
        ("Перестали работать часы, куда идти?", "часы","Часы работают?","нет"),
        ("Дрель перестала работать, что делать?", "дрель","Дрель перестала работать?","да"),
        ("У меня сломан телефон, что делать?", "телефон","У меня есть телефон?","да"),
    ]
    for text,item,q,gold in cases:
        say("/reset")
        assert say(text)==f"Хотите починить {item}? да/нет",text
        check("/why","факт разговора")
        out=check("да","Не знаю, где")
        assert out==say("/why") and "Предположение" not in out
        assert say(q).splitlines()[0]==gold,(text,q,say("/facts"))
    say("/reset")
    check("Маша купила книгу, что она купила?","книгу")
    check("Кто купил книгу?","Маша")
    say("/reset")
    check("В мастерской чинят велосипеды.","Запомнил")
    check("Сломался велосипед.","Запомнил")
    check("Куда мне идти?","Хотите починить велосипед?")
    out=check("да","Предположение — в мастерской")
    assert "В мастерской чинят велосипеды." in out and "гараж" not in out
    assert "мастерской" in say("Где починить велосипед?")
    check("Я починил велосипед.","Запомнил")
    assert "Хотите починить" not in say("Куда идти?")
    for text in ("Олег не работает.","Если сломается телефон, что делать?",
                 "Маша сказала, что телефон сломан.","У меня не сломался телефон.",
                 "У меня сломалась велосипед.","Я хочу сломать чайник."):
        say("/reset")
        assert "Хотите починить" not in say(text),text
        assert "Хотите починить" not in say("Что делать?"),text
    say("/reset")
    say("Чайник не работает.")
    assert say("Чайник перестал работать?")=="неизвестно"
    check("Телефон разбился, что делать?","починить телефон?")
    check("нет","Уточните")
    check("Куда идти?","чайник или телефон")
    check("чайник","починить чайник?")
    say("/cancel")
    say("/reset")
    path=folder/"repair.txt"
    path.write_text("В сервисе ремонтируют телефоны.")
    check("/learn "+str(path),"предложение №1")
    check("да","сохранены")
    check("У меня сломался телефон, куда идти?","починить телефон?")
    out=check("да","Предположение — в сервисе")
    assert "предложение №1" in out and "В сервисе ремонтируют телефоны." in out
    check("Где починить часы?","Не знаю")
    check("В сервисе не чинят телефоны.","Запомнил")
    check("Где починить телефон?","Не знаю")
    path.write_text("В мастерской чинят телефоны.")
    check("/load "+str(path),"принято 1")
    out=check("Где починить телефон?","Предположение — в мастерской")
    assert "предложение №1" in out
    say("/reset")
    check("Где починить телефон?","Предположение — в сервисе")
    print("OK — 10 вариантов поломки, переспрос, отмена, ремонт, защита от неверных выводов и источники.")


def item_names(session,folder):
    say=ui.Console(session).handle
    def check(line,expected):
        result=say(line)
        assert expected in result,(line,expected,result)
        return result

    say("/reset")
    q=check("У меня сломался велосипед, что делать?","Хотите починить велосипед?")
    assert say("")==say("  ")==q
    check("/why","велосипед")
    check("да","Не знаю")
    check("Нужно починить велосипед. Ехать на велосипеде или идти пешком?","На ходу")
    choices="вести рядом, нести или вызвать мастера"
    check("нет",choices)
    check("/why",choices)
    out=check("вести рядом","Предположение — вести рядом")
    assert "поездк" not in out,out
    for text,patient in [
            ("У меня сломалась стиральная машина","стиральную машину"),
            ("Газовая плита перестала работать","газовую плиту"),
            ("Не работает новая электрическая плита","новую электрическую плиту"),
            ("У меня разбилось большое зеркало","большое зеркало"),
            ("Сломался электрический чайник","электрический чайник"),
            ("У меня сломались наручные часы","наручные часы"),
            ("Сломалась машинка для стрижки","машинку для стрижки")]:
        say("/reset")
        prompt=check(text+", куда идти?",f"Хотите починить {patient}?")
        assert say("")==prompt
        check("/why",text)
        check("да","Не знаю, где можно починить "+patient)
    say("/reset")
    check("У меня сломалась стиральная машина.","Запомнил")
    check("Стиральная машина сломалась?","да\n")
    check("Стиральная машина сломана?","да\n")
    check("У меня есть стиральная машина?","да\n")
    check("Что сломалось?","стиральная машина")
    check("Машина сломана?","неизвестно")
    check("У меня есть машина?","неизвестно")
    check("Стиральная машина в ванной.","Запомнил")
    check("Где стиральная машина?","в ванной")
    check("Машина в ванной?","неизвестно")
    check("На столе лежит маленькое зеркало.","Запомнил")
    check("Где лежит маленькое зеркало?","на столе")
    check("Я починил стиральную машину.","Запомнил")
    check("Что я починил?","стиральную машину")
    assert "Хотите починить" not in say("Что делать?")
    say("/reset")
    check("Газовая плита перестала работать.","Запомнил")
    check("Газовая плита работает?","нет\n")
    check("Электрическая плита работает?","неизвестно")
    check("В сервисе чинят плиты.","Запомнил")
    check("Где починить газовую плиту?","Не знаю")
    check("В мастерской чинят газовые плиты.","Запомнил")
    check("Где починить газовую плиту?","Предположение — в мастерской")
    check("Где починить плиту?","Предположение — в сервисе")
    check("Электрическая плита сломалась.","Запомнил")
    q=check("Что делать?","газовая плита или электрическая плита")
    assert say("")==q
    check("газовую плиту","Хотите починить газовую плиту?")
    check("нет","Уточните")
    say("/reset")
    path=folder/"appliances.txt"
    path.write_text("В мастерской чинят стиральные машины.")
    check("/learn "+str(path),"предложение №1")
    check("да","сохранены")
    out=check("Где починить стиральную машину?","Предположение — в мастерской")
    assert "предложение №1" in out,out
    check("Где починить машину?","Не знаю")
    print("OK — Enter, составные названия, разные предметы, согласование, места ремонта и варианты действий.")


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
    assert "Не могу предложить ехать" in out and "\nнет\n" in out,out
    assert "Предположение — велосипед" not in out and "предложение №1" in out,out
    assert "На ходу ли велосипед? да/нет\nНе могу предложить ехать" in out,out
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
