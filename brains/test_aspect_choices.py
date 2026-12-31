"""The full dictionary proposes a question, never evidence by itself."""
from pathlib import Path
from tempfile import TemporaryDirectory
from actions import full_partners
from cli import Session
from graph import CAN, AT, Edge
from personal import Personal, TEXT

SENTENCES=(
    "Утюгом гладят платья.",
    "В машинке стирают рубашки.",
    "Иглой шьют платья.",
    "В духовке можно печь пироги.",
    "Щёткой гладят ткань.",
    "В ателье гладят платья.",
)
QUESTIONS=(
    ("Мне нужно погладить платье. Утюг или чашка?", "погладить", "гладить", "утюг"),
    ("Где постирать рубашку?", "постирать", "стирать", "в машинке"),
    ("Чем сшить платье?", "сшить", "шить", "игла"),
    ("Где испечь пирог?", "испечь", "печь", "в духовке"),
)
def check(root):
    assert sum(map(len,full_partners().values()))==2*11209
    path=root/"article.txt"
    path.write_text(" ".join(SENTENCES),encoding="utf8")
    db=root/"brain.sqlite"
    store=Personal(db)
    session=Session(store)
    ask=session.handle
    out=ask("/learn "+str(path))
    for sentence in SENTENCES:
        assert sentence in out,out
        out=ask("да")
    original=store.items(),store.citations(),store.changes()
    assert len(store.items())==len(SENTENCES)
    assert ask("Где печь пирог?").startswith("Предположение — в духовке")
    assert ask("Чем гладят платье?").startswith("Предположение — утюг")
    assert "да/нет" in ask(QUESTIONS[0][0])
    ask("/cancel")
    assert not store.aspect_decisions()
    for i,(question,verb,known,answer) in enumerate(QUESTIONS,1):
        prompt=f"{verb.capitalize()} — то же действие, что {known}? да/нет"
        assert ask(question)==prompt,question
        assert not session.proof and not session.aspect
        assert ask("")==ask("может быть")==prompt
        assert len(store.aspect_decisions())==i-1
        out=ask("да")
        assert out.startswith("Предположение — "+answer+"\n") and SENTENCES[i-1] in out,out
        assert f"{known} = {verb} (из словаря)" in out and len(session.proof)==1
        assert len(store.aspect_decisions())==i
    for question in ("Где погладить платье?","Чем погладить ткань?"):
        assert ask(question)=="Погладить — то же действие, что гладить? да/нет"
        assert "да/нет" not in ask("нет")
    assert len(store.aspect_decisions())==6 and sum(store.aspect_decisions().values())==4
    store.db.close()
    store=Personal(db)
    session=Session(store)
    ask=session.handle
    for question,verb,known,answer in QUESTIONS:
        assert ask(question).startswith("Предположение — "+answer+"\n"),question
    assert ask("Чем погладить платья?").startswith("Предположение — утюг")
    assert ask("Где испечь пироги?").startswith("Предположение — в духовке")
    rejected=("Где погладить платья?","Чем погладить ткань?","Где испечь пирогу?",
              "Где испечь торт?", "Где испечь сладкие пироги?", "Где испечь?",
              "Чем сшить пальто?", "Где сшить платье?", "Чем испечь пирог?",
              "Чем погладить?", "Чем сшивать платье?", "Чем погладить платье и юбку?",
              "Мне нужно сшить платье. Ключ или клубок?", "Чем не погладить платье?")
    for q in rejected:
        reply=ask(q)
        assert reply.startswith("неизвестно") and not session.proof and not session.aspect,(q,reply)
        assert not session.pending or session.pending[1].kind!="aspect"
    assert "гладить = погладить" in ask("/links")
    ask(QUESTIONS[0][0])
    assert "отключить только пару" in ask("/no")
    ask("2")
    assert ask(QUESTIONS[0][0]).startswith("неизвестно")
    assert ask("Чем гладят платье?").startswith("Предположение — утюг")
    assert original==(store.items(),store.citations(),store.changes())
    store.db.close()
    print(f"OK — 4 подтверждения и 2 отказа после перезапуска, {len(rejected)} защитных проверок, /no.")

def several():
    store=Personal(":memory:")
    store.add((Edge("игла",CAN,"шить рубашку",.8,TEXT),
               Edge("машинка",CAN,"сшивать рубашку",.8,TEXT)))
    s=Session(store)
    q="Чем сшить рубашку?"
    prompt=s.handle(q)
    assert prompt=="Сшить — то же действие, что сшивать? да/нет",prompt
    assert s.handle("нет").startswith("неизвестно")
    assert s.handle(q)=="Сшить — то же действие, что шить? да/нет"
    assert s.handle("да").startswith("Предположение — игла")
    assert s.handle("Чем сшивать рубашку?").startswith("Предположение — машинка")
    assert len(s.proof)==1 and not s.aspect
    store.db.close()
    print("OK — выбор между двумя выученными глаголами, отказ и отсутствие переноса по цепочке.")

def reverse():
    store=Personal(":memory:")
    store.add((Edge("салон",CAN,"сшить белое платье",.8,TEXT),
               Edge("погладить платья",AT,"цех",.8,TEXT)))
    s=Session(store)
    ask=s.handle
    assert ask("Чем шить белые платья?")=="Шить — то же действие, что сшить? да/нет"
    assert "Предположение — салон" in ask("/yes")
    assert "да/нет" not in ask("Чем шить красное платье?")
    assert ask("Где гладить платье?")=="Гладить — то же действие, что погладить? да/нет"
    assert "в цехе" in ask("да")
    store.add((Edge("станок",CAN,"шить белые платья",.8,TEXT),))
    s.reload()
    out=ask("Чем шить белое платье?")
    assert "станок" in out and "из словаря" not in out,out
    actions=s.planner.actions
    assert actions.patient(("платья","сестры"))==("платье","сестры")
    assert actions.patient(("часы",))!=actions.patient(("час",))
    assert actions.patient(("пироги",))==("пирог",)
    store.db.close()
    print("OK — обратное направление, определения, прямое свидетельство и число.")

if __name__=="__main__":
    with TemporaryDirectory() as d:
        check(Path(d))
    reverse()
    several()
