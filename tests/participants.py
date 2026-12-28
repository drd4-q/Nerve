"""Event participants, place, evidence, and answers in the requested case."""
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
        unknown = "неизвестно"
        ask("На что?",unknown)
        fact("на кухне я пролил на ноутбук воду")
        card = session.last.applied[0][1]
        assert card["place"]==dict(relation="на",object="кухня")
        assert card["participant"]==dict(role="на/acc",object="ноутбук")
        assert card["claim"]["value"]=="вода"
        ask("На что я пролил воду?","на ноутбук")
        ask("На что?","на ноутбук")
        ask("Где я пролил воду?","на кухне")
        ask("Где я пролил воду на ноутбук?","на кухне")
        ask("Что я пролил на ноутбук на кухне?","воду")
        ask("На что я пролил воду на кухне?","на ноутбук")
        ask("На что я пролил чай?",unknown)
        ask("Кому я пролил воду?",unknown)
        ask("Кто пролил воду на ноутбук?","ты")
        ask("Я пролил воду на ноутбук на кухне?","да")
        ask("Я пролил воду на стол на кухне?",unknown)
        ask("Я пролил воду на ноутбук на кухне?","да")
        fact("Я пролил воду на стол в саду.")
        ask("На что я пролил воду в саду?","на стол")
        ask("На что я пролил воду на кухне?","на ноутбук")
        ask("Где я пролил воду на стол?","в саду")
        ask("Я пролил воду на ноутбук в саду?",unknown)
        ask("На что я пролил воду?","на ноутбук, на стол")
        ask("На что?","на стол")
        say("/reset")
        fact("Я пролил воду на пол.")
        ask("На что я пролил воду?","на пол")
        ask("Где я пролил воду?",unknown)
        ask("Я пролил воду на полу?",unknown)
        say("/reset")
        fact("Я пролил воду на кухне.")
        ask("На что я пролил воду?",unknown)
        say("/reset")
        fact("Я купил ноутбук.")
        fact("Я пролил на него воду.")
        ask("На что я пролил воду?","на ноутбук")
        ask("Где я пролил воду?",unknown)

        say("/reset")
        fact("Дима пришёл.")
        fact("Вчера в школе я передал ему ключ.")
        ask("Кому я передал ключ?","Диме")
        ask("Кому?","Диме")
        ask("Кому я передал ключ вчера в школе?","Диме")
        ask("Кому я передал ключ сегодня?",unknown)
        ask("Кому я передал ключ в парке?",unknown)
        ask("Кому я передал письмо?",unknown)
        ask("Когда я передал Диме ключ?","вчера")
        ask("Где я передал Диме ключ?","в школе")
        ask("Что я передал Диме в школе?","ключ")
        ask("Что я передал Ире в школе?",unknown)
        fact("Сегодня в парке я передал Ире ключ.")
        ask("Кому я передал ключ сегодня в школе?",unknown)
        ask("Кому я передал ключ вчера в парке?",unknown)
        ask("Кому я передал ключ в парке?","Ире")
        ask("Где я передал Диме ключ сегодня?",unknown)
        say("/reset")
        fact("Оля дала мне книгу.")
        ask("Кому Оля дала книгу?","тебе")
        fact("Оля пришла.")
        ask("Кому?",unknown)

        say("/reset")
        fact("Вера пришла.")
        fact("Я говорил с ней в парке.")
        ask("С кем я говорил?","с Верой")
        ask("С кем?","с Верой")
        ask("С кем я говорил в парке?","с Верой")
        ask("Чем я говорил?",unknown)
        ask("Где я говорил с Верой?","в парке")
        ask("С кем я говорил в саду?",unknown)
        say("/reset")
        fact("Я пришёл с зонтом.")
        ask("С кем я пришёл?",unknown)
        say("/reset")
        fact("Я разрезал хлеб ножом на кухне.")
        ask("Чем я разрезал хлеб?","ножом")
        ask("Чем?","ножом")
        ask("Чем я разрезал хлеб на кухне?","ножом")
        ask("Чем я разрезал хлеб в саду?",unknown)
        ask("Чем я разрезал сыр?",unknown)
        ask("С кем я разрезал хлеб?",unknown)
        ask("Где я разрезал хлеб ножом?","на кухне")
        ask("Что я разрезал ножом?","хлеб")
        ask("Я разрезал хлеб вилкой на кухне?",unknown)
        say("/reset")
        fact("Я не передал Ире ключ.")
        ask("Кому я передал ключ?",unknown)
        ask("Я передал ключ?",unknown)
        fact("Я передал Ире ключ.")
        ask("Кому я передал ключ?",unknown)
        say("/reset")
        fact("Я дал Ире ключ.")
        fact("Я не дал ключ.")
        ask("Кому я дал ключ?",unknown)
        say("/reset")
        for src in ("U","R:Олег"):
            assert b.send(f"+ ^datv:Ира:ж {src} r я дал ключ:м")[1]
            ask("Кому я дал ключ?",unknown)
        for cmd in ("+ ^datv:кому r я дал ключ", "? ^с:чем p я гулял",
                    "? ^datv:кому ^с:кем r я дал ключ", "? где ^datv:кому r я дал ключ",
                    "+ ^ablt:_ p я писал", "+ %на:кухня %в:парк p я гулял",
                    "+ if ^datv:Ира r я дал ключ > p дверь открыта"):
            assert b.send("/check "+cmd)[0].strip()=="INVALID",cmd
        say("/reset")
        _,records = b.send("+ %на/acc:стол:м r я пролил вода:ж")
        assert "place" not in records[0][1] and records[0][1]["participant"]["object"]=="стол"
        ask("На что я пролил воду?","на стол")
        assert b.send("! #1 стол пол")[1]
        ask("На что я пролил воду?","на пол")
        ask("Где я пролил воду?",unknown)
        say("/reset")
        ask("Чем?",unknown)
        for text,line in (
            ("Я пролил воду на стол.", "+ %на:стол r я пролил вода"),
            ("Я пролил воду на столе.", "+ ^на/acc:стол r я пролил вода"),
            ("Я гулял с Ритой.", "+ ^ablt:Рита p я гулял"),
            ("Я дал Ире ключ.", "+ ^datv:Оля r я дал ключ")):
            try:
                session.guard.check(text,[line])
            except ui.IncompleteCard:
                continue
            raise AssertionError((text,line))
        assert not list(Path(tmp).iterdir())
    finally:
        b.close()
print("Участники, место и проверка доказательств —",count)
