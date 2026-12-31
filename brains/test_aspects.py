"""Behaviour tests on a private graph populated through the real confirmation UI."""
from pathlib import Path
from tempfile import TemporaryDirectory

from cli import Session
from graph import AT, NEED, SUITS
from personal import Personal

TEXT=(
    "На сковороде жарят мясо.",
    "В кастрюле варят суп.",
    "Чайник нужен для кипячения воды.",
    "В духовке запекают рыбу.",
    "Для шлифования доски нужна машинка.",
    "Венчиком взбивают сливки.",
    "В камере замораживают ягоды.",
    "Фен нужен для сушки густой шерсти.",
    "В печи можно запечь яблоко.",
)
YES=(
    ("Мне нужно пожарить мясо. Сковорода или тарелка?", "сковорода",1),
    ("Мне нужно жарить мясо. Тарелка или сковорода?", "сковорода",1),
    ("Где пожарить мясо?", "на сковороде",1),
    ("Хочу сварить суп. В кастрюле или на сковороде?", "кастрюля",2),
    ("Где варят суп?", "в кастрюле",2),
    ("Мне нужно вскипятить воду. Чайник или стакан?", "чайник",3),
    ("Чем кипятить воду?", "чайник",3),
    ("Чем вскипятить воду, часами или чайником?", "чайник",3),
    ("Что нужно для кипячения воды?", "чайник",3),
    ("Мне нужно запечь рыбу. Духовка или кастрюля?", "духовка",4),
    ("Чем отшлифовать доску?", "машинка",5),
    ("Чем взбить сливки?", "венчик",6),
    ("Где заморозить ягоды?", "в камере",7),
    ("Чем высушить густую шерсть?", "фен",8),
    ("Где запекать яблоко?", "в печи",9),
    ("Где запечь яблоки?", "в печи",9),
    ("Чем отшлифовать доски?", "машинка",5),
    ("Где заморозить ягоду?", "в камере",7),
)
NO=(
    "Где заварить суп?", "Где обжарить мясо?",
    "Где пожариться?", "Где жарить?", "Где пожарить рыбу?",
    "Где запечь мясо?", "Где запечь груши?", "Где сварить густой суп?",
    "Мне нужно пожарить мясо и рыбу. Сковорода или тарелка?",
    "Мне нужно пожарить мясо. Кастрюля или тарелка?",
    "Мне не нужно пожарить мясо. Сковорода или тарелка?",
    "Чем взбить масло?", "Чем взбивать сливки и масло?",
    "Чем высушить шерсть?", "Чем отшлифовать планки?", "Где заморозить грушу?",
)

def test(root):
    db=root/"db"
    path=root/"article.txt"
    path.write_text(" ".join(TEXT),encoding="utf8")
    store=Personal(db)
    s=Session(store)
    acts=s.planner.actions
    for word in ("взбивать","запекать","шлифовать","замораживать","сушить"):
        assert not any(word in (e.head,e.tail) for e in s.base)
    # The loader checks aspect and transitivity with pymorphy3. Every group
    # must have a separate key, including verbs sharing a stem.
    assert len(set(acts.verbs.values()))==len(acts.nouns)
    for v,a in acts.verbs.items():
        assert acts.key(v+" мясо")==acts.key(a+" мясо")
    for v,w in (("варить","заварить"),("жарить","поджарить"),("жарить","обжарить"),
                ("кипятить","вскипеть"),("готовить","приготовиться"),("смешать","перемешать")):
        assert acts.key(v)!=acts.key(w)
    q=YES[0][0]
    assert "Что нужно уметь делать" in s.handle(q)
    assert s.handle("Сковорода").startswith("Сковорода подходит для этого? да/нет")
    assert not store.items() and "да/нет" in s.handle("")
    assert s.handle("нет")=="Ничего не записано."
    assert not s.handle("") and not s.pending and not store.items()
    s.handle(q)
    s.handle("сковорода")
    assert "Предположение — сковорода" in s.handle("да")
    assert s.proof[0].rel==SUITS and s.proof[0].tail=="пожарить мясо"
    store.db.close()
    store=Personal(db)
    s=Session(store)
    assert s.handle(YES[1][0]).startswith("Предположение — сковорода")
    assert s.handle("Где пожарить мясо?").startswith("неизвестно")
    assert s.handle("Хочу пожарить лук. Сковорода или тарелка?").startswith("неизвестно")
    s.handle("/undo")
    assert not store.items()
    a=s.handle("/learn "+str(path))
    for i,sentence in enumerate(TEXT,1):
        assert sentence in a and len(store.items())==i-1,a
        a=s.handle("да")
    assert len(store.items())==len(TEXT)
    store.db.close()
    store=Personal(db)
    s=Session(store)
    for question,item,i in YES:
        out=s.handle(question)
        assert out.splitlines()[0]=="Предположение — "+item,(question,out)
        assert f"предложение №{i} — «{TEXT[i-1]}»" in out and len(s.proof)==1,out
        if i==3:
            assert s.proof[0].rel==NEED and s.proof[0].tail=="кипячение воды"
    assert s.handle("Где поджарить мясо?")=="Поджарить — то же действие, что жарить? да/нет"
    assert not s.proof and not store.aspect_decisions()
    s.handle("нет")
    assert s.handle("Где поджарить мясо?").startswith("неизвестно")
    for question in NO:
        out=s.handle(question)
        assert "из текста" not in out,(question,out)
        assert out.startswith("неизвестно"),(question,out)
    # A general capability may still exist. Do not cite the water sentence
    # as evidence for a different or missing patient.
    for other in ("Чем вскипятить?", "Чем вскипятить молоко?"):
        assert "из текста" not in s.handle(other)
    both=s.handle("Хочу вскипятить воду. Чайник или кастрюля?")
    assert "подходят" in both and "про второй не знаю" not in both,both
    assert "предложение №3" in s.handle("чайник")
    assert "про второй не знаю" in s.handle(q)
    assert len(s.proof)==1 and s.proof[0].rel==AT
    s.handle("/no")
    assert "слабая" in s.handle("1")
    store.db.close()
    store=Personal(db)
    s=Session(store)
    assert s.handle(q).startswith("неизвестно")
    assert s.handle(YES[2][0]).startswith("неизвестно")
    store.db.close()
    print(f"OK — {len(acts.nouns)} видовые пары, {len(YES)} с источником, {len(NO)} отрицательных случаев, подтверждение, отказ, перезапуск и /no.")

if __name__=="__main__":
    with TemporaryDirectory() as d:
        test(Path(d))
