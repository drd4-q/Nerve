"""Place, retained descriptions, direct object case and human reference."""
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
        for statement,question,answer,rest in (
            ("В доме живёт кошка.","Где живёт кошка?","в доме",[]),
            ("На столе лежит красная папка.","Где лежит папка?","на столе",["красная"]),
            ("У окна стоит лампа.","Где стоит лампа?","у окна",[]),
            ("Под мостом зашуршало.","Где зашуршало?","под мостом",[]),
            ("За рекой паслись белые лошади.","Где паслись лошади?","за рекой",["белые"]),
            ("Миша немного гулял.","Миша гулял?","да",["немного"]),
            ("Роман спал ещё долго.","Роман спал?","да",["ещё","долго"]),
            ("Нина ещё долго смотрела на берег.","Нина смотрела на берег?","да",["ещё","долго"]),
            ("Марина купила отвёртку.","Что купила Марина?","отвёртку",[]),
            ("Лена купила лампы.","Что Лена купила?","лампы",[]),
            ("У Марины есть отвёртка.","Что у Марины есть?","отвёртка",[]),
        ):
            say("/reset")
            fact(statement)
            assert b.records[1].get("residual",[])==rest,b.records
            ask(question,answer)
        say("/reset")
        fact("На столе лежит красная папка.")
        ask("На столе лежит папка?","да")
        ask("На столе лежит красная папка?","да")
        ask("На столе лежит синяя папка?","неизвестно")
        ask("Где лежит синяя папка?","неизвестно")
        ask("Под столом лежит папка?","неизвестно")
        for text in ("Миша почти купил дом.","Миша чуть не купил дом.",
                     "Миша хотел купить дом.","Миша пообещал купить дом."):
            say("/reset")
            reply = say(text)
            if "Подтвердить?" in reply:
                say("да")
            assert not any(c.get("residual") for c in b.records.values())
            ask("Миша купил дом?","неизвестно")
        say("/reset")
        fact("Миша не купил дом.")
        ask("Миша купил дом?","нет")
        say("/reset")
        fact("Павел пришёл.")
        fact("На столе лежит нож.")
        fact("Он забыл бинты.")
        ask("Павел забыл бинты?","да")
        for names in ([],["Игорь","Степан"]):
            say("/reset")
            fact("На столе лежит нож.")
            for name in names:
                fact(name+" пришёл.")
            before = b.records.copy()
            assert "Подтвердить?" in say("Он забыл бинты.")
            reply = say("да")
            assert reply.startswith("Кто:") and "нож" not in reply and all(n in reply for n in names),reply
            assert before==b.records
            assert say("Игорь")=="Запомнил."
            ask("Игорь забыл бинты?","да")
        assert not ui.FEEDBACK.exists()
    finally:
        b.close()
print("Место, описание, падеж объекта и выбор человека проверены.")
