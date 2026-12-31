"""No training. Expected answers stay outside the planner and model."""
import csv
from collections import Counter
from pathlib import Path
import sys
from graph import World,edges,routes
from plan import Planner, Memory, Language
from tools import criteria
from links import split
from suggest import Proposals

def evaluate(folder):
    raw=World(edges())
    visible,_=split(raw.edges)
    full=World(raw.edges+routes()+tuple(criteria()))
    g=World(visible.edges+routes()+tuple(criteria()))
    lang=Language(full.nodes)
    systems={"full":Planner(full,lang),"visible":Planner(g,lang),"assisted":Planner(g,lang,Proposals(visible))}
    with (folder/"situations.tsv").open() as f:
        data=list(csv.DictReader(f,delimiter="\t"))
    assert len(data)==len({r["вопрос"] for r in data})==30
    for name,planner in systems.items():
        answers=[]
        for i,row in enumerate(data,1):
            planner.memory=Memory()
            prediction=planner.ask(row["вопрос"])
            answers.append(prediction)
        stats=Counter()
        report=[]
        with (folder/(name+".tsv")).open("w") as out:
            w=csv.writer(out,delimiter="\t")
            w.writerow(["№","вопрос","эталон","ответ","статус","верно","уверенная ошибка","связь модели"])
            for i,(row,a) in enumerate(zip(data,answers,strict=True),1):
                ok=row["эталон"]==a.value
                error=not ok and a.status=="fact"
                proposal=" ".join(f"{e.head} → {e.rel} → {e.tail}" for e in a.evidence if not e.weight)
                stats[a.status]+=1
                stats["ok"]+=ok
                stats["confident_error"]+=error
                stats["bad_guess"]+=not ok and a.status=="guess"
                stats["model"]+=bool(proposal)
                w.writerow([i,row["вопрос"],row["эталон"],a.value,a.status,int(ok),int(error),proposal])
                report.append(f"### {i}. {row['вопрос']}\n\nЭталон — {row['эталон']}. {'✓' if ok else '✗'}\n\n"+str(a).replace("\n","  \n"))
        print(name,stats)
        (folder/(name+".md")).write_text("\n\n".join(report)+"\n")

if __name__=="__main__":
    evaluate(Path(sys.argv[1]))
