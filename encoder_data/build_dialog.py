"""Reproducible Card-first corpus. Uses only the lexical frames in this folder."""
import json
import random
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import pymorphy3

HERE = Path(__file__).resolve().parent
BASE = Path.home()/"ds"/"pointer"
OUT = BASE/"dialog4000"
M = pymorphy3.MorphAnalyzer()
R = random.Random(40913)
FRAMES = defaultdict(list)
for raw in (HERE/"frames.txt").read_text().splitlines():
    if raw.startswith("["):
        group = raw.strip("[]")
    elif raw and not raw.startswith("#"):
        FRAMES[group].append(raw.split())

NAMES = (
    ("Артём Тимур Григорий Филипп Вадим Герман Аркадий Никита Василий Руслан "
     "Данил Борис Родион Пётр Юрий Захар Станислав Оскар Роман Михаил Илья Семён "
     "Александр Фёдор Макар Яков Виталий Евгений Денис Леонид Валерий Степан",
     "Лилия Лариса Надежда Маргарита Вероника Алла Наталья Вера Полина Тамара "
     "Юлия Софья Ирина Людмила Дарья Оксана Галина Кира Антонина Элина Инна "
     "Олеся Виктория Анна Жанна Елена Диана Екатерина Мария Ксения Ульяна Лидия"),
    ("Глеб Павел Сергей Игнат Константин Максим Олег Георгий",
     "Люба Ангелина Евгения Влада Валентина Раиса Лиза Карина"))
ROOM = "офис мастерскую павильон склад архив клуб цех студию зал ангар аудиторию лабораторию библиотеку школу театр музей".split()
ORIGIN = "офиса мастерской павильона склада архива клуба цеха студии зала ангара аудитории лаборатории библиотеки школы театра музея".split()
OUTSIDE = "площадь станцию пристань выставку стройку ярмарку базу платформу".split()
OFF = "площади станции пристани выставки стройки ярмарки базы платформы".split()
TOWARD = "мосту памятнику киоску фонтану парку маяку рынку причалу подъезду стадиону".split()
ADVERBS = "сразу наконец снова опять тоже потом затем позже вскоре".split()
CLOCKS = ["утром","днём","вечером","ночью","вчера","сегодня"]
PREPS = {"в":"accs","на":"accs","к":"datv","из":"gent","с":"gent","от":"gent"}
GENDER = ("masc","femn")


@lru_cache(None)
def parse(token):
    return M.parse(token.lower())


def noun(word, case):
    forms = [p for p in parse(word) if p.is_known and p.tag.POS=="NOUN" and
             p.tag.case==case and "Abbr" not in p.tag and "Name" not in p.tag]
    if not forms:
        raise ValueError((word,case))
    return max(forms,key=lambda p:(p.tag.animacy=="inan",p.score)).normal_form


def inflect(word, pos, tags):
    for p in parse(word):
        if p.tag.POS==pos and p.is_known and ("Name" in p.tag if pos=="NOUN" else True):
            v = p.inflect(set(tags))
            if v and p.normal_form==word.lower():
                return v.word.capitalize() if pos=="NOUN" else v.word
    raise ValueError((word,tags))


def surface_prep(prep, word):
    # Russian с + consonant clusters ст-, ск-, сп- etc.
    if prep=="с" and word.startswith(("ст","ск","сп","сл","сн","зд","зв")):
        return "со"
    return prep


