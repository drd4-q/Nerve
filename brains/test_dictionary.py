"""The shipped verb index, role checks, and isolated persistent /no."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess
import sys

from actions import lexicon, load_partners, partners
from cli import Session
from graph import World, Edge, AT, CAN
from personal import Personal, TEXT
from plan import Planner

def dictionary():
    index=partners()
    assert len(lexicon()[1])==24 and len(index)==2*(3140+24)
    assert sum(v is not None for pair,v in index.values())==6280
    for w,(pair,v) in index.items():
        assert w in pair and all(index[x]==(pair,v) for x in pair)
    for a,b in (("разговаривать","разговорить"),("сравнивать","сровнять"),
                ("варить","заварить"),("жарить","поджарить")):
        assert all(w not in index or x not in index[w][0] for w,x in [(a,b),(b,a)])
    # Even a malformed future data file must not create chains via a shared verb.
    for rows in (["читать\tпрочитать\ttran","читать\tпочитать\ttran"],
                 ["читать\tпрочитать\ttran","прочитать\tпочитать\ttran"],
                 ["варить\tзаварить\ttran"]):
        try:
            load_partners(rows,lexicon()[0])
        except ValueError:
            continue
        raise AssertionError(rows)
    print("OK — 3140 отдельных пар и 24 проверенные, пересечения исключены.")

ARTICLE=(
    "Салфеткой протирают экран.",
    "В мастерской зашивают куртку.",
    "В теплице высаживают рассаду.",
    "Ключом открывают замок.",
    "В коридоре разговаривают.",
    "В лаборатории сравнивают образцы.",
    "На сковороде жарят мясо.",
    "В цехе можно закрепить деталь.",
)
Q="Чем протереть экран?"
MATCH=(
    (Q,"салфетка",1,"протирать = протереть"),
    ("Чем протереть экраны?","салфетка",1,"протирать = протереть"),
    ("Где зашить куртку?","в мастерской",2,"зашивать = зашить"),
    ("Где высадить рассаду?","в теплице",3,"высаживать = высадить"),
    ("Чем открыть замок?","ключ",4,"открывать = открыть"),
    ("Мне нужно пожарить мясо. Сковорода или тарелка?","сковорода",7,"жарить = пожарить"),
    ("Где закрепляют деталь?","в цехе",8,"закреплять = закрепить"),
    ("Нужно зашить куртку. В мастерской или в гараже?","мастерская",2,"зашивать = зашить"),
)
REJECT=(
    "Где разговорить?", "Где разговорить гостя?", "Где сровнять образцы?",
    "Чем зашить куртку?", "Где открыть замок?", "Где протереть экран?",
    "Чем протереть салфетку?", "Чем протереть стены?", "Чем протереть грязный экран?",
    "Чем протереть?", "Где высадить?", "Где зашить брюки?",
    "Чем протереть экран и стол?", "Чем не протереть экран?",
    "Мне нужно протереть экран. В салфетке или в шкафу?",
    "Хочу зашить куртку. Мастерской или иглой?",
)
def dialogue(root):
    file=root/"фразы.txt"
    file.write_text(" ".join(ARTICLE),encoding="utf8")
    db=root/"proof.db"
    store=Personal(db)
    s=Session(store)
    ask=s.handle
    out=ask("/learn "+str(file))
    for text in ARTICLE:
        assert text in out,out
        out=ask("да")
    assert len(store.items())==len(ARTICLE)
    for question,expected,n,pair in MATCH:
        out=ask(question)
        assert out.splitlines()[0]=="Предположение — "+expected,(question,out)
        assert f"считаю, что {pair} (из словаря)" in out and len(s.proof)==1,out
        assert f"предложение №{n} — «{ARTICLE[n-1]}»" in out,out
    assert ask("Где сровнять образцы?")=="Сровнять — то же действие, что сравнивать? да/нет"
    assert not s.proof and not store.aspect_decisions()
    ask("нет")
    for question in REJECT:
        out=ask(question)
        assert out.startswith("неизвестно") and not s.aspect and not s.proof,(question,out)
    # Confirm that the dangerous cases were actually populated.
    assert "в коридоре" in ask("Где разговаривают?")
    assert "в лаборатории" in ask("Где сравнивают образцы?")
    print(f"OK — {len(MATCH)} ответов с парой и цитатой, {len(REJECT)} отказов.")
    original=(store.items(),store.changes(),store.citations())
    ask(Q)
    assert "2. считаю" in ask("/no")
    ask("/cancel")
    assert not store.disabled_aspects()
    store.db.close()
    def run(*lines):
        cmd=[sys.executable,"-B",str(Path(__file__).with_name("cli.py"))]
        return subprocess.run(cmd,input="\n".join(lines)+"\n",text=True,capture_output=True,
                check=True,env=dict(os.environ,NERVE_BRAIN_DB=str(db)),timeout=20).stdout
    assert "Отключена только пара" in run(Q,"/no","2")
    assert run(Q).startswith("неизвестно")
    assert "Отключена видовая пара — протирать = протереть" in run("/links")
    assert "салфетка" in run("Чем протирают экран?")
    assert "считаю" not in run("Чем протирают экран?")
    assert "зашивать = зашить" in run("Где зашить куртку?")
    store=Personal(db)
    assert original==(store.items(),store.changes(),store.citations())
    assert store.disabled_aspects()=={("протирать","протереть")}
    other=Session(Personal(":memory:"))
    assert not other.planner.actions.disabled
    other.store.db.close()
    store.db.close()
    print("OK — отмена и отключение пары между процессами, веса и цитаты сохранены.")

def index_roundtrip():
    # Mechanical check of lookup and argument boundaries, not a language benchmark.
    examples=[]
    for word,(pair,kind) in partners().items():
        if not kind:
            continue
        other=pair[1] if word==pair[0] else pair[0]
        arg=" деталь" if kind=="tran" else ""
        examples.append((Edge(word+arg,AT,"цех",.55,TEXT),other+arg,pair))
    # Only one direction in each world, so no literal match can mask a failure.
    for side in (0,1):
        batch=[r for r in examples if r[0].head.split()[0]==r[2][side]]
        assert len(batch)==3140
        acts=Planner(World(e for e,_,_ in batch)).actions
        for e,goal,pair in batch:
            assert acts.matches(goal,{AT})=={e:pair},goal
            assert not acts.find(goal,{CAN})
            assert not acts.find(goal.split()[0]+" пластину",{AT})
        acts.disabled=frozenset(pair for _,_,pair in batch)
        for e,goal,pair in batch:
            assert not acts.find(goal,{AT})
            assert acts.find(e.head,{AT})==(e,)
    print("OK — 6280 направлений, смена роли, объекта, отключение и точное совпадение.")

def evidence():
    def fact(tool,task):
        return Edge(tool,CAN,task,.55,TEXT)
    p=Planner(World((fact("ткань","протереть стекло"),fact("ткань","протирать стекло"),
                     fact("салфетка","протереть зеркало"),fact("тряпка","протирать"),
                     Edge("сравнивать землю",AT,"сад",.55,TEXT))))
    a=p.ask("Чем протереть стекло?")
    assert a.value=="ткань" and a.aspect is None and len(a.evidence)==1,a
    assert not p.actions.matches("протереть",{CAN})
    assert not p.actions.matches("сровнять землю",{AT})
    assert p.ask("Чем протирают зеркало?").aspect==("протирать","протереть")
    p.actions.disabled=frozenset({("протирать","протереть")})
    assert not p.actions.matches("протирать зеркало",{CAN})
    assert p.ask("Чем протереть зеркало?").value=="салфетка"
    assert not p.actions.matches("протереть зеркало",{AT})
    print("OK — прямой факт, обратное направление, разные роли и пропущенное дополнение.")

if __name__=="__main__":
    dictionary()
    index_roundtrip()
    evidence()
    with TemporaryDirectory() as folder:
        dialogue(Path(folder))
