"""Natural dialog, with the real pointer model. No automatic choice of reading."""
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
    prompt = say(text)
    assert "Подтвердить?" in prompt,(text,prompt)
    result = say("да")
    assert result=="Запомнил.",(text,result)


def check(text,expected,*parts):
    reply = say(text)
    assert reply.splitlines()[0]==expected and all(p in reply for p in parts),(text,reply,expected,parts)
    if expected in ("да","нет","да (по факту за вчера)"):
        assert "\nПотому что " in reply,reply
    if expected=="неизвестно":
        assert len(reply.splitlines())>1 and "Потому что" not in reply,reply
    assert not any(x in reply for x in ("#","? p ","+ p ","pass/","impers/","cmp/","fut/")),reply
    samples.append((text,reply))
    return reply


samples = []
with TemporaryDirectory() as tmp:
    ui.FEEDBACK = Path(tmp)/"journal.jsonl"
    b = ui.Backend(root/"nerve",False)
    b.full = True
    session = ui.Session(b,auto=True)
    try:
        # A question, a statement, both answers and all cancellation routes.
        for cancel in ("нет","/cancel",""):
            response = say("Маша в саду?")
            assert "Выберите" in response,response
            assert "Выберите" in say("да")
            say(cancel)
            assert not b.records and not session.choices and not session.draft
        check("Маша в саду?","Что вы имели в виду?","Маша находится в саду?","У Маши есть сад?")
        assert not b.records and say("1").startswith("неизвестно")
        check("Вася в комнате?","Что вы имели в виду?","Вася находится в комнате?","У Васи есть комната?")
        assert not b.records and "у Васи есть комната" in say("2")
        check("Иван пишет письмо.","Что вы имели в виду?","Иван пишет письмо.","По словам Ивана")
        assert not b.records and say("2")=="Запомнил."
        assert b.records[1]["source"]=="REPORT"
        say("/reset")
        assert "Выберите" in say("Иван пишет письмо.")
        assert say("1")=="Запомнил." and b.records[1]["source"]=="FACT"
        say("/reset")
        fact("Вера спит.")
        fact("Миша читает.")
        assert "Миша" not in check("Вера спит?","да","Вера спит.")
        check("Вера не спит?","нет","Вера спит.")
        check("Ира спит?","неизвестно","Ира спит")
        check("Где спит Вера?","неизвестно","где Вера спит")
        say("/reset")
        fact("Лена не пришла.")
        check("Лена пришла?","нет","Лена не пришла.")
        check("Лена не пришла?","да","Лена не пришла.")
        say("/reset")
        fact("Дима старше Олега.")
        fact("Олег старше Антона.")
        check("Дима старше Антона?","да","Дима старше, чем Олег","Олег старше, чем Антон")
        check("Антон старше Димы?","нет","Дима старше, чем Олег","Олег старше, чем Антон")
        say("/reset")
        fact("Если Лена читает и Вера спит, то Миша отдыхает.")
        fact("Вера спит.")
        check("Миша отдыхает?","неизвестно","Не подтверждено «Лена читает»")
        fact("Лена читает.")
        check("Миша отдыхает?","да","Лена читает","Вера спит","правило","Миша отдыхает")
        say("/reset")
        say("+ if p Лена читает & p Вера спит > p Миша отдыхает")
        say("+ p Лена читает")
        say("+ !p Вера спит")
        check("Миша отдыхает?","неизвестно","Опровергнуто условие «Вера спит»")
        say("+ !p Лена читает")
        check("Лена читает?","неизвестно","и за, и против")
        say("/reset")
        fact("Я вчера сломал ноутбук.")
        check("Ноутбук сломан?","да (по факту за вчера)","сломал ноутбук вчера")
        say("/reset")
        assert b.knowledge, "Сначала соберите knowledge.sqlite3"
        check("Париж — столица Франции?","да","Wikidata","Франция → столица → Париж")
        check("Волк — это млекопитающее?","да","Wikidata","псовые","хищные","млекопитающие")
        check("Волк — это птица?","неизвестно","волк","птицы")
        assert not b.records and not b.evidence
        fact("Столица Франции — Лион.")
        assert "Wikidata" not in check("Лион — столица Франции?","да","Лион — столица Франции")
        assert len(samples)==20
        # The proof for a later turn must use the resolved name, including edits.
        say("/reset")
        fact("Ира пришла.")
        fact("Она читает.")
        assert "Ира читает." in say("Ира читает?")
        say("! #2 Ира Лена")
        updated = say("Лена читает?")
        assert "Лена читает." in updated and "Ира" not in updated,updated
        say("/reset")
        say("+ U p Лена читает")
        assert say("Лена читает?").startswith("неизвестно")
        say("/reset")
        fact("Если Лена спит, то Лена отдыхает.")
        reply = say("Если Лена спит, то Лена отдыхает?")
        assert reply.startswith("да\nПотому что действует правило"),reply
        assert not ui.FEEDBACK.exists()
        for i,(text,reply) in enumerate(samples,1):
            print(i,text,reply.replace("\n"," · "))
    finally:
        b.close()
