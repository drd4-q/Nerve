"""Fresh dialogue examples and counterexamples, with ordinary validation enabled."""
import sys
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import dialog_encoder as d


def say(text):
    with redirect_stdout(StringIO()) as buf:
        session.handle(text)
    return buf.getvalue().strip()


def fact(text):
    reply = say(text)
    assert "Подтвердить?" in reply, (text, reply)
    out = say("да")
    assert out == "Запомнил.", (text, out)


def check(q, answer):
    out = say(q)
    assert out.splitlines()[0] == answer, (q, out, answer)
    return out


backend = d.Backend(root / "nerve", False)
backend.full = True
session = d.Session(backend, auto=True)
try:
    with TemporaryDirectory() as tmp:
        d.FEEDBACK = Path(tmp) / "edits.jsonl"
        fact("Михаил работает пекарем.")
        fact("Каждый пекарь — мастер.")
        check("Михаил работает пекарем?", "да")
        check("Михаил пекарь?", "да")
        check("Михаил мастер?", "да")
        check("Кто пекарь?", "Михаил")
        check("Михаил повар?", "неизвестно")
        for phrase in ("Лев работал пекарем.", "Лев не работает пекарем.",
                       "Лев работает с пекарем.", "Лев будет работать пекарем.",
                       "Лев хочет работать пекарем.", "Лев работает молотком."):
            if "Подтвердить?" in say(phrase):
                say("да")
            say("/cancel")
            check("Лев пекарь?", "неизвестно")
            check("Лев молоток?", "неизвестно")
        say("/reset")
        fact("Старший инженер завода — Никита.")
        check("Кто старший инженер завода?", "Никита")
        check("Кто старший инженер фабрики?", "неизвестно")
        check("Кто младший инженер завода?", "неизвестно")
        check("Кто главный инженер завода?", "неизвестно")
        say("/reset")
        fact("Шкаф тяжелее весов.")
        check("Шкаф тяжелее весов?", "да")
        check("Шкаф тяжелее веса?", "неизвестно")
        fact("Линейка дешевле ножниц.")
        check("Ножницы дороже линейки?", "да")
        say("/reset")
        fact("Утюг дороже весов.")
        check("Весы дешевле утюга?", "да")
        check("Вес дешевле утюга?", "неизвестно")
        fact("Ученик принёс три тетради.")
        check("Сколько тетрадей принёс ученик?", "три")
        check("Ученик принёс три тетради?", "да")
        check("Ученик принёс пять тетрадей?", "неизвестно")
        check("Что принёс ученик?", "три тетради")
        check("Сколько карандашей принёс ученик?", "неизвестно")
        check("Сколько тетрадей принесла Ира?", "неизвестно")
        fact("Лев купил 5 билетов.")
        check("Сколько билетов купил Лев?", "5")
        assert say("Сколько билетов купил Лев вчера сегодня?")==d.UNSUPPORTED
        say("/cancel")
        fact("Вчера Марк купил семь альбомов.")
        check("Сколько альбомов купил Марк вчера?", "семь")
        check("Сколько альбомов купил Марк сегодня?", "неизвестно")
        fact("Олег принёс тетради.")
        check("Сколько тетрадей принёс Олег?", "неизвестно")
        fact("Ученик принёс пять тетрадей.")
        check("Сколько тетрадей принёс ученик?", "неизвестно")
        say("/reset")
        fact("Спектакль начинается в семь.")
        check("Во сколько начинается спектакль?", "в семь")
        check("Спектакль начинается в 19:00?", "неизвестно")
        fact("Курьер пришёл вчера утром.")
        check("Во сколько пришёл курьер?", "неизвестно")
        fact("Автобус прибыл в 13:25.")
        check("Во сколько прибыл автобус?", "в 13:25")
        fact("Архив находится на втором этаже.")
        check("Где находится архив?", "на втором этаже")
        check("Архив находится на третьем этаже?", "неизвестно")
        say("/reset")
        fact("Лариса пришла.")
        fact("Елена пришла.")
        fact("У Ирины есть блокнот.")
        assert "Подтвердить?" in say("Она оставила его в школе.")
        out=say("да")
        assert all(n in out for n in ("Ирина","Лариса","Елена")),out
        say("/cancel")
        check("Ирина оставила блокнот в школе?", "неизвестно")
finally:
    backend.close()
print("Профессии, роли, количество, время, неоднозначность — OK")
