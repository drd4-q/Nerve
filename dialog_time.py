"""Calendar and wall clock for one dialog. Unspecified fields stay empty."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import os
import re

# Read once for the whole process, even across a midnight or a /reset.
TODAY = (date.fromisoformat(os.environ["NERVE_DATE"]) if os.environ.get("NERVE_DATE")
         else datetime.now(ZoneInfo("Asia/Almaty")).date())
DAYS = dict(позавчера=-2,вчера=-1,сегодня=0,завтра=1,послезавтра=2)
WEEK = "понедельник вторник среду четверг пятницу субботу воскресенье".split()
MONTH = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
PARTS = {"утром":"утро","днём":"день","днем":"день","вечером":"вечер","ночью":"ночь"}
GEN = {"утра":"утро","дня":"день","вечера":"вечер","ночи":"ночь"}
HOURS = "ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать двадцать".split()
NUM = {v:i for i,v in enumerate(HOURS)}
NUM.update({"час":1,"двадцать один":21,"двадцать два":22,"двадцать три":23})

class IncompleteCard(ValueError):
    """The proposed reading is not safe to commit or ask."""


class AmbiguousHour(IncompleteCard):
    def __init__(self,phrase,hour):
        self.phrase,self.hour = phrase,hour%12
        super().__init__(f"Уточните «{phrase}». Вы имеете в виду {self.hour:02d}:00 или {self.hour+12:02d}:00?")

    def clarify(self,source,reply):
        choice = reply.lower().strip(" .?!")
        part = PARTS.get(choice) or GEN.get(choice)
        if part is None:
            explicit = CLOCK.fullmatch(choice if choice.startswith(("в ","во ")) else "в "+choice)
            if explicit and explicit["part"]:
                n = explicit["hour"]
                if (int(n) if n.isdigit() else NUM[n])%12 == self.hour:
                    part = GEN[explicit["part"]]
        for h in (self.hour,self.hour+12):
            if part==part_at(h) or re.fullmatch(rf"(?:в )?{h:02d}:00",choice) or (h>12 and choice==str(h)):
                return source.replace(self.phrase,f"в {h:02d}:00",1)
        return None


def part_at(h):
    return "ночь" if h<6 else "утро" if h<12 else "день" if h<18 else "вечер"


@dataclass(frozen=True)
class Moment:
    day: str = "-"
    part: str = "-"
    clock: str = "-"

    def token(self):
        return f"@{self.day}/{self.part}/{self.clock}"

    def fields(self):
        return {k:v for k,v in (("date",self.day),("part",self.part),("clock",self.clock)) if v!="-"}


def from_token(token):
    if token[1:].isdigit():
        h,m = divmod(int(token[1:]),60)
        return Moment("-",part_at(h),f"{h:02d}:{m:02d}")
    parts = token[1:].split("/")
    if len(parts)!=3:
        raise IncompleteCard("Проверьте запись времени.")
    return Moment(*parts)


def alternatives(words):
    return "|".join(sorted(words,key=len,reverse=True))


CALENDAR = re.compile(
    rf"\b(?:(?:в|во)\s+)?(?P<relative>{alternatives(DAYS)})\b"
    rf"|\b(?:в|во|на)\s+(?:(?P<shift>прошлую|прошлый|следующий|следующую|следующее|прошлое|этот|эту|это)\s+)?(?P<weekday>{alternatives(WEEK)})\b"
    rf"|\b(?:в\s+)?(?:(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})|(?P<num>\d{{1,2}}[./]\d{{1,2}}[./]\d{{4}})|"
    rf"(?P<day>\d{{1,2}})\s+(?P<month>{alternatives(MONTH)})(?:\s+(?P<year>\d{{4}})(?:\s+(?:года|г))?)?)\b",re.I)
PART = re.compile(rf"\b({alternatives(PARTS)})\b",re.I)
CLOCK = re.compile(
    rf"\b(?:(?:в|во)\s+|(?=\d{{1,2}}:\d{{2}}\b))(?P<hour>\d{{1,2}}|{alternatives(NUM)})\b"
    rf"(?::(?P<minute>\d{{2}})\b)?(?:\s+час(?:а|ов)?\b)?(?:\s+(?P<part>{alternatives(GEN)})\b)?",re.I)


def calendar_day(match, text, morph, today):
    info={k:v.lower() if v else None for k,v in match.groupdict().items()}
    try:
        if info["relative"]:
            return today+timedelta(days=DAYS[info["relative"]])
        if info["weekday"]:
            delta = WEEK.index(info["weekday"])-today.weekday()
            shift = info["shift"]
            if shift:
                delta += -7 if shift.startswith("прошл") else 7 if shift.startswith("след") else 0
            elif morph:
                tenses={p.tag.tense for w in re.findall(r"[а-яё]+",text.lower())
                        for p in morph.parse(w)[:1] if p.tag.POS=="VERB"}
                # Only the past tense looks back. Present ("идёт в пятницу"),
                # future and verbless phrases mean the upcoming day.
                if tenses=={"past"}:
                    if delta>0:
                        delta -= 7
                elif delta<0:
                    delta += 7
            return today+timedelta(days=delta)
        if info["iso"]:
            return date.fromisoformat(info["iso"])
        if info["num"]:
            d,m,y = map(int,re.split(r"[./]",info["num"]))
            return date(y,m,d)
        return date(int(info["year"] or today.year),MONTH.index(info["month"])+1,int(info["day"]))
    except (ValueError,OverflowError) as error:
        raise IncompleteCard(f"Проверьте дату «{match[0]}».") from error


def extract(text,morph,today=TODAY,*,require_exact=False):
    """Consume complete spans. Never use a default day or clock for a bare fact."""
    clean = text
    def take(pattern):
        nonlocal clean
        hits = list(pattern.finditer(clean))
        if not hits:
            return None
        if len(hits)>1:
            raise IncompleteCard("Несколько указаний времени. Разделите события.")
        m = hits[0]
        clean = clean[:m.start()]+" "*(m.end()-m.start())+clean[m.end():]
        return m

    dm = take(CALENDAR)
    pm = take(PART)
    cm = take(CLOCK)
    if not (dm or pm or cm):
        return text,None
    day = calendar_day(dm,text,morph,today).isoformat() if dm else "-"
    part = PARTS[pm[1].lower()] if pm else "-"
    clock = "-"
    if cm:
        word = cm["hour"].lower()
        hour = int(word) if word.isdigit() else NUM[word]
        minute = int(cm["minute"] or 0)
        if hour>23 or minute>=60 or text[cm.end():].startswith(":"):
            raise IncompleteCard(f"Некорректное время «{cm[0]}».")
        if cm["part"]:
            p = GEN[cm["part"].lower()]
            if part not in ("-",p):
                raise IncompleteCard("Указаны разные части дня.")
            part = p
        if 1<=hour<=12:
            if part!="-" and (not cm["minute"] or cm["part"]):
                hour = hour%12 + (12 if part in ("день","вечер") else 0)
            elif part=="-" and not cm["minute"]:
                if require_exact:
                    raise AmbiguousHour(cm[0],hour)
                clock = f"~{hour:02d}"
        if clock=="-":
            if part not in ("-",part_at(hour)):
                raise IncompleteCard("Час и часть дня не согласуются. Укажите время в формате ЧЧ:ММ.")
            part = part_at(hour)
            clock = f"{hour:02d}:{minute:02d}"
    clean = re.sub(r"\s+([.?!,])",r"\1"," ".join(clean.split())).strip(" ,")
    if not re.search(r"\w",clean):
        raise IncompleteCard("Указано время, пропущено событие.")
    return clean,Moment(day,part,clock)


def stamp(lines,moment):
    if not moment:
        return lines
    if any(re.search(r"(?:^|\s)@",line) for line in lines):
        raise IncompleteCard("Проверьте, к какому событию относится время.")
    return [line[:2]+moment.token()+" "+line[2:] for line in lines]


def segments(text):
    # An independent time on the right breaks the shared scope.
    for m in re.finditer(r",\s*(?:а|и|но)\s+|\s+и\s+",text,re.I):
        left,right=text[:m.start()],text[m.end():]
        if (any(p.search(right) for p in (CALENDAR,PART,CLOCK)) and
                ("," in m[0] or any(p.search(left) for p in (CALENDAR,PART,CLOCK)))):
            return [left]+segments(right)
    return [text]


def verify_time(text,lines,morph):
    if not text:
        return text
    from dialog_conditions import split_condition
    rule = split_condition(text)
    if rule:
        # A and B are checked independently, even for B-first wording.
        if len(lines)!=1 or lines[0].count(" > ")!=1:
            raise IncompleteCard("Нужны обе части правила.")
        blocks = lines[0][5:].split(" > ")
        sides = [verify_time(side,["+ "+x for x in block.split(" & ")],morph)
                 for side,block in zip(rule,blocks)]
        return "Если "+sides[0]+", то "+sides[1]
    clauses = [extract(t,morph) for t in segments(text)]
    expected = [m for _,m in clauses]
    actual = [next((from_token(w) for w in line.split() if w.startswith("@")),None) for line in lines]
    if len(expected)==1 and len(actual)>1:
        # A conjunction may qualify only one premise. Check each position
        # before considering a single shared qualifier on a distributed list.
        items = re.split(r",?\s+и\s+",text,flags=re.I)
        if len(items)==len(actual) and len(set(actual))>1:
            clauses = [extract(t,morph) for t in items]
            expected = [m for _,m in clauses]
        else:
            expected *= len(actual)
    if (any(expected) or any(actual)) and expected!=actual:
        raise IncompleteCard(f"Потеряно или изменено время «{text.lower()}».")
    return " и ".join(t for t,_ in clauses)
