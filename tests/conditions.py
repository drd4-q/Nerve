"""Whole dialog protocol including approval, local bindings and rollback."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as dialog

b = dialog.Backend(root/"nerve",True)
s = dialog.Session(b)
answers = refusals = 0

def say(text):
    out = StringIO()
    with redirect_stdout(out):
        s.handle(text)
    return out.getvalue().strip()

def turn(text,expected,link=None):
    global answers
    draft = say(text)
    assert "Подтвердить?" in draft and (not link or link in say("/edit")),(text,draft)
    result = say("да")
    assert result.splitlines()[0]==expected, (text,draft,result,expected)
    answers += expected in ("да","нет","неизвестно")
    return result

def blocked(text,which):
    global refusals
    assert say(text)==dialog.UNSUPPORTED,text
    reply = say("/edit")
    assert which in reply and "Уточните" in reply and "Подтвердить?" not in reply,(text,reply)
    assert "Уточните" in say("да")
    say("нет")
    refusals += 1

try:
    with tempfile.TemporaryDirectory() as tmp:
        dialog.FEEDBACK = Path(tmp)/"journal.jsonl"
        turn("Если Денис подпишет договор, он уедет?", "неизвестно")
        turn("Денис уедет, если Денис подпишет договор.", "#1")
        turn("Если Денис подпишет договор, то он уедет?", "да","он → Денис")
        turn("Если Денис подпишет договор, он не уедет?", "нет")
        turn("Если Денис подпишет акт, он уедет?", "неизвестно")
        turn("Денис подписал договор?", "неизвестно")
        turn("Денис подпишет договор.", "#2")
        turn("Денис подписал договор?", "неизвестно")
        turn("Денис уедет?", "неизвестно")
        turn("Денис подписал договор.", "#3")
        proof=turn("Денис уедет?", "да")
        assert "#1 " in proof and "#3 " in proof and "#2 " not in proof
        turn("Денис уехал?", "неизвестно")
        turn("Денис не подписал договор.", "#4")
        turn("Денис уедет?", "неизвестно")
        say("/reset")
        turn("Лида спит.", "#1")
        turn("Если лампа погаснет, Марк её заменит.", "#2","её → лампа")
        turn("Марк заменит лампу, если лампа погаснет?", "да")
        turn("Лампа погасла.", "#3")
        turn("Марк заменит лампу?", "да")
        turn("Марк заменил лампу?", "неизвестно")
        say("/reset")
        turn("Если завтра приедет Антон, то он заберёт ключ.", "#1")
        turn("Антон приехал.", "#2")
        turn("Антон заберёт ключ?", "неизвестно")
        turn("Если Антон приедет, то он заберёт ключ?", "неизвестно")
        say("/reset")
        turn("Если Егор поедет в Казань, он купит билет.", "#1")
        turn("Егор не купит билет.", "#2")
        turn("Егор поехал в Казань?", "неизвестно")
        say("/reset")
        turn("Если Егор сдал зачёт, он поедет в Казань.", "#1")
        turn("Если Егор поедет в Казань, он купит билет.", "#2")
        turn("Егор сдал зачёт.", "#3")
        turn("Егор поедет в Казань?", "да")
        turn("Егор поехал в Казань?", "неизвестно")
        turn("Егор купит билет?", "неизвестно")
        say("/reset")
        turn("Если свет погас и зал пуст, то вход закрыт.", "#2")
        turn("Вход закрыт, если зал пуст и свет погас?", "да")
        turn("Если свет погас, то вход закрыт?", "неизвестно")
        turn("Вход закрыт?", "неизвестно")
        say("/reset")
        blocked("Если Игорь встретил Петра, то он улыбнулся.", "Следствие B")
        blocked("Если дверь открыта, он поедет домой.", "Следствие B")
        blocked("Если пропуск выдан, то", "Следствие B")
        blocked("Если , то вход открыт.", "Условие A")
        blocked("Если ???, то мотор заглох.", "Условие A")
        blocked("Если мотор заглох, то ???.", "Следствие B")
        blocked("Если кран закрыт, то вода течёт в подвале.", "Следствие B")
        blocked("Если Денис планирует подписать договор, он уедет.", "Условие A")
        turn("Мотор заглох?", "неизвестно")
        turn("Мотор работает.", "#1")
        assert not list(Path(tmp).iterdir())
finally:
    b.close()
print(f"Условия — ответов {answers}, отказов {refusals}.")
