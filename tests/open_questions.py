"""No external corpus. Exercise both natural turns and the private wire."""
import contextlib
import io
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
os.environ["NERVE_DATE"] = "2027-04-08"
import dialog_encoder as ui

count = 0
def say(text):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        session.handle(text)
    return out.getvalue().strip()

def turn(phrase,expected):
    global count
    draft = say(phrase)
    assert "Подтвердить?" in draft,(phrase,draft)
    if expected.startswith("#"):
        assert "Карточка" in say("/edit")
    reply = say("да")
    assert reply==expected,(phrase,draft,reply,expected)
    count += 1

def wire(command,expected):
    global count
    out,_ = b.send(command)
    assert out.strip()==expected,(command,out,expected)
    count += 1

with TemporaryDirectory() as tmp:
    ui.FEEDBACK = Path(tmp)/"feedback.jsonl"
    b = ui.Backend(root/"nerve",False)
    session = ui.Session(b)
    try:
        turn("Вчера в 12:40 Тамара читала газету в парке.","#1")
        turn("Кто читал газету?","Тамара")
        turn("Где Тамара читала газету?","в парке")
        turn("Когда Тамара читала газету?","вчера в 12:40")
        turn("Когда Тамара читала газету в парке?","вчера в 12:40")
        turn("Кто вчера читал газету в парке?","Тамара")
        turn("Где сегодня Тамара читала газету?","неизвестно")
        turn("Когда Тамара читала газету на площади?","неизвестно")
        turn("Кто читал журнал?","неизвестно")
        turn("Сегодня утром Тамара читала газету на площади.","#2")
        turn("Где вчера Тамара читала газету?","в парке")
        turn("Когда Тамара читала газету на площади?","сегодня утром")
        turn("Кто читал газету?","Тамара")
        turn("Где Тамара читала газету?","в парке, на площади")
        turn("Где она читала газету?","в парке, на площади")
        turn("Вика пришла.","#3")
        turn("Где она читала газету?","Кто: Тамара или Вика?")
        assert say("Тамара")=="в парке, на площади"
        say("/reset")
        turn("В коробке компас.","#1")
        turn("Где компас?","в коробке")
        turn("В лесу спит лиса.","#2")
        turn("Где спит лиса?","в лесу")
        turn("Кто спит в лесу?","лиса")
        turn("Когда спит лиса?","неизвестно")
        say("/reset")
        turn("В среду прилетает дирижабль.","#1")
        turn("Когда прилетает дирижабль?","в среду")
        turn("Кто прилетает 14 апреля 2027 года?","дирижабль")
        say("/reset")
        turn("Мирон не пришёл.","#1")
        turn("Кто пришёл?","неизвестно")
        turn("Кто не пришёл?","Мирон")
        turn("Где Мирон не пришёл?","неизвестно")
        say("/reset")
        wire("+ %под:мост U p Глеб плыл","#1")
        wire("+ @500 R:Кира p Глеб плыл","#2")
        for q in ("? когда p Глеб плыл","? где p Глеб плыл","? p кто плыл"):
            wire(q,"неизвестно")
        wire("+ @0 %под:мост p Глеб плыл","#3")
        wire("? где p Глеб плыл","под мостом")
        wire("? когда p Глеб плыл","в 00:00")
        wire("? @0 %под:мост p кто плыл","Глеб")
        wire("? @0 p Глеб плыл","неизвестно")
        wire("+ @0 %под:мост !p Глеб плыл","#4")
        wire("? p кто плыл","неизвестно")
        wire("? где p Глеб плыл","неизвестно")
        wire("? когда p Глеб плыл","неизвестно")
        wire("/reset","")
        wire("+ if p зал открыт > p Вера поёт","#1")
        wire("? p кто поёт","неизвестно")
        wire("+ p зал открыт","#2")
        wire("? p кто поёт","Вера")
        wire("+ p Алла поёт","#3")
        wire("? p кто поёт","Вера, Алла")
        wire("! #3 Алла Лида","#3")
        wire("? p кто поёт","Вера, Лида")
        wire("/reset","")
        wire("? p кто поёт","неизвестно")
        for cmd in ("+ где p Тая живёт","? где %в:лес p Тая живёт",
                    "? когда p кто пришёл","? где","? когда"):
            wire("/check "+cmd,"INVALID")
        assert not list(Path(tmp).iterdir())
    finally:
        b.close()
print("Открытые вопросы и контрольные реплики —",count)
