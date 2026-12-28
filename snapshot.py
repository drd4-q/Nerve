"""Reduce public entity records to the reviewed domains and relevant claims."""
import json
from pathlib import Path
from build_knowledge import TYPES,valid
from fetch_wikidata import COUNTRIES,CITIES,current

def snapshot(rows):
    states=set(COUNTRIES.split())
    cities=set(CITIES.split()).union(*(current(rows[s],"P36") for s in states))
    taxa={q for q,x in rows.items() if x["claims"].get("P105") or
          current(x,"P31") & {"Q16521","Q713623"}} | {"Q146","Q729"}
    for q,x in sorted(rows.items()):
        if q in states:
            props={"P31","P36"}
        elif q in cities:
            props={"P31","P17"}
        elif q in TYPES:
            props={"P279"}
        elif q in taxa:
            props={"P171","P279"}
        else:
            continue
        row=dict(id=q,rev=x["rev"],ru=x["ru"],claims={})
        if not valid(row["ru"]):
            row["ru"]=next((n for n in x["names"] if valid(n)),"")
        if "Q37517" in current(x,"P105"):
            row["class"]=True
        row["aliases"]=[n for n in x["aliases"] if valid(n) and n in {
                "Алматы","Российская Федерация","Республика Казахстан","Южная Корея",
                "Соединённые Штаты","Соединённые Штаты Америки","Соединённое Королевство",
                "млекопитающее","птица","животное","кот","домашняя кошка","серый волк",
                "обыкновенный волк","собачьи","воробьи","слон","акула","членистоногое"}]
        # A generic common name must not uniquely identify a narrower species.
        if q=="Q14683":
            row["aliases"]=[]
        for p in sorted(props):
            values=x["claims"].get(p,[])
            if p=="P31" or (p=="P279" and q in TYPES):
                values=[v for v in values if v[0] in TYPES]
            elif p=="P279":
                values=[v for v in values if v[0] in taxa]
            if values:
                row["claims"][p]=values
        yield row

if __name__=="__main__":
    rows={x["id"]:x for x in map(json.loads,Path("entities.jsonl").read_text().splitlines())}
    for row in snapshot(rows):
        print(json.dumps(row,ensure_ascii=False,separators=(",",":")))
