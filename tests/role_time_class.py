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
        fact("У Ларисы есть гитара.")
        fact("Она её продала.")
        check("Лариса продала гитару?", "да")
        say("/reset")
        fact("У Ларисы есть гитара.")
        fact("У Ларисы есть скрипка.")
        assert "Подтвердить?" in say("Она её продала.")
        out = say("да")
        assert "гитара" in out and "скрипка" in out and "Лариса" not in out, out
        say("/cancel")
        check("Лариса продала скрипку?", "неизвестно")
        say("/reset")
        fact("Охранник пришёл.")
        fact("Борис пришёл.")
        fact("Он передал охраннику пакет.")
        check("Борис передал охраннику пакет?", "да")
        say("/reset")
        fact("Олег пришёл.")
        fact("Пётр пришёл.")
        assert "Подтвердить?" in say("Он купил арбуз.")
        out = say("да")
        assert "Пётр" in out and "Олег" in out, out
        say("/cancel")
        check("Олег купил арбуз?", "неизвестно")

        say("/reset")
        fact("Мария и Зина пели.")
        fact("Они не танцевали.")
        check("Они танцевали?", "нет")
        fact("Фёдор и Борис ушли.")
        out = say("Они танцевали?")
        assert "Мария" in out and "Борис" in out, out
        assert say("Зина и Мария").splitlines()[0]=="нет"
        say("/reset")
        fact("Ирина пришла.")
        fact("Лев пришёл.")
        check("Они пришли?", "неизвестно")
        say("/reset")
        fact("Галина ушла в девять.")
        check("Когда Галина ушла?", "в девять")
        check("Галина ушла в 9?", "да")
        check("Галина ушла в 09:00?", "неизвестно")
        check("Галина ушла в девять вечера?", "неизвестно")
        check("Галина ушла утром?", "неизвестно")
        check("Галина ушла в десять?", "неизвестно")
        fact("Антон ушёл в 11:00.")
        check("Галина ушла раньше Антона?", "неизвестно")
        check("Антон ушёл в одиннадцать?", "да")
        say("/reset")
        fact("Виктор позвонил в восемь вечера.")
        check("Виктор позвонил в 20:00?", "да")
        check("Виктор позвонил в 08:00?", "неизвестно")
        fact("Анна спала в 07:15.")
        check("Анна спала в семь?", "неизвестно")
        fact("Ира не пришла в семь утра.")
        check("Ира пришла в семь?", "неизвестно")
        fact("Алла уехала в двенадцать.")
        check("Алла уехала в 00:00?", "неизвестно")
        check("Алла уехала в 12:00?", "неизвестно")

        say("/reset")
        story = Path(tmp) / "names.txt"
        story.write_text("Журнал называется Радуга. Каждый журнал — издание.")
        say("/load "+str(story))
        out = check("Радуга издание?", "да")
        assert "№1 " in out and "№2 " in out, out
        check("Радуга газета?", "неизвестно")
        check("Звезда издание?", "неизвестно")
        say("/reset")
        fact("Каждая река — водоём.")
        check("Радуга водоём?", "неизвестно")
        for text in ("Журнал не называется Радуга.", "Журнал будет называться Радуга.",
                     "Журнал назывался Радуга.", "Журнал называется Радуга?"):
            out = say(text)
            if "Подтвердить?" in out:
                say("да")
            say("/cancel")
            check("Радуга журнал?", "неизвестно")

        say("/reset")
        fact("Диван дороже кресла.")
        check("Кресло дешевле дивана?", "да")
        check("Диван дешевле кресла?", "нет")
        check("Кресло дешевле шкафа?", "неизвестно")
        check("Кресло тяжелее дивана?", "неизвестно")
        fact("Пуфик дешевле кресла.")
        check("Диван дороже пуфика?", "да")
        say("/reset")
        fact("Билет не дешевле жетона.")
        check("Жетон дороже билета?", "нет")
        check("Билет дороже жетона?", "неизвестно")
finally:
    backend.close()
print("Ссылки, неопределённый час, названия и обратные сравнения — OK")
