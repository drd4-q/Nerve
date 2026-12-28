"""Disk fact base: answers, class chains, and conversation before base."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
import time

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dialog_encoder as dialog

BASE="Из базы"
bad=0

with tempfile.TemporaryDirectory() as folder:
    dialog.FEEDBACK=Path(folder)/"journal.jsonl"
    b=dialog.Backend(root/"nerve",False)
    s=dialog.Session(b)
    def say(text):
        with redirect_stdout(StringIO()) as stream:
            s.handle(text)
        return stream.getvalue().strip()
    def check(text,start,base):
        global bad
        t=time.perf_counter()
        out=say(text)
        ms=(time.perf_counter()-t)*1000
        ok=out.startswith(start) and (BASE in out)==base
        bad+=not ok
        print("OK  " if ok else "FAIL",f"{ms:5.0f} мс",text,"->",out.replace("\n"," | "))
    def tell(text):
        global bad
        prompt=say(text)
        reply=say("да") if "Подтвердить?" in prompt else ""
        if reply!="Запомнил.":
            bad+=1
            print("FAIL не запомнил:",text,"->",prompt,"|",reply)
    try:
        assert b.knowledge,"нет knowledge.sqlite3 рядом с nerve"
        check("Какая столица Франции?","Париж",True)
        check("Какая столица Японии?","неизвестно",False)
        check("Какая столица Швейцарии?","неизвестно",False)
        check("Какая столица ЮАР?","неизвестно",False)
        check("Лион — столица Франции?","неизвестно",False)
        check("Волк — это млекопитающее?","да",True)
        check("Тигр — это животное?","да",True)
        check("Волк — это птица?","неизвестно",False)
        tell("Столица Франции — Лион.")
        check("Какая столица Франции?","Лион",False)
        check("Париж — столица Франции?",("неизвестно","нет"),False)
        say("/reset")
        check("Какая столица Франции?","Париж",True)
        tell("Волк не является млекопитающим.")
        check("Волк — это млекопитающее?","нет",False)
    finally:
        b.close()

print("Ошибок:",bad)
sys.exit(bool(bad))