def event(group,frame,held):
    pick = R.choice
    g = R.randrange(2)
    actor = pick(NAMES[held][g].split())
    person = pick([x for x in NAMES[held][R.randrange(2)].split() if x!=actor])
    pred = inflect(frame[0],"INFN",["past","sing",GENDER[g]])
    # Each tuple in a phrase is (role, surface). Indices are assigned after
    # permutation, never found afterwards by edit distance or first match.
    blocks = {"s":[("s",actor)],"v":[("v",pred)]}
    extra = {}
    mode = "question" if R.random()<.42 else "statement"
    ask = mode=="question" and R.random()<.58
    neg = R.random()<.19 and group!="objects"
    pron = R.random()<.28
    subject = pick((("он","я","ты"),("она","я","ты"))[g]) if pron else actor
    blocks["s"] = [("s",subject)]
    value = ""
    def arg(role,word,case,prep="",name=None):
        extra["participant"] = {"role":role,"object":name or noun(word,case)}
        blocks["a"] = ([("prep",surface_prep(prep,word))] if prep else [])+[("arg",word)]
    if group in ("tool","recipient","carry","source","objects"):
        value = noun(frame[-1] if group=="objects" else frame[1],"accs")
        blocks["o"] = [("o",frame[-1] if group=="objects" else frame[1])]
    if group=="tool":
        arg("ablt",frame[2],"ablt")
    elif group=="recipient":
        arg("datv",inflect(person,"NOUN",["datv"]),"datv",name=person.lower())
    elif group=="meeting":
        value = person.lower()
        blocks["o"] = [("o",inflect(person,"NOUN",["accs"]))]
    elif group=="objects":
        blocks["o"].insert(0,("adj",frame[1]))
    elif group=="place":
        prep = frame[1]
        case = {"в":"loct","во":"loct","на":"loct","у":"gent","за":"ablt","под":"ablt"}[prep]
        extra["place"] = {"relation":"в" if prep=="во" else prep,"object":noun(frame[2],case)}
        blocks["a"] = [("prep",prep),("site",frame[2])]
    else:
        if group=="source" and frame[0] in ("получить","взять","выслать","отправить","переслать"):
            prep,items = "из","архива офиса банка отдела института магазина салона".split()
        elif group=="source":
            prep,items = pick([("из",ORIGIN),("с",OFF)])
        elif group=="carry" and frame[0] in ("послать","направить","отправить","переслать","перенаправить"):
            prep,items = "в","редакцию институт архив офис отдел школу агентство".split()
        elif group=="motion" and frame[0] in ("подбежать","подойти","прибежать","поспешить","направиться","пойти","побежать"):
            prep,items = "к",TOWARD
        elif group=="motion" and frame[0] in ("зайти","заглянуть","войти","пробраться","забежать"):
            prep,items = "в",ROOM
        else:
            prep,items = pick([("в",ROOM),("на",OUTSIDE)])
        word = pick(items)
        if group=="motion":
            value = noun(word,PREPS[prep])
            blocks["o"] = [("prep",prep),("o",word)]
            extra["governed"] = prep
        else:
            arg(prep+("/gent" if group=="source" else "/acc"),word,PREPS[prep],prep)
    if ask:
        options = ["s"]
        if "o" in blocks and group not in ("motion","objects"):
            options.append("o")
        if group in ("tool","recipient","carry","source","motion","place"):
            options.extend(["query","query"])
        role = pick(options)
        if role=="s":
            subject = "кто"
            blocks["s"] = [("s",subject)]
            blocks["v"] = [("v",inflect(frame[0],"INFN",["past","sing","masc"]))]
        elif role=="query":
            question = {"motion":"куда","carry":"куда","source":"откуда",
                        "tool":"чем","recipient":"кому","place":"где"}[group]
            if group=="motion":
                value=""
                del blocks["o"]
            else:
                del blocks["a"]
            extra={"query":question}
            blocks["q"]=[("query",question)]
        else:
            value = "кого" if group=="meeting" else "что"
            blocks["o"] = [("o",value)]
    if neg:
        blocks["v"].insert(0,("neg","не"))
    if R.random()<.39:
        adverb=pick("снова опять тоже".split() if neg else ADVERBS)
        if not neg and R.random()<.45 and group not in ("motion","meeting"):
            adverb=pick("аккуратно осторожно быстро медленно".split()) if group in ("tool","objects") else pick(ADVERBS)
        blocks["adv"]=[("adv",adverb)]
    stamp = -1
    if R.random()<.68 and ("adv" not in blocks or adverb not in ("потом","затем","вскоре","позже","сразу","наконец")):
        if R.random()<.42:
            h,m = R.randint(6,23),5*R.randrange(12)
            stamp = 60*h+m
            blocks["t"] = [("at","в"),("time",f"{h:02}:{m:02}")]
            extra["clock"] = blocks["t"][1][1]
        else:
            w = pick(CLOCKS)
            blocks["t"] = [("time",w)]
            extra["relative"] = w
    # Keep noun phrases and coordinated negation intact.
    if ask:
        order = {"s":pick(["svoa","svao"]),"o":pick(["osva","ovsa"]),
                 "query":pick(["qsvo","qvso","qsov"])}[role]
    elif mode=="question" and "adv" not in blocks and R.random()<.43:
        order = pick(["vlsoa","vlsao"])
        blocks["l"]=[("particle","ли")]
    elif subject in ("он","она","я","ты"):
        order = pick(["svoa","svao","svoa","osva","asvo"])
    else:
        order = pick(["svoa","svao","svoa","asvo","osva","svoa"])
    if "adv" in blocks:
        if ask and role=="query":
            order="qsvo"
        elif ask and role=="o":
            order="osva"
        elif not ask:
            order=pick(["svoa","svao"])
    seq = [k for k in order if k in blocks]
    if "adv" in blocks:
        i=seq.index("v")
        if "l" in blocks:
            i=seq.index("s")+1
        seq.insert(i,"adv")
    if "t" in blocks:
        choices = [1,len(seq)] if ask else [0,0,len(seq)]
        if not ask and "adv" not in blocks and seq[0]=="s":
            choices.append(1)
        seq.insert(pick(choices),"t")
    pairs = [pair for k in seq for pair in blocks[k]]
    labels = [k for k,w in pairs]
    offsets = {k:i for i,k in enumerate(labels,2)}
    words = [w for k,w in pairs]
    words[0]=words[0][0].upper()+words[0][1:]
    text = " ".join(words)+("?" if mode=="question" else ".")
    pred = blocks["v"][-1][1]
    empty = dict(kind="PROPERTY",subject="",action="",value="",neg=False)
    claim = dict(kind="RELATION" if value else "PROPERTY",subject=subject.lower(),
                 action=pred if value else "",value=value or pred,neg=neg)
    card = dict(claim=claim,premise=empty,source="FACT",speaker="",time=stamp,ref=0,missing=0)
    ptr = [offsets["s"],offsets["v"] if value else 0,offsets.get("o",offsets["v"]),0,0,0,0]
    rest = [w for k,w in pairs if k in ("adj","adv")]
    if rest:
        extra["residual"]=rest
    return dict(text=text,group=group,mode=mode,previous="",typo=False,refs=[],
                cards=[card],_ptr=[ptr],annotations=extra,positions=offsets)


