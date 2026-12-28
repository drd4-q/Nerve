"""The optional fallback cannot cast a second vote or bypass the guard."""
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import dialog_encoder as ui
from dialog_clauses import split_for_encoder

enc = ui.Encoder()
with patch.dict("os.environ", NERVE_RULES_FIRST="1"):
    backend = ui.Backend(Path.cwd()/"nerve",False)
    session = ui.Session(backend)
try:
    session.encoder = enc
    session.guard = ui.CardGuard(enc.morph)
    with patch.object(enc,"pointer",side_effect=AssertionError) as pointer:
        session.handle("Лиза читает книгу.")
        assert session.draft and not session.draft.neural
        pointer.assert_not_called()
    draft = ui.Draft("Лиза читает книгу.","",["+ p лиза:ж читает"],guard=session.guard)
    session.draft = draft
    with patch.object(enc,"pointer",return_value=ui.Draft(
            draft.text,"",["+ r лиза:ж читает книга"],neural=True)) as pointer:
        session.preview_input()
        assert session.draft.neural and pointer.call_count==1
    with patch.object(enc,"extract",return_value=([dict(cards=[],invalid=True)],None)):
        try:
            enc.pointer("Лиза читает книгу.","")
        except ui.IncompleteCard:
            pass
        else:
            raise AssertionError("an empty prediction was accepted")
finally:
    assert not backend.close()
for text,expected in (
        ("Водитель, которому я помогал, ушёл.",["я помогал водителю.","Водитель ушёл."]),
        ("Я увидел зал, в котором играл оркестр.",["Я увидел зал.","в зале играл оркестр."]),
        ("Вера достала ключ, который купила.",["Вера достала ключ.","Вера купила ключ."]),
        ("Лиза спит, а Ира играет?",["Лиза спит.","Ира играет?"]),
        ("Он сказал, что ты пришёл, а я ушёл.",None),
        ("Если ты спишь, а я работаю, мы мешаем друг другу.",None)):
    result = split_for_encoder(enc,text)
    assert result==expected,(text,result)
