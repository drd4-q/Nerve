"""Fresh dialogue examples and counterexamples, with ordinary validation enabled."""
import sys
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import dialog_encoder as d


def say(text):
    with redirect_stdout(StringIO()) as buf:
        session.handle(text)
    return buf.getvalue().strip()


def fact(text):
    reply = say(text)
    assert "Подтвердить?" in reply, (text, reply)
    out = say("да")
    assert out == "Запомнил.", (text, out)


def check(q, answer):
    out = say(q)
    assert out.splitlines()[0] == answer, (q, out, answer)
    return out


backend = d.Backend(root / "nerve", False)
backend.full = True
session = d.Session(backend, auto=True)
try:
    with TemporaryDirectory() as tmp:
        d.FEEDBACK = Path(tmp) / "edits.jsonl"
        fact("Полотно было белое.")
        assert backend.records[1]["claim"]["value"].startswith("past/")
        check("Полотно было белое?", "да")
        check("Полотно будет белое?", "неизвестно")
        check("Полотно белое?", "неизвестно")
        check("Полотно было серое?", "неизвестно")
        say("/reset")
        fact("Если мосты узкие, то машины медленные.")
        rule = backend.records[1]
        assert all(rule[k]["subject_number"]=="plur" for k in ("claim","premise")),rule
        fact("Мосты узкие.")
        assert backend.records[2]["claim"]["subject_number"]=="plur"
        check("Машины медленные?", "да")
        check("Мост узкий?", "неизвестно")
        check("Машина медленная?", "неизвестно")
        say("/reset")
        fact("Моя сестра — архитектор.")
        fact("Юлия — моя сестра.")
        fact("Юлия работает в театре.")
        check("Юлия архитектор?", "да")
        check("Моя сестра работает в театре?", "да")
        check("Моя сестра работает в школе?", "неизвестно")
        fact("Ольга — моя сестра.")
        check("Ольга архитектор?", "неизвестно")
        check("Юлия архитектор?", "неизвестно")
        say("/reset")
        fact("Группа Д нашла клад.")
        fact("Группа Ж не нашла клад.")
        check("Группа Д нашла клад?", "да")
        check("Группа Ж нашла клад?", "нет")
        check("Группа З нашла клад?", "неизвестно")
        check("Группа нашла клад?", "неизвестно")
        say("/reset")
        fact("Катя оставила перчатки дома.")
        check("Что оставила Катя?", "перчатки")
        check("Где Катя оставила перчатки?", "дома")
        check("Катя оставила перчатки в парке?", "неизвестно")
        assert backend.records[1]["claim"]["value_number"]=="plur"
        fact("Турист шёл вдоль озера.")
        check("Где шёл турист?", "вдоль озера")
        check("Турист шёл вдоль канала?", "неизвестно")
        fact("Борис ушёл до рассвета.")
        check("Борис ушёл до рассвета?", "да")
        check("Борис ушёл до заката?", "неизвестно")
        fact("Денис пришёл.")
        check("Денис пришёл до рассвета?", "неизвестно")
        say("/reset")
        fact("Автобус ещё не приехал.")
        check("Автобус приехал?", "нет")
        check("Автобус приедет?", "неизвестно")
        check("Автобус приехал вчера?", "неизвестно")
        fact("Игорь просыпается поздно.")
        check("Кто просыпается поздно?", "Игорь")
        check("Кто просыпается рано?", "неизвестно")
        fact("Их дочь режет яблоки ножом.")
        item = backend.records[max(backend.records)]
        assert item["claim"]["value_number"]=="plur" and item["participant"]["role"]=="ablt",item
        assert item["residual"]==["Их"]
        check("Чем дочь режет яблоки?", "ножом")
        check("Чем дочь режет груши?", "неизвестно")
        check("Чем наша дочь режет яблоки?", "неизвестно")
        fact("Стена гаража была покрашена.")
        assert backend.records[max(backend.records)]["claim"]["value"].startswith("past/pass/")
        check("Стена гаража была покрашена?", "да")
        check("Стена гаража покрашена?", "неизвестно")
        check("Стена сарая была покрашена?", "неизвестно")
        fact("Василий прочитал третью главу.")
        check("Василий прочитал главу?", "да")
        check("Василий прочитал первую главу?", "неизвестно")
        check("Василий прочитал третью главу?", "да")
        say("/reset")
        fact("Директор завода — Борис.")
        check("Кто директор завода?", "Борис")
        check("Кто директор школы?", "неизвестно")
        fact("Водителя зовут Виктор.")
        check("Как зовут водителя?", "Виктор")
        check("Как зовут продавца?", "неизвестно")
        fact("Сосед — продавец.")
        check("Как зовут продавца?", "неизвестно")
        say("/reset")
        for phrase in ("Мальчик хотел прочитать вторую главу.", "Мальчик чуть не прочитал вторую главу.",
                       "Мальчик пообещал прочитать вторую главу."):
            if "Подтвердить?" in say(phrase):
                say("да")
            say("/cancel")
            check("Мальчик прочитал главу?", "неизвестно")
finally:
    backend.close()
print("Сборка, число и границы вывода — OK")
