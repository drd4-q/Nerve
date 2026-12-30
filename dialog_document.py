"""Ordered text import. File contents never enter the command interpreter."""
from collections import Counter
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
import re
import time
import unicodedata

END = re.compile(r'[.!?…]+[»”")\]]*(?=\s|$)|\n[ \t]*\n+')
ABBR = re.compile(r'(?:\b(?:ул|стр|им|пер|рис|см|гл|обл|пос|тел|напр|проф|руб|т\.\s*[пе])|\b(?-i:[А-ЯЁ])|\bт(?=\.))\.$',re.I)

def sentences(text):
    start = 0
    for m in END.finditer(text):
        if m[0]==".":
            tail=text[max(start,m.start()-14):m.end()]
            if ABBR.search(tail) or (re.search(r'\bг\.$',tail) and not re.search(r'\d\s+г\.$',tail)):
                continue
        chunk=text[start:m.end()].strip()
        if chunk:
            yield chunk
        start=m.end()
    if text[start:].strip():
        yield text[start:].strip()

@dataclass(frozen=True)
class Source:
    file: str
    number: int
    text: str

    def cite(self):
        # Keep the verbatim source in memory, never replay terminal controls.
        shown="".join(ch if unicodedata.category(ch)!="Cc" else " " for ch in self.text)
        return f"{self.file}, предложение №{self.number} — {shown}"

@dataclass
class Report:
    path: str
    capacity: int
    accepted: int = 0
    cards: int = 0
    skipped: list = field(default_factory=list)
    seconds: float = 0

    def summary(self):
        total=self.accepted+len(self.skipped)
        print(f"Предложений {total}, принято {self.accepted}, отклонено {len(self.skipped)}. "
              f"Добавлено записей в память {self.cards}. Лимит {self.capacity}.")
        for reason,n in Counter(why for _,why,_ in self.skipped).most_common():
            print(f"{reason} — {n}")
        if self.skipped:
            print("Подробности — /skipped.")
        if total:
            print(f"{self.seconds:.2f} с, {1000*self.seconds/total:.1f} мс на предложение.")

def process(session,text):
    if not text or text[0] in "/+!?=" or any(unicodedata.category(c)=='Cc' for c in text):
        return "Служебная строка", ""
    if "?" in text:
        return "Вопрос", ""
    if len(text.encode())>=2047:
        return "Слишком длинная фраза", ""
    session.rejected=None
    with redirect_stdout(StringIO()) as buf:
        session.phrase(text, importing=True)
        d=session.draft
        if session.choices or (d and d.joint):
            return "Несколько разборов",buf.getvalue()
        if d and not d.blocked and d.lines:
            if not all(cmd.startswith("+ ") for cmd in d.lines):
                return "Вопрос",buf.getvalue()
            session.confirm()
            if session.last is d and d.applied:
                return "", ""
        out="\n".join(x for x in buf.getvalue().splitlines()
                      if not x.startswith("Подтвердить?")).strip()
        if "Память заполнена" in out:
            return "Память заполнена",out
        if session.backend.waiting or session.clarifying or session.resolving:
            return "Неясная ссылка",out
        rejected=session.rejected or session.draft
        if rejected and rejected.failure:
            return ("Неясное время" if rejected.ambiguous else "Не прошла проверку"),str(rejected.failure)
        return "Нет однозначной карточки",out

def load(session,name):
    try:
        path=Path(name).expanduser()
    except RuntimeError as error:
        print("Не удалось определить путь.",error)
        return
    if not name or not path.is_file():
        print("Укажите файл UTF-8 командой /load путь.")
        return
    start=time.perf_counter()
    try:
        text=path.read_text(encoding="utf-8-sig")
    except (OSError,UnicodeError) as error:
        print("Не удалось прочитать файл UTF-8.",error)
        return
    if not text.strip():
        print("В файле нет предложений.")
        return
    b=session.backend
    count,limit=map(int,b.send("/document")[0].split())
    b.document=True
    report=session.report=Report(str(path),limit)
    for i,original in enumerate(sentences(text),1):
        src=Source(str(path),i,original)
        phrase=" ".join(original.split())
        if count>=limit:
            reason,detail="Память заполнена",""
        else:
            reason,detail=process(session,phrase)
        if reason:
            report.skipped.append((src,reason,detail.strip()))
            if session.draft or session.resolving or session.clarifying or b.waiting or session.choices:
                with redirect_stdout(StringIO()):
                    session.cancel()
            session.rejected=None
            session.mark_gap(phrase)
            continue
        # A compound rule may allocate additional premise IDs in C.
        last=session.last.applied[-1][0]
        for idx in range(count+1,last+1):
            b.sources[idx]=src
        report.accepted+=1
        report.cards+=last-count
        count=last
    report.seconds=time.perf_counter()-start
    report.summary()
