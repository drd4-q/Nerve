"""Case, possession and number without model-specific fallback."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from dialog_encoder import Backend, Encoder
from dialog_guard import CardGuard, IncompleteCard

b=Backend(root/"nerve",False)
e=Encoder.__new__(Encoder)
e.morph=b.keys.morph
g=CardGuard(e.morph)
def play(text,want):
    draft=e.relation_lists(text)
    assert draft,text
    b.validate(draft.lines)
    g.check(text,draft.lines)
    out=[b.send(cmd)[0].strip() for cmd in draft.lines]
    assert out==[want],(text,draft.lines,out,want)

try:
    for sg,pl,gen in [("ботинок","ботинки","ботинок"),("перчатка","перчатки","перчаток"),
                      ("ведро","вёдра","вёдер"),("конёк","коньки","коньков"),
                      ("гвоздь","гвозди","гвоздей")]:
        b.send("/reset")
        play(f"У Киры есть {pl}.","#1")
        play(f"У Киры есть {sg}?","да")
        play(f"У Романа нет {gen}.","#2")
        play(f"У Романа есть {pl}?","нет")
        play(f"У Романа есть {sg}?","нет")
        play("У Романа есть барабан?","неизвестно")
    b.send("/reset")
    play("Перчатки лежат на полке.","#1")
    play("Перчатка лежит на полке?","да")
    play("Они лежат на полке?","да")
    b.send("/reset")
    play("У Марка нет коньков.","#1")
    play("У Виктора есть коньки.","#2")
    play("У него есть коньки?","Кто: Марк или Виктор?")
    assert b.send("Марк")[0].strip()=="нет"
    b.send("/reset")
    play("У Тани есть ножницы.","#1")
    play("У Тани есть ножницы?","да")
    for text,line in [("У Лизы нет коньков.","+ !h Лиза лыжа"),
                      ("У Лизы нет ключей.","+ h Лиза ключ"),
                      ("У Веры есть ключ и замок.","+ h Вера ключ"),
                      ("Вера закрыла окно.","+ h Вера окно")]:
        try:g.check(text,[line])
        except IncompleteCard:pass
        else:raise AssertionError((text,line))
finally:
    b.close()
print("Предметы, падежи, число и сохранение ссылок — OK")
