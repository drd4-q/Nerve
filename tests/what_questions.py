"""Object questions, speaker pronouns and unconfirmed questions."""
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
        fact("Вчера я сломал ноутбук.")
        ask("Что я сломал?","ноутбук")
        ask("Что я сломал вчера?","ноутбук")
        ask("А что я сломал?","ноутбук")
        ask("что я вчера сломал ,","ноутбук")
        ask("что я вчера сломал","ноутбук")
        ask("Что я сломал сегодня?","неизвестно")
        ask("Что я купил?","неизвестно")
        ask("Кто сломал ноутбук?","ты")
        ask("Когда я сломал ноутбук?","вчера")
        ask("Я сломал ноутбук вчера?","да")
        fact("У меня есть телефон.")
        ask("Что у меня есть?","телефон")
        ask("Что мне делать?",ui.UNSUPPORTED)
        ask("Что случилось?",ui.UNSUPPORTED)
        assert not list(Path(tmp).iterdir())
    finally:
        b.close()
print("Вопросы «что», ответы собеседнику и вопросы без подтверждения —",count)
