"""Question continuations, review, scoped preference and durable feedback."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import signal
import subprocess
import sys

from cli import Session
from personal import Personal, key, MIN_WEIGHT

def check():
    store=Personal(":memory:")
    s=Session(store)
    ask=s.handle
    question="мне нужно разрезать бумагу на квадратики чем мне лучше это сделать?"
    a=ask(question)
    assert "ножницы" in a and "нож," in a and "секатор" not in a and "?" in a
    assert "Например" in ask("")
    assert "ножницы, нож" in ask("ножницы и нож")
    assert "Не знаю" in ask("побыстрее")
    assert "Предположение — ножницы" in ask("ровные квадратики")
    assert not store.items()
    a=ask("Нужно разрезать ткань на ровные полоски. Нож или ножницы?")
    assert "подходят" in a and "?" in a
    assert "подходят" in ask("Ножницы и нож")
    assert "Предположение — нож" in ask("нож")
    assert "Предположение — ножницы" in ask("Чем разрезать бумагу, ножницами или кочергой?")
    assert "про второй не знаю" in ask("Хочу подмести песок. Веник или кубик?")
    assert "про первый не знаю" in ask("Чем вскипятить воду, часами или чайником?")
    assert "про второй не знаю" in ask("Чем осветить прихожую, лампой или пустотой?")
    assert "Предположение — дрель" in ask("Мне нужно просверлить доску. Дрель или утюг?")
    assert not store.items()
    a=ask("Нужно заштопать карман. Игла или кирпич?")
    assert "Например" in a and "да/нет" not in a
    assert "Например" in ask("")
    phrase="игла это инструмент, ей можно прошить"
    a=ask(phrase)
    assert "да/нет" in a and "инструмент" in a and "прошить" in a
    assert "да/нет" in ask("") and not store.items()
    assert "Ничего не записано" in ask("нет") and not store.items()
    ask(phrase)
    assert "Предположение — игла" in ask("да")
    assert len(store.items())==3
    assert "как класс" in ask("кирпич это игла")
    assert "как класс" in ask("валенок это молоток")
    assert len(store.items())==3
    ask("/undo")
    assert not store.items()
    assert "да/нет" in ask("Кирпич — предмет")
    ask("да")
    assert len(store.items())==1
    ask("/undo")
    ask("Нужно разрезать бумагу. Ножницы или ведро?")
    proof=s.proof
    assert len(proof)==2
    ask("/yes")
    assert all(store.changes()[key(e)]>e.weight for e in proof)
    assert "Нет цепочки" in ask("/yes")
    ask("Нужно разрезать бумагу. Ножницы или ведро?")
    before=store.changes()
    ask("/no")
    assert "Какая связь" in ask("") and "Какая связь" in ask("99")
    ask("/cancel")
    assert store.changes()==before
    ask("Нужно разрезать бумагу. Ножницы или ведро?")
    ask("/no")
    ask("2")
    assert store.changes()[key(proof[0])]==before[key(proof[0])]
    assert store.changes()[key(proof[1])]<MIN_WEIGHT
    assert "слабая" in ask("/links")
    assert "Предположение — ножницы" not in ask(question)
    store.db.close()
    print("OK — выбор, уточнение, подтверждение, классы и изменение весов.")

def processes():
    app=[sys.executable,"-B","-u",str(Path(__file__).with_name("cli.py"))]
    with TemporaryDirectory() as d:
        env=dict(os.environ,NERVE_BRAIN_DB=str(Path(d)/"graph.db"))
        def run(*lines):
            return subprocess.run(app,env=env,text=True,input="\n".join(lines)+"\n",
                                  capture_output=True,check=True,timeout=15).stdout
        q="Чем писать, дрелью или ручкой?"
        assert "Предположение — дрель" in run("Чтобы писать, нужно сверлить.","да",q)
        assert "Какая связь" in run(q,"/no")
        assert "Предположение — дрель" in run(q)
        assert "слабая" in run(q,"/no","1")
        assert "Предположение — ручка" in run(q)
        assert "слабая" in run("/links") and "дрель" not in run("/links")
        with subprocess.Popen(app,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,text=True) as proc:
            proc.stdin.write("Бусина это предмет\n")
            proc.stdin.flush()
            assert "да/нет" in proc.stdout.readline()
            proc.send_signal(signal.SIGINT)
            proc.wait(timeout=5)
            assert proc.returncode==0 and proc.stderr.read()==""
        assert "бусина" not in run("/links")
    print("OK — /no, новый процесс, исправленный ответ, Ctrl+C без записи.")
if __name__=="__main__":
    check()
    processes()