def save(path,rows):
    path.write_text("".join(json.dumps(r,ensure_ascii=False,separators=(",",":"))+"\n" for r in rows))


def main():
    OUT.mkdir(exist_ok=True)
    from verify_dialog import validate, key, prior_texts
    seen = prior_texts()
    patterns=Counter()
    for held,count in [(0,450),(1,50)]:
        rows=[]
        for group,frames in FRAMES.items():
            pool = frames[-4:] if held else frames[:-4]
            accepted=0
            for attempt in range(20000):
                row=event(group,pool[attempt%len(pool)],held)
                text=key(row["text"])
                shape=(group,tuple(row["positions"]),row["cards"][0]["claim"]["action"] or
                       row["cards"][0]["claim"]["value"],row["mode"])
                if text in seen or patterns[shape]>=6:
                    continue
                row["id"]=f"dlg4-{held}-{group}-{accepted+1:03}"
                try:
                    validate(row)
                except Exception:
                    print(row)
                    raise
                rows.append(row)
                seen.add(text)
                patterns[shape]+=1
                accepted+=1
                if accepted==count:
                    break
            assert accepted==count,(group,accepted)
        R.shuffle(rows)
        save(OUT/("reserve.jsonl" if held else "train_mimo.jsonl"),rows)


if __name__=="__main__":
    main()
