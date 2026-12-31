"""Fixed-date dialog checks, no learning and no live corrections."""
import io
import os
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from datetime import date

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
os.environ["NERVE_DATE"]="2024-03-01"
import dialog_encoder as d
import dialog_time as dt

b = d.Backend(root/"nerve",True)
s = d.Session(b)
answers = refusals = 0

def say(text):
    stream = io.StringIO()
    with redirect_stdout(stream):
        s.handle(text)
    return stream.getvalue()

def turn(text,expected,hint=""):
    global answers
    draft=say(text)
    assert "Подтвердить?" in draft and "@" not in draft,(text,draft)
    if hint:
        assert hint in say("/edit"),(text,hint)
    output=say("да")
    assert output.splitlines()[0]==expected,(text,draft,output,expected)
    answers += not expected.startswith("#")
    return output

def refuse(text):
    global refusals
    result=say(text)
    if result.strip()==d.UNSUPPORTED:
        result=say("/edit")
    assert "Уточните" in result and "Подтвердить?" not in result,(text,result)
    assert "Уточните" in say("да")
    say("нет")
    refusals+=1

try:
    with tempfile.TemporaryDirectory() as tmp:
        d.FEEDBACK=Path(tmp)/"feedback.jsonl"
        turn("Вчера лампа горела.", "#1","@2024-02-29/-/-")
        turn("29 февраля 2024 года лампа горела?", "да")
        turn("Лампа горела 29.02.2024?", "да")
        turn("Лампа горела сегодня?", "неизвестно")
        turn("Завтра лампа горела?", "неизвестно")
        turn("Лампа горела вчера утром?", "неизвестно")
        turn("Лампа горела вчера?", "да")
        turn("Лампа не горела сегодня.", "#2")
        turn("Лампа горела сегодня?", "нет")
        turn("Лампа горела вчера?", "да")
        turn("Лампа горела в четверг?", "да")
        turn("Лампа горела в прошлую пятницу?", "неизвестно")
        refuse("31 февраля 2024 года лампа горела.")
        refuse("Вчера сегодня лампа горела.")
        refuse("В 25:10 лампа горела.")
        turn("Лампа горела в восемь.", "#3", "@-/-/~08")
        turn("Лампа горела в восемь?", "да")
        turn("Лампа горела в восемь утра?", "неизвестно")
        say("/reset")
        turn("В 12 часов ночи сторож спит.", "#1","@-/ночь/00:00")
        turn("Сторож спит в 00:00?", "да")
        turn("Сторож спит в 12:00?", "неизвестно")
        say("/reset")
        turn("Врач работает.", "#1")
        turn("Сегодня врач работает?", "неизвестно")
        turn("Врач работает в 08:00?", "неизвестно")
        turn("Врач работает вечером?", "неизвестно")
        turn("Врач работает?", "да")
        assert "Подтвердить?" in say("Сегодня врач работает в восемь вечера.")
        assert "@2024-03-01/вечер/20:00" in say("/edit")
        assert say("да").strip()=="#2"
        card=s.history[2].applied[0][1]
        assert card["when"]==dict(date="2024-03-01",part="вечер",clock="20:00")
        turn("Врач работает сегодня в 8 утра?", "неизвестно")
        turn("Врач работает сегодня в восемь вечера?", "да")
        turn("Врач работает сегодня вечером?", "да")
        turn("Врач работает завтра вечером?", "неизвестно")
        turn("Врач работает сегодня в 20:01?", "неизвестно")
        turn("Врач работает 2024-03-01 в 20:00?", "да")
        say("/reset")
        turn("Утром Лена читает в саду.", "#1")
        turn("Лена читает утром в доме?", "неизвестно")
        turn("Лена читает вечером в саду?", "неизвестно")
        turn("Лена читает в саду утром?", "да")
        say("/reset")
        turn("В понедельник Ирина уедет.", "#1","2024-03-04")
        turn("Ирина уедет 4 марта?", "да")
        turn("Ирина уедет в субботу?", "неизвестно")
        say("/reset")
        turn("Если вчера Миша пришёл и сегодня Вера пришла, то завтра Олег уедет.","#2")
        turn("Завтра Олег уедет, если сегодня Вера пришла и вчера Миша пришёл?", "да")
        turn("Если вчера Миша пришёл и сегодня Вера пришла, то сегодня Олег уедет?", "неизвестно")
        turn("Миша пришёл сегодня.", "#3")
        turn("Вера пришла сегодня.", "#4")
        turn("Завтра Олег уедет?", "неизвестно")
        turn("Вчера Миша пришёл.", "#5")
        turn("Завтра Олег уедет?", "да")
        turn("Сегодня Олег уедет?", "неизвестно")
        say("/reset")
        turn("Если вчера дождь шёл и мост закрыт, то сегодня рейс отменён.", "#2")
        turn("Дождь шёл вчера.", "#3")
        turn("Мост закрыт.", "#4")
        turn("Сегодня рейс отменён?", "да")
        turn("Вчера рейс отменён?", "неизвестно")
        say("/reset")
        turn("Если утром Дима купит книгу, то вечером он уедет.", "#1","он → Дима")
        turn("Дима купил книгу вечером.", "#2")
        turn("Вечером Дима уедет?", "неизвестно")
        turn("Дима купил книгу в 08:00.", "#3")
        turn("Дима уедет вечером?", "да")
        turn("Дима уехал вечером?", "неизвестно")
        say("/reset")
        prompt=say("Если в восемь маяк горит, то ночью порт открыт.")
        assert "08:00" in prompt and "20:00" in prompt
        assert "Подтвердить?" in say("08:00")
        assert "@-/утро/08:00" in say("/edit")
        assert say("да").strip()=="#1"
        turn("В 20:00 маяк горит.", "#2")
        turn("Порт открыт ночью?", "неизвестно")
        turn("В восемь утра маяк горит.", "#3")
        turn("Порт открыт ночью?", "да")
        turn("Порт открыт утром?", "неизвестно")
        say("/reset")
        turn("В 09:18 Ирина пришла.", "#1")
        turn("В 10:22 Катя пришла.", "#2")
        turn("Ирина пришла раньше Кати?", "да")
        turn("Катя пришла раньше Ирины?", "нет")
        turn("Катя пришла позже Ирины?", "да")
        turn("Ирина пришла в 11:55.", "#3")
        turn("Ирина пришла раньше Кати?", "неизвестно")
        say("/reset")
        for line,result in (
            ("+ if p лес тих > p тропа свободна","#1"),
            ("+ @-/утро/- p лес тих","#2"),
            ("? @-/вечер/- p тропа свободна","неизвестно"),
            ("? @-/утро/- p тропа свободна","да"),
            ("+ @480 r А выше Б","#3"),
            ("+ @1200 r Б выше В","#4"),
            ("? @480 r А выше В","неизвестно"),
            ("+ @480 r бак масса-кг 8","#5"),
            ("? @1200 r бак меньше-кг 10","неизвестно"),
            ("? @480 r бак меньше-кг 10","да"),
            ("+ @480 %в:цех p печь горит","#6"),
            ("? @-/утро/08:00 %в:цех p печь горит","да"),
        ):
            out=say(line)
            assert out.splitlines()[0]==result,(line,out)
            answers+=line.startswith("?")
        for key in ("2023-02-29/-/-","2024-04-31/-/-","-/вечер/08:00","-/ночь/24:00","-/-/-"):
            assert b.send("/check + @"+key+" p ток есть")[0].strip()=="INVALID"
        for source,line in (
            ("Сегодня поезд прибыл.","+ @2024-02-29/-/- p поезд прибыл"),
            ("В 08:00 поезд прибыл.","+ @-/вечер/20:00 p поезд прибыл"),
            ("Утром поезд прибыл.","+ p поезд прибыл"),
            ("Если днём поезд прибыл, то ночью зал открыт.",
             "+ if @-/ночь/- p поезд прибыл > @-/день/- p зал открыт"),
        ):
            try:
                s.guard.check(source,[line])
            except dt.IncompleteCard:
                refusals+=1
            else:
                raise AssertionError((source,line))
        # Sunday at a year boundary. Present timetable vs past journey.
        sunday = date(2026,12,27)
        for phrase,expected in (("Поезд идёт в пятницу.", "2027-01-01"),
                                ("Поезд шёл в пятницу.", "2026-12-25")):
            assert dt.extract(phrase,s.encoder.morph,sunday)[1].day==expected
        assert dt.extract("Завтра снег.",None,date(2026,12,31))[1].day=="2027-01-01"
        assert dt.extract("Вчера снег.",None,date(2025,1,1))[1].day=="2024-12-31"
        assert not list(Path(tmp).iterdir())
finally:
    b.close()
print(f"Время — ответов {answers}, отказов {refusals}, проверены календарь и уточнения.")
