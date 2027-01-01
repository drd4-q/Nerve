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


# Every open projection must keep the qualifier attached to its own role.
for target, role, plain, full in [
    ("на/acc", "participant", "на пол", "на мокрый пол"),
    ("на/anim", "participant", "на врача", "на нового врача"),
    ("с", "participant", "с другом", "с давним другом"),
    ("на-ком", "place", "на коне", "на белом коне"),
    ("кого", "value", "гостя", "первого гостя"),
    ("у-кого", "subject", "у врача", "у нового врача"),
]:
    description = [word for word in full.split() if word not in plain.split()]
    card = {"qualifiers": {role: description, "event": ["долго"]}}
    assert d.dialog_open.qualify(plain, target, "", card) == full, target

backend = d.Backend(root / "nerve", False)
backend.full = True
session = d.Session(backend, auto=True)
try:
    with TemporaryDirectory() as tmp:
        d.FEEDBACK = Path(tmp) / "edits.jsonl"
        fact("Зелёная кружка лежит на нижней полке.")
        check("Где лежит кружка?", "на нижней полке")
        check("Где лежит зелёная кружка?", "на нижней полке")
        check("Что лежит на нижней полке?", "зелёная кружка")
        check("Где лежит синяя кружка?", "неизвестно")
        check("Кружка лежит на верхней полке?", "неизвестно")
        assert "нижней полке" in check("Кружка лежит на полке?", "да")
        fact("Синяя кружка лежит на верхней полке.")
        check("Где лежит кружка?", "на нижней полке, на верхней полке")
        check("Синяя кружка лежит на нижней полке?", "неизвестно")
        say("/reset")
        fact("Ася купила красную шапку.")
        check("Что купила Ася?", "красную шапку")
        check("Ася купила синюю шапку?", "неизвестно")
        assert "красную шапку" in check("Ася не купила шапку?", "нет")
        fact("Старый сторож открыл калитку.")
        check("Кто открыл калитку?", "старый сторож")
        fact("У Лены есть новая сумка.")
        check("Что у Лены есть?", "новая сумка")
        fact("Витя резал хлеб острым ножом.")
        check("Чем Витя резал хлеб?", "острым ножом")
        check("Чем Витя резал сыр?", "неизвестно")
        fact("Ира передала соседке новый ключ.")
        check("Кому Ира передала ключ?", "соседке")
        check("Что Ира передала соседке?", "новый ключ")
        fact("Алина уехала из старого дома.")
        check("Откуда уехала Алина?", "из старого дома")
        fact("Пётр пришёл в большой зал.")
        check("Куда пришёл Пётр?", "в большой зал")
        fact("Мяч лежит на широком столе.")
        check("На чём лежит мяч?", "на широком столе")
        fact("Инга передала старой соседке конверт.")
        check("Кому Инга передала конверт?", "старой соседке")
        fact("Вчера утром поезд прибыл в 09:15.")
        check("Когда поезд прибыл?", "вчера в 09:15")
finally:
    backend.close()
print("Уточнения в ответах — OK")
