"""Public terminal behavior and cancellation across Python and C prompts."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as dialog

with tempfile.TemporaryDirectory() as folder:
    dialog.FEEDBACK=Path(folder)/"journal.jsonl"
    env=dict(os.environ,NERVE_FEEDBACK=str(dialog.FEEDBACK))
    def terminal(lines):
        return subprocess.check_output([root/"nerve","dialog"],input="\n".join(lines)+"\n",
                                       text=True,cwd=root,env=env,timeout=60)
    out=terminal(["ты кто","Что мне делать?","Придумай историю","фыва фыва",
                  "Как тебя зовут?","Что ты умеешь?","/help","/quit","Как тебя зовут?"])
    assert out.splitlines()[:4]==[dialog.UNSUPPORTED]*4,out
    assert out.count("Меня зовут nerve.")==1 and "факты" in out,out
    assert "карточ" not in out.lower() and "Подтвердить?" not in out,out
    b=dialog.Backend(root/"nerve",False)
    s=dialog.Session(b)
    def say(text):
        with redirect_stdout(StringIO()) as stream:
            more=s.handle(text)
        assert (more is False)==(text=="/quit")
        return stream.getvalue().strip()
    def turn(text):
        prompt=say(text)
        assert "Подтвердить?" in prompt and "карточ" not in prompt.lower(),(text,prompt)
        assert "+ " not in prompt and "? p " not in prompt
        return say("да")
    def start(state):
        say("/reset")
        if state=="name":
            for person in ("Миша","Павел"):
                assert turn(person+" пришёл.")=="Запомнил."
            assert turn("Он пришёл?").startswith("Кто:")
            assert b.waiting
        elif state=="lost":
            say("Кира уснула.")
            say("нет")
            assert turn("Она уснула?").startswith("Кто:")
            assert s.clarifying
        elif state=="time":
            reply=say("Если Нина приехала в семь, то дом открыт.")
            assert "07:00" in reply and "19:00" in reply
        elif state=="group":
            reply=say("Юра и Антон подняли шкаф.")
            assert "вместе" in reply and "+ " not in reply,reply
        else:
            assert "Подтвердить?" in say("Вера спит.")
            if state=="edit":
                assert "+ p Вера" in say("/edit")
                assert "Ошибка формата" in say("+ 2")
    try:
        for state in ("name","lost","time","group","approval","edit"):
            for cmd in ("нет","/cancel","","/quit"):
                start(state)
                before=dict(b.claims)
                say(cmd)
                assert b.claims==before
                if cmd=="/quit":
                    continue
                assert not (b.waiting or s.draft or s.resolving or s.clarifying),(state,cmd)
                assert say("Как тебя зовут?")=="Меня зовут nerve."
                assert turn("Вера спит?")=="неизвестно"
        say("/reset")
        assert say("Где когда?")==dialog.UNSUPPORTED
        assert turn("Ирина читает.")=="Запомнил."
        assert turn("Ирина читает?")=="да"
        assert "Подтвердить?" in say("У Аллы есть ручка.")
        assert "+ h Алла" in say("/edit")
        say("нет")
        assert turn("У Аллы есть ручка?")=="неизвестно"
        assert "карточ" not in say("/help").lower()
        assert not list(Path(folder).iterdir())
    finally:
        b.close()
print("Обычный диалог и /edit, отмена и выход из шести состояний — OK")
