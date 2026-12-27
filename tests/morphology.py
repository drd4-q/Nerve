"""End-to-end checks of productive morphology without any network weights."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from dialog_encoder import Backend, Encoder
from dialog_guard import CardGuard, IncompleteCard

backend = Backend(root/"nerve",False)
encoder = Encoder.__new__(Encoder)
encoder.morph = backend.keys.morph
guard = CardGuard(encoder.morph)
total = 0

def run(phrase,expected=None):
    global total
    draft = encoder.conditional(phrase) or encoder.relation_lists(phrase,split=True)
    assert draft and not draft.joint,phrase
    backend.validate(draft.lines)
    guard.check(phrase,draft.lines)
    for line in draft.lines:
        reply,applied = backend.send(line)
        assert len(applied)==1, (phrase,line,reply)
        if expected:
            assert reply.splitlines()[0]==expected, (phrase,line,reply,expected)
            total += 1
        else:
            assert reply.startswith("#"), (phrase,reply)
    return draft.lines

try:
    for word in ("длиннее","тяжелее","дешевле","крепче","шире","зеленее","тоньше","темнее"):
        backend.send("/reset")
        run(f"Канат {word} троса.")
        run(f"Трос {word} нити.")
        run(f"Канат {word} нити?", "да")
        run(f"Нить {word} каната?", "нет")
        run(f"Нить {word} ремня?", "неизвестно")
    backend.send("/reset")
    run("Тропа длинней дороги, но уже улицы.")
    run("Тропа длиннее дороги?", "да")
    run("Улица уже тропы?", "нет")
    run("Тропа длиннее улицы?", "неизвестно")
    run("Сумка более удобная, чем корзина.")
    run("Корзина более удобная, чем сумка?", "нет")
    backend.send("/reset")
    run("Ирина моложе Ани.")
    run("Аня моложе Ирины?", "нет")
    run("Миша видел Свету.")
    run("Миша видел Свету?", "да")
    run("Света зажгла свет.")
    run("Света зажгла свет?", "да")
    run("Карина позвонила Вике.")
    run("Карина позвонила Вике?", "да")
    run("Нина встретилась с Ритой.")
    run("Нина встретилась с Ритой?", "да")
    backend.send("/reset")
    run("Валера прочитал письмо быстрее, чем Лиза.")
    run("Лиза прочитала письмо быстрее Валеры?", "нет")
    run("Лиза прочитала рассказ быстрее Валеры?", "неизвестно")
    run("Лиза написала письмо быстрее Валеры?", "неизвестно")
    backend.send("/reset")
    run("Если шлагбаум поднят и охранник открыл ворота, то автобус проехал.")
    run("Шлагбаум поднят.")
    run("Автобус проехал?", "неизвестно")
    run("Охранник открыл ворота.")
    run("Автобус проехал?", "да")
    backend.send("/reset")
    run("Если калитка заперта и лампа не горит, то вахтёр отдыхает.")
    run("Калитка заперта.")
    run("Лампа горит.")
    run("Вахтёр отдыхает?", "неизвестно")
    backend.send("/reset")
    run("Если тренер читает газету, то игрок моет мяч.")
    run("Тренер читает газету.")
    run("Игрок моет мяч?", "да")
    run("Игрок читает газету?", "неизвестно")
    backend.send("/reset")
    run("Туристы играли во дворе.")
    run("Они нашли карту.")
    run("Туристы нашли карту?", "да")
    run("Туристы играли в лесу?", "неизвестно")
    run("Саша взял сумку.")
    run("Саша взяла сумку?", "да")
    run("Саша не взяла сумку?", "нет")
    run("Саша брала сумку?", "неизвестно")
    keys=backend.keys
    assert keys.command("+ @360 r Лида играла роль")=="+ @360 r Лида играть роль"
    assert keys.command("? p заказ отправлен")!=keys.command("? p заказ отправил")
    assert keys.command("? r он быстрее/ехал она")==keys.command("? r он быстрее/ехала она")
    assert keys.command("? r они шли домой")=="? r они идти домой"
    backend.send("/reset")
    run("Ящик меньше шкафа.")
    run("Шкаф меньше ящика?", "нет")
    for line,answer in (
        ("+ r X равно 7","#2"),
        ("? r X меньше 9","да"),
        ("? r X больше 9","нет"),
        ("+ r Ира танцевала вальс","#3"),
        ("! #3 танцевала исполнила","#3"),
        ("? r Ира исполнил вальс","да"),
        ("? r Ира танцевала вальс","неизвестно"),
    ):
        output,_ = backend.send(line)
        assert output.strip()==answer,(line,output)
        total += line.startswith("?")
    for text,line in (
        ("Пакет отправлен.", "+ p пакет отправил"),
        ("Света видит Лиду.", "+ r свет видит Лида"),
        ("Игорь старше Нины.", "+ p Игорь Нина"),
        ("Если мост разобран, то проезд закрыт.", "+ if p мост пуст > p проезд закрыт"),
        ("Утром приехала комиссия.", "+ p комиссия приехала"),
        ("Мальчик не видел сову.", "+ r мальчик видел сова"),
    ):
        try:
            guard.check(text,[line])
        except IncompleteCard:
            continue
        raise AssertionError((text,line))
finally:
    backend.close()
print(f"Морфология — проверено ответов {total}, отказов 6 и проверка ключей.")
