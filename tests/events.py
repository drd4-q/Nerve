"""End-to-end event readings and negative controls with a temporary journal."""
import contextlib
import io
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as ui

def say(text):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        session.handle(text)
    return out.getvalue().strip()

def fact(text):
    draft = say(text)
    assert "Подтвердить?" in draft,(text,draft)
    reply = say("да")
    assert reply=="Запомнил.",(text,draft,reply)

def ask(text,expected):
    global count
    reply = say(text)
    assert reply==expected,(text,reply,expected)
    count += 1

count = 0
with TemporaryDirectory() as tmp:
    ui.FEEDBACK = Path(tmp)/"feedback.jsonl"
    b = ui.Backend(root/"nerve",False)
    session = ui.Session(b,auto=True)
    try:
        fact("Ноутбук был сломан вчера.")
        ask("Когда ноутбук был сломан?","вчера")
        ask("Ноутбук сломан вчера?","да")
        ask("Ноутбук сломан сегодня?","неизвестно")
        ask("Кто сломал ноутбук?","неизвестно")
        ask("Я сломал ноутбук вчера?","неизвестно")
        ask("Когда я это сделал?","неизвестно")

        say("/reset")
        fact("Я сломал ноутбук.")
        ask("Ноутбук сломан?","да")
        ask("Телефон сломан?","неизвестно")
        ask("Ноутбук сломан вчера?","неизвестно")
        fact("Я не сломал ноутбук.")
        ask("Ноутбук сломан?","неизвестно")
        for text in ("Я не сломал ноутбук.","Я сломаю ноутбук.","Ноутбук будет сломан."):
            say("/reset")
            fact(text)
            ask("Ноутбук сломан?","неизвестно")
        say("/reset")
        for src in ("U","R:Оля"):
            assert b.send(f"+ {src} r я сломал ноутбук:м")[1]
            ask("Ноутбук сломан?","неизвестно")

        say("/reset")
        fact("Вчера я купил ноутбук.")
        fact("Я пролил на него воду.")
        ask("Я пролил воду на ноутбук?","да")
        ask("Я пролил воду?","да")
        ask("Что я пролил на ноутбук?","вода")
        ask("Я пролил на стол воду?","неизвестно")
        ask("Я пролил воду на ноутбуке?","неизвестно")
        ask("Когда я это сделал?","неизвестно")
        say("/reset")
        fact("Я пролил воду на стол.")
        fact("Я пролил на него чай.")
        ask("Я пролил чай на стол?","да")
        say("/reset")
        fact("Я купил телефон.")
        fact("Я купил ноутбук.")
        assert "Подтвердить?" in say("Я пролил на него воду.")
        ask("да","Что: телефон или ноутбук?")
        ask("ноутбук","Запомнил.")
        ask("Я пролил на телефон воду?","неизвестно")
        ask("Я пролил на ноутбук воду?","да")

        say("/reset")
        fact("Я не пролил воду на стол.")
        ask("Я пролил на стол воду?","нет")
        ask("Я пролил воду?","неизвестно")
        fact("Я передал Ире ключ.")
        ask("Что я передал Ире?","ключ")
        ask("Что я передал Оле?","неизвестно")
        ask("Где я передал ключ?","неизвестно")
        ask("Я передал ключ?","да")

        say("/reset")
        fact("Вчера я сломал ноутбук, пролив на него воду.")
        ask("Когда я это сделал?","вчера")
        ask("Я пролил воду вчера?","да")
        ask("Я пролил воду сегодня?","неизвестно")
        ask("Когда ноутбук был сломан?","вчера")
        ask("Что я пролил на ноутбук?","вода")
        ask("Когда Оля это сделала?","неизвестно")
        say("/reset")
        fact("Вчера Оля закрыла калитку, повернув ключ.")
        ask("Калитка была закрыта вчера?","да")
        ask("Когда Оля это сделала?","вчера")
        ask("Оля повернула ключ вчера?","да")
        say("/reset")
        fact("Пролив воду, я сломал ноутбук.")
        ask("Я пролил воду?","да")
        ask("Ноутбук сломан?","да")
        say("/reset")
        fact("Я сломал ноутбук, не пролив воду.")
        ask("Я пролил воду?","нет")
        say("/reset")
        assert "Подтвердить?" in say("Сломал, пролив воду.")
        ask("да","Кто совершил оба действия?")
        ask("я","Запомнил.")
        ask("Я пролил воду?","да")
        say("/reset")
        fact("Вчера я закрыл окно.")
        fact("Сегодня я закрыл окно.")
        ask("Когда я закрыл окно?","вчера, сегодня")
        ask("Когда я это сделал?","сегодня")
        assert "Подтвердить?" in say("Я открыл дверь.")
        say("нет")
        ask("Когда я это сделал?","неизвестно")
        say("/reset")
        ask("Когда я это сделал?","неизвестно")
        assert not list(Path(tmp).iterdir())
    finally:
        b.close()
print("События, пассив, два дополнения и деепричастия —",count)
