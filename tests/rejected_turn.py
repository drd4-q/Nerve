"""An explicit reply is required even with a single known participant."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys,io,contextlib

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as ui

def say(line):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        session.handle(line)
    return out.getvalue().strip()

def confirm(line):
    draft = say(line)
    assert "Подтвердить?" in draft,(line,draft)
    return say("да")

with TemporaryDirectory() as tmp:
    ui.FEEDBACK=Path(tmp)/"journal.jsonl"
    b=ui.Backend(root/"nerve",True)
    session=ui.Session(b)
    try:
        for person,pronoun,verb in [("Глеб","Он","ушёл"),("Вера","Она","ушла"),
                                    ("Туристы","Они","ушли")]:
            say("/reset")
            assert confirm(f"{person} {verb}.")=="#1"
            assert "Подтвердить?" in say("Игорь спит.")
            say("нет")
            question=f"{pronoun} {verb}?"
            assert confirm(question).startswith("Кто:")
            assert say("да").startswith("Кто:")
            reply=say(person)
            assert reply=="да",(person,reply,b.claims)
            assert confirm(question).splitlines()[-1]=="да"
        say("/reset")
        say("Нина пришла.")
        say("/cancel")
        assert confirm("Она пришла?").startswith("Кто:")
        assert say("Нина")=="неизвестно"
        assert not b.claims
        assert confirm("У Бориса есть билет.")=="#1"
        assert "Подтвердить?" in say("В восемь Родион пришёл.")
        say("/cancel")
        assert confirm("У него есть билет?").startswith("Кто:")
        assert say("Родион")=="неизвестно"
        assert len(b.claims)==1
        say("Кот спит.")
        say("нет")
        assert say("? h него билет").startswith("Кто:")
        assert say("Борис")=="да"
        say("/reset")
        say("Даша ушла.")
        say("нет")
        assert confirm("Она взяла соль и муку.").startswith("Кто:")
        assert not b.claims
        assert say("Даша").split()==["#1","#2"]
        assert confirm("Даша взяла муку?")=="да"
        say("Олег ушёл.")
        say("нет")
        assert confirm("Он пришёл?").startswith("Кто:")
        say("/reset")
        assert confirm("Он пришёл?")=="неизвестно"
        say("/reset")
        assert confirm("Рита пришла.")=="#1"
        assert "Подтвердить?" in say("В восемь Алла ушла.")
        say("нет")
        assert confirm("Она пришла?").startswith("Кто:")
        assert say("Она").startswith("Кто:")
        assert say("Рита")=="да"
        say("/reset")
        assert not list(Path(tmp).iterdir())
    finally:
        b.close()
print("Переспрос после отказа, отмены и потери реплики — OK")
