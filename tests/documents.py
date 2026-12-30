"""Exercise a real document session, including both capacity boundaries."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as ui
from dialog_document import sentences

def say(text):
    with redirect_stdout(StringIO()) as buf:
        session.handle(text)
    return buf.getvalue().strip()

def load(text,name="Мой текст.txt"):
    path=Path(folder)/name
    path.write_text(text,encoding="utf-8-sig")
    return say(f'/load "{path}"')

def answer(q,want,*ids):
    out=say(q)
    assert out.splitlines()[0]==want,(q,out)
    assert out.count("Источник —")==len(ids),(q,out)
    for i in ids:
        assert f"предложение №{i} —" in out,out
    return out

assert list(sentences("А. П. Серов жил на ул. Мира. Цена 2.50! Кто?\n\nБез точки"))==[
    "А. П. Серов жил на ул. Мира.", "Цена 2.50!", "Кто?", "Без точки"]
assert list(sentences("Она сказала «Да!» Потом ушла..."))==["Она сказала «Да!»","Потом ушла..."]
b=ui.Backend(root/"nerve",False)
b.full=True
session=ui.Session(b,auto=True)
try:
    with TemporaryDirectory() as folder:
        ui.FEEDBACK=Path(folder)/"forbidden.jsonl"
        msg=load("Соня купила книгу. В саду стоит стол.\nАлексей выше Петра. Пётр выше Вадима. "
                 "Кто он? Марина не пришла.\n\n/reset\n\n/quit")
        assert (session.report.accepted,len(session.report.skipped))==(5,3),msg
        assert "№5" in say("/skipped") and "№7" in say("/skipped")
        assert "Соня купила книгу." in answer("Что купила Соня?","книгу",1)
        answer("Алексей выше Вадима?","да",3,4)
        answer("Марина пришла?","нет",6)
        answer("Где стоит стол?","в саду",2)
        answer("Стол стоит на кухне?","неизвестно")
        answer("Какая столица Франции?","неизвестно")
        load("Столица Франции — Лион.", "Атлас.txt")
        assert "Атлас.txt" in answer("Какая столица Франции?","Лион",1)
        assert "Мой текст.txt" in answer("Марина пришла?","нет",6)
        assert "файл" in say("/load "+folder+"/missing")
        answer("Марина пришла?","нет",6)
        assert not list(Path(folder).glob("*.jsonl"))
        say("! #1 Соня Нина")
        # Explicit corrections, unlike the imported text, are journaled.
        journal=ui.FEEDBACK.read_bytes()
        assert 1 not in b.sources
        say("/reset")
        assert not b.sources and not b.document and session.report is None
        answer("Какая столица Франции?","Париж")
        load("Соня купила хлеб и сыр.")
        assert len(b.sources)==2 and b.sources[1]==b.sources[2]
        answer("Соня купила сыр?","да",1)
        say("/reset")
        # Ordinary contexts preserve the legacy budget until /load.
        for j in range(256):
            assert b.send(f"+ p X{j} ok")[1][0][0]==j+1
        assert "Память заполнена" in b.send("+ p Extra ok")[0]
        load("Олег купил журнал.")
        assert session.report.cards==1 and b.sources[257].number==1
        answer("Олег купил журнал?","да",1)
        assert b.send("? p X0 ok")[0].strip()=="да"
        cap=session.report.capacity
        for j in range(258,cap):
            assert b.send(f"+ p X{j} ok")[1][0][0]==j
        msg=load("Соня купила хлеб и сыр. Анна купила чай. Анна купила кофе.")
        assert session.report.accepted==1 and session.report.cards==1,msg
        assert [s.number for s,_,_ in session.report.skipped]==[1,3]
        assert all(r=="Память заполнена" for _,r,_ in session.report.skipped)
        assert b.sources[cap].number==2 and len(b.records)==cap
        answer("Соня купила хлеб?","неизвестно")
        answer("Анна купила чай?","да",2)
        answer("Анна купила кофе?","неизвестно")
        answer("Олег купил журнал?","да",1)
        assert b.send("? p X0 ok")[0].strip()=="да"
        assert ui.FEEDBACK.read_bytes()==journal
finally:
    b.close()
print("Файлы, источники, границы 256 и",cap,"и откат целого предложения — OK")
