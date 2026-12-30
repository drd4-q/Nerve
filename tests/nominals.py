"""End-to-end positive and counterexamples on the ordinary dialog protocol."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as ui

def say(line):
    with redirect_stdout(StringIO()) as buf:
        session.handle(line)
    return buf.getvalue().strip()

def fact(text):
    out=say(text)
    assert "Подтвердить?" in out,(text,out,session.rejected)
    result=say("да")
    assert result=="Запомнил.",(text,result)

def check(q,expected):
    result=say(q)
    assert result and result.splitlines()[0]==expected,(q,result,expected)
    return result

def reject(text,line):
    try:
        session.guard.check(text,[line])
    except ui.IncompleteCard:
        return
    raise AssertionError((text,line))

b=ui.Backend(root/"nerve",False)
b.full=True
session=ui.Session(b,auto=True)
try:
    # Both the open projection and the polar matcher use case-folded
    # descriptions. Changing the adjective must still prevent a match.
    fact("Лёгкая сумка лежит на полу.")
    check("Где лежит лёгкая сумка?","на полу")
    check("На полу лежит лёгкая сумка?","да")
    check("Где лежит синяя сумка?","неизвестно")
    check("На полу лежит синяя сумка?","неизвестно")
    assert b.records[1]["residual"]==["Лёгкая"]
    assert b.send("? где p сумка лежать",["ЛЁГКАЯ"])[0].strip()=="на полу"
    assert b.send("? где p сумка лежать",["ЛЕГКАЯ"])[0].strip()=="неизвестно"

    say("/reset")
    fact("Вера — кассир.")
    fact("Игорь — не кассир.")
    fact("У Ларисы карта.")
    fact("У Полины нет карты.")
    check("Кто кассир?","Вера")
    check("Кто повар?","неизвестно")
    check("У кого карта?","у Ларисы")
    check("У кого фонарь?","неизвестно")
    check("У кого нет карты?","у Полины")

    say("/reset")
    fact("Каждый кассир — сотрудник.")
    fact("Каждый сотрудник — работник.")
    fact("Егор — это кассир.")
    fact("Николай — сотрудник.")
    check("Егор работник?","да")
    check("Николай кассир?","неизвестно")
    check("Вера сотрудник?","неизвестно")
    fact("Каждая сосна — дерево.")
    assert b.records[5]["claim"]["kind"]=="SUBSET"
    reject("Каждый токарь — мастер.", "+ m токарь мастер")
    reject("Не каждый токарь — мастер.", "+ b токарь мастер")

    say("/reset")
    fact("Карточка от склада у Бориса.")
    fact("Карточка от сейфа у Елены.")
    fact("У Ларисы нет карточки от склада.")
    check("У кого карточка от сейфа?","у Елены")
    check("У кого карточка от склада?","у Бориса")
    check("Что у Бориса есть?","карточка от склада")
    check("У Бориса есть карточка от сейфа?","неизвестно")
    check("У Ларисы есть карточка от склада?","нет")
    check("У Ларисы есть карточка от сейфа?","неизвестно")
    check("У кого карточка от гаража?","неизвестно")
    fact("У Ивана есть ключ.")
    check("У Ивана есть ключ от гаража?","неизвестно")
    reject("У Ивана ключ от гаража.", "+ h Иван ключ")
    fact("Ключ от подвала у Светы.")
    fact("Ключ от погреба у Ивана.")
    check("У кого ключ от погреба?","у Ивана")
    check("У кого ключ от подвала?","у Светы")
    check("У Светы есть ключ от погреба?","неизвестно")

    say("/reset")
    fact("Лиза не умеет плавать.")
    check("Лиза умеет плавать?","нет")
    check("Лиза не умеет плавать?","да")
    check("Лиза плавала?","неизвестно")
    check("Лиза умеет летать?","неизвестно")
    fact("Кирилл умеет читать книгу.")
    check("Кирилл умеет читать книгу?","да")
    check("Кирилл читал книгу?","неизвестно")
    fact("Аня не пела.")
    check("Аня умеет петь?","неизвестно")
    reject("Даша не умеет шить.", "+ !p Даша шить")
    reject("Даша не умеет шить.", "+ p Даша умеет/шить")

    say("/reset")
    with TemporaryDirectory() as tmp:
        p=Path(tmp)/"story.txt"
        p.write_text("Игорь — токарь. Каждый токарь — мастер. У Игоря нет пропуска от склада.")
        say("/load "+str(p))
        result=check("Игорь мастер?","да")
        assert "№1 " in result and "№2 " in result,result
        assert "№3 " in check("У Игоря есть пропуск от склада?","нет")
        check("У Игоря есть пропуск от гаража?","неизвестно")
finally:
    b.close()
print("Описания, роли, классы, уточнение предмета и умение — OK")
