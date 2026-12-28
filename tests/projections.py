"""Typed projections from proven occurrences, independent of word order."""
import contextlib
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as ui


def say(text):
    with contextlib.redirect_stdout(io.StringIO()) as output:
        session.handle(text)
    return output.getvalue().strip()


def fact(text):
    result = say(text)
    assert "Подтвердить?" in result and "Выберите" not in result,(text,result)
    assert say("да")=="Запомнил."


def ask(text,expected):
    result = say(text)
    assert result.splitlines()[0]==expected,(text,result,expected)


with TemporaryDirectory() as tmp:
    ui.FEEDBACK = Path(tmp)/"journal.jsonl"
    b = ui.Backend(root/"nerve",False)
    b.full = True
    session = ui.Session(b,auto=True)
    try:
        unknown = "неизвестно"
        for text,questions in (
            ("Катя вернулась из школы в общежитие.",[
                ("Куда вернулась Катя?","в общежитие"),("Откуда Катя вернулась?","из школы"),
                ("Где Катя вернулась?",unknown)]),
            ("Вчера Софья переехала в квартиру.",[
                ("Куда вчера переехала Софья?","в квартиру"),
                ("Куда Софья переехала сегодня?",unknown),("Откуда Софья переехала?",unknown)]),
            ("Сергей вышел из зала.",[("Откуда вышел Сергей?","из зала"),
                                         ("Куда вышел Сергей?",unknown)]),
            ("Виктор приехал с вокзала.",[("Откуда приехал Виктор?","с вокзала")]),
            ("Дина принесла книгу из библиотеки.",[
                ("Откуда Дина принесла книгу?","из библиотеки"),("Куда Дина принесла книгу?",unknown)]),
            ("Петя подошёл к фонтану.",[("Куда подошёл Петя?","к фонтану")]),
            ("Оксана отвезла сына к врачу.",[("Куда Оксана отвезла сына?","к врачу")]),
            ("Аня позвала Вику.",[("Кого позвала Аня?","Вику"),("Кто позвал Вику?","Аня"),
                                  ("Кого позвала Вика?",unknown)]),
            ("Николай написал письмо брату.",[("Кому написал письмо Николай?","брату"),
                                            ("Кому Николай написал письмо?","брату")]),
            ("Вадим закрыл ящик ключом.",[("Чем закрыл ящик Вадим?","ключом"),
                                        ("Чем Вадим закрыл ящик?","ключом"),("Кого закрыл Вадим?",unknown)]),
            ("На крыше лежит снег.",[("Что лежит на крыше?","снег"),
                                    ("На чём лежит снег?","на крыше"),("На ком лежит снег?",unknown)]),
            ("Егор сидел на коне.",[("На ком сидел Егор?","на коне"),("На чём сидел Егор?",unknown)]),
            ("В саду цветут розы.",[("Что цветёт в саду?","розы")]),
            ("Ира смотрела на Олега.",[("На кого смотрела Ира?","на Олега")]),
            ("Оля приехала на автобусе.",[("На чем приехала Оля?","на автобусе"),
                                          ("Куда приехала Оля?",unknown)]),
            ("Вера не поехала в клуб.",[("Куда поехала Вера?",unknown)]),
        ):
            say("/reset")
            fact(text)
            for question,expected in questions:
                ask(question,expected)
            assert len(b.records)==1
        assert not ui.FEEDBACK.exists()
    finally:
        b.close()
print("Открытые вопросы, падежи, направление и границы доказательства проверены.")
