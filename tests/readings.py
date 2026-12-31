"""Meaningful choices only. All branches use the same C memory and real model."""
import contextlib
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as ui


def say(text):
    with contextlib.redirect_stdout(io.StringIO()) as output:
        session.handle(text)
    return output.getvalue().strip()


def fact(text):
    result = say(text)
    assert "Подтвердить?" in result and "Выберите" not in result,(text,result)
    assert say("да")=="Запомнил."


def choice(text):
    state = (b.records.copy(),b.claims.copy(),b.utterances.copy(),b.last_claim,b.event)
    result = say(text)
    assert "Выберите" in result and "1." in result and "2." in result,(text,result)
    assert state==(b.records,b.claims,b.utterances,b.last_claim,b.event)
    assert not b.waiting and b.saved_state is None
    return result


with TemporaryDirectory() as tmp:
    ui.FEEDBACK = Path(tmp)/"journal.jsonl"
    b = ui.Backend(root/"nerve",False)
    b.full = True
    session = ui.Session(b,auto=True)
    try:
        for text in ("Вася в комнате.","Иван пишет письмо.","Лена помогает Олегу.",
                     "Антон играет с мячом.","Миша пишет другу.","Лена гуляет с собакой.",
                     "Мама позвонила сыну.","Аня в парке.","Павел пишет сестре.","Оля читает книгу."):
            say("/reset")
            fact(text)
            assert b.records[1]["source"]=="FACT"
            result = say(text[:-1]+"?")
            assert result.startswith("да\nТы это говорил:") and text[:-1] in result,(text,result)
        say("/reset")
        assert say("Мать позвала дочь?").startswith("неизвестно")
        for cancel in ("нет","/cancel",""):
            choice("Мать позвала дочь.")
            assert "Выберите" in say("да")
            say(cancel)
            assert not b.records and not session.choices and not session.draft
        for phrase in ("Пони увидел кенгуру.","Лань заметила рысь.","Мышь напугала лошадь.",
                       "Мать не разбудила дочь.","Дочь навестила мать."):
            choice(phrase)
            say("нет")
        assert "Дочь позвала мать." in choice("Мать позвала дочь.")
        assert say("2")=="Запомнил." and b.records[1]["claim"]["subject"]=="дочь"
        choice("Мать позвала дочь?")
        assert say("1").startswith("неизвестно")
        choice("Мать позвала дочь?")
        reply = say("2")
        assert "Ты это говорил: дочь позвала мать." in reply,reply
        choice("Мать позвала дочь.")
        assert say("1")=="Запомнил."
        assert say("Дочь позвала мать?").startswith("да")
        assert len(b.records)==2
        say("/reset")
        fact("Наташа старше Риты.")
        assert "Потому что" in say("Рита старше Наташи?")
        say("/reset")
        fact("Саша не пришёл.")
        assert "Ты это говорил: «Саша не пришёл»" in say("Саша пришёл?")
        say("/reset")
        assert not b.utterances and not ui.FEEDBACK.exists()
        fact("Лена встретила Олю.")
        assert say("Она ушла?").startswith("неизвестно")
        assert not b.waiting
        fact("Лена ушла.")
        assert "Лена или Оля" in say("Она ушла?")
        say("/cancel")
        say("/reset")
        assert say("Андрей спал в семь?").startswith("неизвестно")
        fact("Андрей спал в семь утра.")
        assert say("Андрей спал в семь?").splitlines()[0]=="да"
        say("/reset")
        assert say("Иван и Пётр подняли шкаф?").startswith("неизвестно")
        assert "вместе" in say("Иван и Пётр подняли шкаф.")
    finally:
        b.close()
print("Различение смыслов, обе ветви, отмена и прямая ссылка на реплику — OK")
