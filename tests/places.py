"""Place-aware CLI, wire protocol, corrections and proof paths. No training."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import pymorphy3

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as dialog
from dialog_guard import CardGuard, IncompleteCard

b = dialog.Backend(root/"nerve",False)
g = CardGuard(pymorphy3.MorphAnalyzer())
checked = 0
def check(line, expected):
    global checked
    out, rows = b.send(line)
    assert out.strip()==expected, (line,expected,out)
    checked += 1
    return rows

try:
    # Same query after cache hits, and two different spatial links.
    records = check("+ %в:лес p ручей есть","#1")
    assert records[0][1]["place"]==dict(relation="в",object="лес")
    check("? %в:лес p ручей есть","да")
    check("? %в:парк p ручей есть","неизвестно")
    check("? %под:лес p ручей есть","неизвестно")
    check("? p ручей есть","неизвестно")
    check("+ %в:парк !p ручей есть","#2")
    check("? %в:парк p ручей есть","нет")
    check("? %в:лес p ручей есть","да")
    check("+ p фонарь горит","#3")
    check("? %в:парк p фонарь горит","неизвестно")
    for prefix in ("%в:","%:гора","%на:а:б","%под","%в:_"):
        check("/check + "+prefix+" p вещь есть","INVALID")
    check("/reset","")
    # An unqualified event cannot establish the location, even for a
    # negative fact or a repeated query after a successful lookup.
    for sign,answer in (("", "да"), ("!", "нет")):
        check("+ "+sign+"r Лидия:ж собрать корзина:ж","#1")
        check("? r Лидия:ж собрать корзина:ж",answer)
        check("? %в:лес r Лидия:ж собрать корзина:ж","неизвестно")
        check("? %на:берег r Лидия:ж собрать корзина:ж","неизвестно")
        check("? r Лидия:ж собрать корзина:ж",answer)
        check("/reset","")
    for op in ("выше","старше","раньше","после","раньше/отплыл"):
        check("+ %в:цех r А "+op+" Б","#1")
        check("+ %в:цех r Б "+op+" В","#2")
        check("? %в:цех r А "+op+" В","да")
        check("? %в:цех r В "+op+" А","нет")
        check("? %в:порт r А "+op+" В","неизвестно")
        check("? %в:цех r А "+op+" Г","неизвестно")
        check("/reset","")
    check("+ %в:зал r А выше Б","#1")
    check("+ %в:офис r Б выше В","#2")
    check("? %в:зал r А выше В","неизвестно")
    check("+ r А раньше/выехал Б","#3")
    check("+ r Б раньше/приехал В","#4")
    check("? r А раньше/выехал В","неизвестно")
    check("+ %в:цех r бак масса-кг 12","#5")
    check("? %в:парк r бак больше-кг 10","неизвестно")
    check("? %в:цех r бак больше-кг 10","да")
    check("+ %в:цех r деталь серийный-номер 7","#6")
    check("? %в:парк r деталь серийный-номер 8","неизвестно")
    check("? %в:цех r деталь серийный-номер 8","нет")
    check("/reset","")
    check("+ %в:квартал p музей находится","#1")
    check("+ %в:округ p квартал находится","#2")
    check("? %в:округ p музей находится","да")
    check("? %в:музей p округ находится","нет")
    check("+ %в:музей p зал открыт","#3")
    check("? %в:округ p зал открыт","неизвестно")
    check("+ if p зал открыт & p касса открыта > p вход разрешён","#5")
    check("+ %в:округ p касса открыта","#6")
    check("? %в:музей p вход разрешён","неизвестно\nНе доказано: p касса открыта")
    check("+ %в:музей p касса открыта","#7")
    check("? %в:музей p вход разрешён","да")
    check("/reset","")
    g.check("В шатре горит свет.",["+ %в:шатёр p свет горит"])
    g.check("На льду лежит мяч.",["+ %на:лёд p мяч лежит"])
    for text,cmd in [
        ("В шатре горит свет.", "+ %в:костёр p свет горит"),
        ("На балконе свет горит.", "+ %в:балкон p свет горит"),
        ("В лесу ручей есть.", "+ %в:парк p ручей есть"),
        ("Кран выше мачты.", "+ p кран мачта"),
        ("Вчера пёс спал в доме.", "+ %в:дом p пёс спал"),
        ("В марте пёс спал.", "+ p пёс спал"),
        ("В саду нет воды.", "+ %в:сад p вода есть")]:
        try:
            g.check(text,[cmd])
        except IncompleteCard:
            continue
        raise AssertionError(text)
    with TemporaryDirectory() as tmp:
        dialog.FEEDBACK = Path(tmp)/"journal.jsonl"
        e = dialog.Encoder.__new__(dialog.Encoder)
        e.morph = g.morph
        for phrase in ("А выше Б.", "B старше C?", "Роман выше Глеба на 7 сантиметров.",
                       "Лида пришла раньше, чем Борис.", "В сарае нет молока."):
            parsed = e.relation_lists(phrase)
            assert parsed, phrase
            b.validate(parsed.lines)
            g.check(phrase,parsed.lines)
        draft = e.relation_lists("В музее свет горит.")
        assert draft.lines==["+ %в:музей p свет:м горит"]
        draft.guard = g
        draft.edit("+ %в:музей p свет горит",e,b)
        draft.applied = check(draft.lines[0],"#1")
        draft.save()
        assert not dialog.FEEDBACK.exists()
        row = json.loads(dialog.FEEDBACK.with_suffix(".places.jsonl").read_text())
        assert row["cards"][0]["place"]==dict(relation="в",object="музей")
        check("! #1 музей завод","#1")
        check("? %в:музей p свет горит","неизвестно")
        check("? %в:завод p свет горит","да")
finally:
    b.close()
print(f"Места и сравнения — {checked} команд, 7 отказов и запись правки проверены.")
