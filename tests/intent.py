"""Exercise the real unified entry point with an isolated graph."""
from pathlib import Path
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import unified as ui
from dialog_smalltalk import Reply, RESPONSES
from intent_head import decide

backend=ui.Backend(root/"nerve",False)
store=ui.Personal(":memory:")
session=ui.Session(backend,store)
console=ui.Console(session)

try:
    for cmd in ("/help","/reset","/facts"):
        assert not isinstance(console.handle(cmd),Reply)
    assert session.facts.encoder is None
    for text,label in [("Привет!","greeting"),("превет","greeting"),
                       ("Как дила?","wellbeing"),("Кто ты?","identity"),
                       ("Что ты умеешь?","skills"),("Спасибо!","thanks"),
                       ("До свидания","farewell")]:
        result=console.handle(text)
        assert isinstance(result,Reply) and result==RESPONSES[label],(text,result)
    assert not backend.records
    model=session.smalltalk.model
    assert model.features.net is session.facts.encoder.pair[0]
    assert not any(p.requires_grad for p in model.features.net.parameters())
    import torch
    guesses,_=decide(torch.tensor([[0.,1.,0.,0.,0.,0.,0.]]),torch.tensor([True]),model.threshold)
    assert guesses.item()==0
    for text in ("нет","да","/quit","? p кто спит","Пока не знаю.",
                 "Солнце светит.","Кто принёс зонтик?","Кто сказал спасибо?",
                 "Она сказала «привет».","Скажи, кто передал привет Соне?"):
        assert session.smalltalk.reply(text,session.facts) is None,text
    assert "Запомнил" in console.handle("Саша купил зонт.")
    answer=console.handle("Кто купил зонт?")
    assert answer.splitlines()[0]=="Саша",answer
    saved=backend.records.copy()
    assert isinstance(console.handle("спасибо"),Reply)
    assert console.handle("/why")==answer and backend.records==saved
    console.handle("/reset")
    assert "Хотите починить" in console.handle("У меня сломался велосипед, куда идти?")
    before=console.handle("/why")
    assert isinstance(console.handle("Привет"),Reply)
    assert console.handle("/why")==before
    assert "починить велосипед" in console.handle("да")
    console.handle("/reset")
    with tempfile.TemporaryDirectory() as tmp:
        f=Path(tmp)/"story.txt"
        f.write_text("Оля нашла ключ.")
        assert "принято 1" in console.handle("/load "+str(f))
        assert console.handle("Кто нашёл ключ?").startswith("Оля")
    assert console.handle("/quit") is False
finally:
    backend.close()
    store.db.close()
print("Намерения, порог, общий энкодер, память и уточнения — OK")
