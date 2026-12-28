"""Exercise the installed model and the real pipe, never the user's feedback file."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
data = Path(os.environ.get("NERVE_DATA", Path.home() / "ds")).resolve()
script = """\
У Маши есть карта.
/edit
нет
? h Маша карта
Дима ушёл.
/edit
да
Саша пришёл.
/edit
да
Он ушёл?
/edit
да
Саша
/reset
У Димы есть ключ.
/edit
да
У него есть ключ?
/edit
да
/reset
Свет горит.
/edit
+ !p свет горит
нет
? p свет горит
Свет горит.
/edit
нет
/edit + !p свет горит
да
Свет горит?
/edit
? p свет горит
да
/reset
Маша читает книгу.
/edit
! книга журнал
да
! #1 журнал блокнот
? r Маша читает блокнот
/reset
Дима сказал, что поезд ушёл.
/edit
да
? s Дима сказал > p поезд ушёл
? p поезд ушёл
/reset
У Лены есть карта.
/edit
+ h Лена карта ; + INVALID
да
+ h Лена:ж карта ; + p Лена:м дома
да
/cancel
? h Лена карта
/reset
У Веры нет зонта.
/edit
+ !h Вера зонт
да
? h Вера зонт
/reset
Если зал открыт и свет горит, то показ начат.
/edit
+ if p зал открыт & p свет горит > p показ начат
да
/reset
Дима и Олег пришли
/edit
+ 2
да
нет
? p Дима пришёл
? p Олег пришёл
Дима и Олег пришли
/edit
да
? p Дима пришёл
? p Олег пришёл
? p он пришёл
Дима
/reset
Варя и Борис не уехали.
/edit
да
? p Варя уехала
? p Борис уехал
/reset
У Маши есть ключ.
/edit
+ r Маша держит
+ @1440 p Маша дома
+ if p А готов & > p Б готов
+ h Маша ключ
да
? h Маша ключ
/reset
Свет горит?
/edit
+ 2
нет
/reset
Дима и Олег купили масло и хлеб.
/edit
каждый
да
Дима купил масло?
/edit
да
Купил ли Дима хлеб?
/edit
да
Олег купил хлеб?
/edit
да
Олег купил масло?
/edit
да
Олег купил сыр?
/edit
да
Дима купил масло и сыр?
/edit
да
/reset
Дима и Олег подняли стол.
/edit
да
вместе
да
Дима поднял стол один?
/edit
да
Олег поднял стол?
/edit
да
Олег и Дима вместе подняли стол?
/edit
да
/reset
Маша купила газету и книгу.
/edit
да
Маша купила газету?
/edit
да
Маша купила книгу?
/edit
да
/reset
Лена, Вера и Олег принесли соль, масло, воду и хлеб.
/edit
1
да
Лена принесла воду?
/edit
да
Олег принёс соль?
/edit
да
/reset
Дима, Олег, Мария и Борис купили хлеб, молоко, чай и масло.
? r Дима купил хлеб
/reset
Дима и Олег подняли стол.
/edit
2
нет
? r Дима+Олег подняли стол
/reset
Дима и Олег купили хлеб и чай.
/edit
+ r Дима купил хлеб ; + r Дима купил чай ; + r Олег купил хлеб ; + r Олег купил чай
да
? r Олег купил чай
/reset
У Павла есть книга.
/edit
да
Он читал её.
/edit
+ r он читал её
да
? r Павел читал книга
Он читал её.
/edit
+ r Павел читал книга
да
/reset
Илья открыл окно и взял книгу.
/edit
да
Илья взял книгу?
/edit
да
Илья открыл книгу?
/edit
да
/quit
"""
with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "test.jsonl"
    file.write_text('{"preserve":1}\n')
    env = dict(os.environ, NERVE_FEEDBACK=str(file))
    out = subprocess.check_output([root/"nerve","dialog"], input=script, text=True,
                                  env=env, cwd=root, timeout=120)
    assert "+ h Маша:ж карта:ж" in out and "+ p Саша пришёл" in out, out
    assert "+ p Дима:м ушёл" in out and "Кто: Дима или Саша?" in out, out
    assert "#1\n#2\nда\nнеизвестно\n" in out and "Набор не принят" in out, out
    prompt = "Подтвердить? да / нет / исправленная карточка\n"
    example = "+ p Дима:м пришёл ; + p Олег:м пришёл"
    # An invalid correction must have no preview of its own and must block
    # an accidental 'yes' on the previous draft, even for a two-card phrase.
    assert "\n+ 2\n" not in out and "+ p _ олег" not in out, out
    assert ("Карточки\n"+example.replace(" ; ", "\n")+"\n"+prompt+
            "Ошибка формата. Проверьте тип и поля карточки №1.\n"+
            "Пример для вашей фразы\n"+example+"\n") in out, out
    assert "Ошибка формата. Сначала исправьте карточку." in out
    assert "Проверьте тип и поля карточки №2." in out
    assert out.count("Пример для вашей фразы\n+ h Маша:ж ключ:м\n")==3, out
    assert "Пример для вашей фразы\n? p свет:м горит\n" in out
    assert "Кто: Дима или Олег?" in out
    assert "+ !p Варя:ж уехала\n+ !p Борис:м уехал" in out
    answers = [x for x in out.splitlines() if x in ("да","нет","неизвестно")]
    assert "+ r он читал её" in out
    assert answers[-3:]==["да","да","неизвестно"], out
    assert answers[:-3] == ["неизвестно","неизвестно","да","неизвестно","нет",
                       "да","да","неизвестно","неизвестно","нет",
                       "неизвестно","неизвестно","да","да","да","нет","нет","да",
                       "да","да","да","да","неизвестно",
                       "неизвестно","неизвестно","да",
                       "да","да","да","да","неизвестно","неизвестно","да"], out
    assert "? r Дима:м купил масло:ср → да" in out
    assert "? r Дима:м купил сыр:м → неизвестно" in out
    assert "Сначала выберите «каждый» или «вместе»." in out
    assert "Дима+Олег:мн подняли стол:м" in out
    assert "Слишком много действий. Разделите фразу." in out
    assert "\n".join(f"#{i}" for i in range(1,13))+"\n" in out
    assert ("+ r Дима:м купил масло:ср\n+ r Дима:м купил хлеб:м\n"
            "+ r Олег:м купил масло:ср\n+ r Олег:м купил хлеб:м") in out
    expanded = json.loads(file.with_suffix(".lists.jsonl").read_text())
    assert len(expanded["cards"])==4 and expanded["cards"][-1]["claim"]["value"]=="чай"
    history = [json.loads(x) for x in file.read_text().splitlines()]
    assert history.pop(0)=={"preserve":1}
    assert len(history)==7, history
    first, question, before, after, last, fixed, pronoun = history
    assert pronoun["previous"]=="У Павла есть книга."
    a = pronoun["cards"][0]["claim"]
    assert (a["subject"],a["value"])==("он","её"), pronoun
    replacement = json.loads(file.with_suffix(".context.jsonl").read_text())
    assert replacement["cards"][0]["claim"]["subject"]=="павел"
    assert fixed["text"]=="У Маши есть ключ." and len(fixed["cards"])==1
    assert fixed["cards"][0]["claim"]["value"]=="ключ"
    assert first["text"]=="Свет горит." and first["cards"][0]["claim"]["neg"]
    assert question["mode"]=="question" and question["text"]=="Свет горит?"
    assert before["cards"][0]["claim"]["value"]=="журнал"
    assert after["supersedes"]==before["id"]
    assert after["cards"][0]["claim"]["value"]=="блокнот"
    assert last["text"]=="У Веры нет зонта." and last["cards"][0]["claim"]["neg"]
    assert len({r["id"] for r in history})==len(history)
    separate = json.loads(file.with_suffix(".rules.jsonl").read_text())
    assert " & " in separate["commands"][0] and "cards" not in separate
    sys.path.insert(0,str(data/"encoder-data"))
    from build import check_card
    for row in history:
        for i,card in enumerate(row["cards"]):
            check_card(card,row["cards"][:i])
    sys.path.insert(0,str(data/"pointer"))
    import model
    tensors = model.tensors(history,model.rules(history),"cpu")
    assert tensors[0].shape[0]==len(history)
    sys.path.insert(0,str(root))
    import pymorphy3
    from dialog_encoder import Encoder, Draft
    encoder = Encoder.__new__(Encoder)
    encoder.morph = pymorphy3.MorphAnalyzer()
    assert encoder.coordinated("Ушли Лиза и Антон.") == ["+ p Лиза:ж ушла", "+ p Антон:м ушёл"]
    assert encoder.coordinated("Даша и Игорь читают") == ["+ p Даша:ж читает", "+ p Игорь:м читает"]
    for phrase in ("Купили хлеб и сыр", "Мяч и обруч забрали", "Лев и Маша пришли?", "Иван вошёл и сел",
                   "Мила читает и Лев спит", "У Иры и Лизы ключ", "Дима и Олега позвали"):
        assert not encoder.coordinated(phrase), phrase
    neg = encoder.relation_lists("Лена и Коля не несут сумку и корзину.")
    assert neg.lines[0] == "+ !r Лена:ж несёт сумка:ж"
    assert neg.lines[-1] == "+ !r Коля:м несёт корзина:ж"
    assert encoder.relation_lists("Коля не несёт корзину?").lines == ["? !r Коля:м несёт корзина:ж"]
    assert encoder.relation_lists("Олег, Лена и Вера принесут книгу и мяч").lines[-1] == "+ r Вера:ж принесёт мяч:м"
    for phrase in ("Купили хлеб и сыр","Миша вошёл и сел","Дима взял хлеб и Олег купил сыр"):
        assert encoder.relation_lists(phrase) is None
    # The fallback must not pass a lost pronoun on to memory.
    try:
        Draft("Он видел её.","",["+ p он видел"]).preview(None,["+ p он видел"])
    except ValueError as error:
        assert "местоимение" in str(error)
    else:
        raise AssertionError("Потерянное местоимение принято")
    encoder.tokens = model.toks
    samples = {
        "У Иры есть лампа, ваза и ложка.": [
            "+ h Ира:ж лампа:ж", "+ h Ира:ж ваза:ж", "+ h Ира:ж ложка:ж"],
        "В коробке лежат кубик, шар и ножницы.": [
            "+ %в:коробка p кубик:м лежит", "+ %в:коробка p шар:м лежит",
            "+ %в:коробка p ножницы:мн лежат"],
        "В шкафу лежали ключ и нож.": [
            "+ %в:шкаф p ключ:м лежал", "+ %в:шкаф p нож:м лежал"],
        "Рома взял фонарь и зажёг свечу.": ["+ r Рома:м взял фонарь:м", "+ r Рома:м зажёг свеча:ж"],
        "Я купил вилку и миску.": ["+ r я купил вилка:ж", "+ r я купил миска:ж"],
        "Мы читаем книгу и пьём чай.": ["+ r мы читаем книга:ж", "+ r мы пьём чай:м"],
        "Люба не нашла мяч, а он принёс его.": ["+ !r Люба:ж нашла мяч:м", "+ r он принёс его"],
        "Он видел её.": ["+ r он видел её"],
        "Он любит её, а она любит его.": ["+ r он любит её", "+ r она любит его"],
        "У неё нет ручки, но есть карандаш.": ["+ !h неё ручка:ж", "+ h неё карандаш:м"],
        "Аня пила воду и Нина ела грушу.": ["+ r Аня:ж пила вода:ж", "+ r Нина:ж ела груша:ж"],
        "Лара не взяла сыр, а купила сметану.": ["+ !r Лара:ж взяла сыр:м", "+ r Лара:ж купила сметана:ж"],
        "Игорь и Витя шли домой.": ["+ r Игорь:м шёл домой", "+ r Витя:м шёл домой"],
        "Она купила соль и сыр?": ["? r она купила соль:ж", "? r она купила сыр:м"],
        "Он не пришёл, а она пришла.": ["+ !p он пришёл", "+ p она пришла"],
        "Пётр взял хлеб и масло, а Вера купила молоко и сыр.": [
            "+ r Пётр:м взял хлеб:м", "+ r Пётр:м взял масло:ср",
            "+ r Вера:ж купила молоко:ср", "+ r Вера:ж купила сыр:м"],
        "Свет горит, а дверь открыта.": ["+ p свет:м горит", "+ p дверь:ж открыта"],
        "Витя вышел и сел.": ["+ p Витя:м вышел", "+ p Витя:м сел"],
        "Маша купила пирог и съела его.": ["+ r Маша:ж купила пирог:м", "+ r Маша:ж съела его"],
        "Ваня открыл окно и включил свет.": ["+ r Ваня:м открыл окно:ср", "+ r Ваня:м включил свет:м"],
    }
    for text,expected in samples.items():
        d = encoder.draft(text, "У Павла есть книга.")
        assert d.lines==expected, (text,d.lines)
    for text in ("Ира купила хлеб и", "Если Лиза уйдёт, а Вера придёт, то будет вечер.",
                 "Оля сказала, что он спит и она читает.", "В шкафу лежал нож или ключ."):
        assert not encoder.relation_lists(text,split=True), text
    group = encoder.draft("Виктор и Андрей играли в шахматы.", "")
    assert group.joint and group.lines==["+ r Виктор:м играл/в шахматы:мн", "+ r Андрей:м играл/в шахматы:мн"]
    print(f"Перечисления, союзы и местоимения — {len(samples)} фраз, группа и 4 проверки отказа.")
    print(f"RuBERT, pymorphy3, перечисления — OK. Ответы: {len(answers)+2}. "
          f"Записи JSONL и тензоры: {len(history)}. Отдельно проверена правка четырёх карточек.")
