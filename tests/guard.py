"""Checks for dialog coverage, independent of the learned parser and its weights."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import pymorphy3

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import dialog_encoder as dialog
from dialog_guard import CardGuard, IncompleteCard

morph = pymorphy3.MorphAnalyzer()
guard = CardGuard(morph)
valid = [
    ("У Риты нет воды.", ["+ !h Рита:ж вода:ж"]),
    ("Рита наливала воду.", ["+ r Рита:ж наливать вода:ж"]),
    ("В 09:05 зазвенел звонок.", ["+ @545 p звонок зазвенел"]),
    ("Лодка легче катера?", ["? r лодка легче катер"]),
    ("Щенок бежит в парке.", ["+ r щенок бежит парк"]),
    ("Лев купил соль и муку.", ["+ r Лев купил соль", "+ r Лев купил мука"]),
    ("Павел видит Павла.", ["+ r Павел видит Павел"]),
    ("Если лес пуст, то тропа открыта.", ["+ if p лес пуст > p тропа открыта"]),
    ("Илья сказал, что лёд растаял.", ["+ s Илья сказал > p лёд растаял"]),
]
invalid = [
    ("Утром открыли музей.", ["+ p музей открыли"], ("утром",)),
    ("В 09:05 зазвенел звонок.", ["+ @546 p звонок зазвенел"], ("09:05",)),
    ("Щенок бежит в парке.", ["+ p щенок бежит"], ("парке",)),
    ("Пароход быстрее плота?", ["? p пароход плот"], ("быстрее",)),
    ("Спектакль начался до концерта.", ["+ r спектакль начался концерт"], ("до",)),
    ("Самолёт не сел.", ["+ p самолёт сел"], ("не",)),
    ("У Риты нет воды.", ["+ h Рита вода"], ("нет",)),
    ("Мост не закрыт, а открыт.", ["+ p мост закрыт","+ !p мост открыт"], ("не",)),
    ("Лодка обогнала катер.", ["+ m лодка катер"], ("обогнала",)),
    ("Вода кипит.", ["+ p вода:ж воды"], ("Совпали","кипит")),
    ("Часы стоят.", ["+ p часы стоят", "+ p часы часы"], ("Совпали",)),
    ("Если кран закрыт, то вода течёт.", ["+ if p кран кран > p вода течёт"], ("Совпали","закрыт")),
    ("Снег белый.", ["+ !p снег белый"], ("лишнее отрицание",)),
    ("На полке 13 книг.", ["+ r полка содержит книга"], ("13",)),
]
for phrase,lines in valid:
    guard.check(phrase,lines)
for phrase,lines,errors in invalid:
    try:
        guard.check(phrase,lines)
    except IncompleteCard as error:
        assert all(s in str(error) for s in errors), (phrase,error)
    else:
        raise AssertionError(phrase)


class ScriptedEncoder:
    def __init__(self):
        self.morph = morph

    def draft(self,text,previous):
        return dialog.Draft(text,previous,[("? " if text.endswith("?") else "+ ")+"p маяк горит"])

    def noun(self,word):
        return word


with tempfile.TemporaryDirectory() as tmp:
    dialog.FEEDBACK = Path(tmp)/"feedback.jsonl"
    backend = dialog.Backend(root/"nerve",False)
    session = dialog.Session(backend)
    session.encoder = ScriptedEncoder()

    def say(line):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            session.handle(line)
        return out.getvalue()

    try:
        assert say("Ночью маяк горит.").strip()==dialog.UNSUPPORTED
        for line in ("/edit", "да", "+ p маяк горит", "да"):
            response = say(line)
            assert "ночью" in response and "Уточните" in response, response
        assert not session.history and not list(Path(tmp).iterdir())
        assert "Подтвердить?" in say("Маяк горит.")
        assert say("да").strip()=="Запомнил." and 1 in session.history
        assert say("Ночью маяк горит?").strip()==dialog.UNSUPPORTED
        assert "ночью" in say("/edit")
        assert "Уточните" in say("да")
        say("нет")
        assert "Совпали" in say("+ p вода:ж воды")
        assert say("? p маяк горит").strip()=="да"
        assert not list(Path(tmp).iterdir())
    finally:
        backend.close()
print(f"Полнота карточек — принято {len(valid)}, отклонено {len(invalid)}. Уточнение и память проверены.")

# A displaced or omitted relation must not become a yes/no assertion.
for text, line in [
    ("Чем Олег вымыл пол?", "? r Олег вымыл пол"),
    ("Олег пошёл к вокзалу.", "+ r Олег пошёл вокзал"),
    ("Таня отправилась на ярмарку.", "+ r Таня отправилась ярмарка"),
    ("Кирилл тоже не видел Майю.", "+ !r Кирилл видел Майя")]:
    try:
        guard.check(text,[line])
    except IncompleteCard:
        continue
    raise AssertionError(text)
for text,line in [
    ("Чем Олег вымыл пол?", "? ^ablt:чем r Олег вымыл пол"),
    ("Таня отправилась на ярмарку.", "+ r Таня отправилась/на ярмарка"),
    ("Сад просторнее, чем двор?", "? r сад просторнее двор"),
    ("Игорь встретил Антонину.", "+ r Игорь встретил Антонина")]:
    guard.check(text,[line])

# A valid lexical lemma alone cannot turn a plural actor into one person.
for phrase,lines in [
        ("Строители вернулись.",["+ p строитель:м вернулись"]),
        ("Мотор гудел, а фонари мигали.",["+ p мотор:м гудел","+ p фонарь:м мигали"]),
        ("Дети открыли дверь.",["+ r ребёнок:м открыли дверь:ж"])]:
    try:
        guard.check(phrase,lines)
    except IncompleteCard as error:
        assert "множественное число" in str(error),error
    else:
        raise AssertionError(phrase)
for phrase,lines in [
        ("Строители вернулись.",["+ p строители:мн вернулись"]),
        ("Фонари мигали.",["+ p фонарь:м+мн мигали"]),
        ("Строитель принёс доски.",["+ r строитель:м принёс доска:ж+мн"]),
        ("Кот и пёс уснули.",["+ p кот уснул","+ p пёс уснул"])]:
    guard.check(phrase,lines)
guard.check("На пристани нет лодки.", ["+ %на:пристань !p лодка:ж есть"])
