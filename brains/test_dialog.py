"""Process-level checks, never touching the real personal graph."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys, subprocess, os
from cli import Session
from personal import Personal

def tests():
    with TemporaryDirectory() as tmp:
        db=Path(tmp)/"isolated.db"
        def run(*lines):
            result=subprocess.run([sys.executable,"-B",str(Path(__file__).with_name("cli.py"))],
                   input="\n".join((*lines,"/quit","")),env=dict(os.environ,NERVE_BRAIN_DB=str(db)),
                   capture_output=True,text=True,check=True)
            return result.stdout

        q="Нужно укоротить ленту. Ножницы или лампа?"
        q2="Хочу укоротить ремень. Что взять, веник или ножницы?"
        assert "нужно для → укоротить" in run(q,"/cancel")
        assert "Сохранено" not in run(q,"не знаю",q,"резать @ 5","/cancel")
        assert "Пользовательских связей нет" in run("/links")
        first=run(q,"резать @ 0,62","да","/links","Самокат на ходу.")
        assert "Сохранено №1" in first and "0.62, от пользователя" in first
        again=run("/facts",q2)
        assert "Фактов нет" in again and "Предположение — ножницы" in again and "от пользователя" in again
        assert "Связь удалена" in run("/delete 1")
        assert "нужно для → укоротить" in run(q2)
        assert "Связь удалена" in run(q,"резать","да","/undo")
        assert "Пользовательских связей нет" in run("/links")
        assert "неизвестно" in run(q,"","/links")
        assert "Предположение — в гараже" in run("Где браслет?","в гараже","да")
        assert "Сохранено" not in run("Машина не заводится.","/facts")
        assert "от пользователя" in run("Где браслет?")
        print("OK — обучение связи вручную, вес, другой объект после перезапуска, отмена и удаление.")

    store=Personal(":memory:")
    s=Session(store)
    ask=s.handle
    def reset():
        ask("/reset")
    a=ask("Велосипед сломан. Хочу починить велосипед в сервисе. Доехать на нём или пойти без него?")
    assert "На ходу ли" in a and "Предположение" not in a
    assert "вести рядом" in ask("нет")
    assert "Предположение — вести рядом" in ask("вести рядом")
    reset()
    assert "На ходу ли" in ask("Сломан только звонок. Надо отремонтировать самокат в мастерской. На нём или пешком?")
    assert "Предположение — на самокате" in ask("да")
    reset()
    assert "На ходу ли" in ask("Надо покрасить машину в сервисе. На машине или пешком?")
    ask("/cancel")
    assert "Фактов нет" in ask("/facts")
    assert "Предположение — вызвать эвакуатор" in ask("Машина не заводится. Мне нужно отремонтировать машину в сервисе. На ней или вызвать эвакуатор?")
    reset()
    assert "Предположение — нести" in ask("Колесо спущено. Нужно починить велосипед в мастерской. Вести рядом или нести?")
    reset()
    assert "Предположение — вызвать мастера" in ask("Машина не на ходу. Хочу её починить. Вызвать мастера или ехать на машине?")
    assert "Предположение — вызвать мастера" not in ask("Хочу отремонтировать машину в сервисе. На машине или вызвать мастера?")
    reset()
    assert "Предположение — пешком" in ask("Мне надо подстричься в салоне. Пешком или отнести часы?")
    assert "Предположение — пешком" in ask("Мне нужно вымыться в бане. Отвезти сумку или пешком?")
    assert "Предположение — отнести сумку" in ask("Хочу сдать сумку в ателье. Идти без нее или отнести сумку?")
    assert "Предположение" not in ask("Хочу помыться в бане. На автобусе или пешком?")
    assert "Предположение — пешком" in ask("пешком")
    assert "Пользовательских связей нет" in ask("/links")
    assert "Предположение" not in ask("Не хочу сдать сумку в ателье. Нести или идти без неё?")
    reset()
    assert "Сохранено" not in ask("Хочу отремонтировать скейт в сервисе. Нести или идти без него?")
    assert "да/нет" in ask("транспорт")
    assert "от пользователя" in ask("да")
    assert "Предположение — нести" in ask("Нужно покрасить скейт в сервисе. Нести или идти без него?")
    ask("/undo")
    a=ask("Нужно отнести часы. Хочу отремонтировать часы в сервисе. Переслать часы или пешком?")
    assert "перемещает" in a
    assert "да/нет" in ask("переслать")
    assert "Предположение — переслать часы" in ask("да")
    ask("/undo")
    assert "умеет" in ask("Нужно разрезать картон. Линейка или рулетка?")
    assert "да/нет" in ask("линейка")
    assert "от пользователя" in ask("да")
    ask("/undo")
    assert "Пользовательских связей нет" in ask("/links")
    store.db.close()
    print("OK — состояние, выбор доставки, возвратные цели, пропуск предмета и все пять типов связей.")

if __name__=="__main__":
    tests()
