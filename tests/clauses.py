"""Check whole turns, scope and reference with the actual wire protocol."""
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
        for text,q1,q2,second in (
            ("Денис, который купил билет, уехал.","Денис уехал?","Что купил Денис?","билет"),
            ("Оля прочитала книгу, которую купила Нина.","Оля прочитала книгу?","Нина купила книгу?","да"),
            ("Аня принесла мяч, а Юля взяла сумку.","Юля взяла сумку?","Аня принесла мяч?","да"),
            ("Олег открыл дверь, но не вошёл.","Олег открыл дверь?","Олег вошёл?","нет"),
            ("Когда вышло солнце, дети проснулись.","Дети проснулись?","Солнце вышло?","да"),
            ("Лена взяла зонт, когда пошёл дождь.","Лена взяла зонт?","Дождь пошёл?","да"),
            ("Илья пришёл, потому что брат позвонил.","Илья пришёл?","Брат позвонил?","да"),
            ("Петя купил лампу, потому что старая лампа сломалась.",
             "Лампа сломалась?","Петя купил лампу?","да"),
        ):
            say("/reset")
            fact(text)
            assert len(b.records)==2,(text,b.records)
            ask(q1,"да")
            ask(q2,second)
        assert b.records[2]["residual"]==["старая"] and "residual" not in b.records[1]
        for text,question in (
            ("Олег хотел, чтобы Юля приехала.","Юля приехала?"),
            ("Игорь сказал, что Марк спит.","Марк спит?"),
            ("Саша сказал, что Аня прочитала книгу, а Ваня написал письмо.","Ваня написал письмо?"),
            ("Если Игорь поедет в Казань, он купит билет.","Игорь купит билет?"),
            ("Когда Оля придёт, Миша купит молоко.","Миша купит молоко?"),
            ("Костя уснул, потому что фывафыва.","Костя уснул?"),
        ):
            say("/reset")
            if "Подтвердить?" in say(text):
                say("да")
            ask(question,"неизвестно")
        for text,question in (
            ("Даша хотела починить лампу.","Даша починила лампу?"),
            ("Лев пообещал принести молоко.","Лев принёс молоко?"),
        ):
            say("/reset")
            fact(text)
            ask(text[:-1]+"?","да")
            ask(question,"неизвестно")
        say("/reset")
        fact("Кот спал.")
        fact("Он поймал мышь.")
        ask("Кот поймал мышь?","да")
        fact("Сергей пришёл.")
        assert "Подтвердить?" in say("Он взял мяч.")
        result = say("да")
        assert "кот" in result and "Сергей" in result and len(b.records)==3,result
        assert say("Сергей")=="Запомнил."
        ask("Сергей взял мяч?","да")
        ask("Кот взял мяч?","неизвестно")
        say("/reset")
        fact("Из леса пришёл охотник Егор.")
        ask("Егор пришёл из леса?","да")
        ask("Егор пришёл из города?","неизвестно")
        fact("Катя показала медаль врачу.")
        ask("Кому Катя показала медаль?","врачу")
        fact("Вчера Катя приехала на выставку.")
        ask("Когда Катя приехала на выставку?","вчера")
        ask("Катя приехала на станцию?","неизвестно")
        assert not ui.FEEDBACK.exists()
    finally:
        b.close()
print("Деятели, придаточные предложения и границы утверждений проверены.")
