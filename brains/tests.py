"""Deterministic checks. No network, no learning and no encoder."""
import sys
from graph import World, edges, IS, CAN, MOVE, NEED, RELATIONS
from plan import Planner, Memory
from links import split, Ranker
from suggest import Proposals

def test():
    full=World(edges())
    visible,hidden=split(full.edges)
    assert set(visible.edges).isdisjoint(hidden)
    assert set(full.edges)==set(visible.edges).union(hidden)
    assert {e.rel for e in hidden}==set(RELATIONS)
    assert not any(e.weight==0 for e in full.edges)
    assert full.isa("кролик","живое существо") and not full.isa("живое существо","кролик")
    assert "dialog_encoder" not in sys.modules
    # Omitting the target from a source's features must equal removing that edge.
    m=Ranker(full.nodes)
    for e in hidden:
        marked=World(visible.edges+(e,))
        assert m.context(marked,e.head,e).equal(m.context(visible,e.head))
    p=Planner(full)
    assert p.remember("Нож лежит в спальне.")
    assert p.ask("Где нож?").value=="в спальне"
    assert p.ask("Где вчера был нож?").status=="unknown"
    assert not p.remember("Если нож в гараже.")
    assert not p.remember("Нож в гараже?")
    assert not p.remember("Сказали, что нож лежит на кухне.")
    assert p.ask("Где нож?").value=="в спальне"
    assert p.remember("Нож лежит на кухне.")
    assert p.ask("Где нож?").value=="на кухне"
    assert p.remember("Нож не на кухне.")
    assert p.ask("Где нож?").status=="unknown"
    assert Planner(full).ask("Где нож?").status=="guess"
    p.memory=Memory()
    assert p.ask("Хочу распилить доску. Пила или ножовка?").status=="unknown"
    assert p.remember("Пила сломана.")
    a=p.ask("Хочу распилить доску. Пила или ножовка?")
    assert a.value=="ножовка" and a.status=="guess" and "Предположение" in str(a)
    assert [e.rel for e in a.evidence]==[NEED,CAN]
    assert p.remember("Пила работает.")
    assert p.ask("Хочу распилить доску. Ножовка или пила?").status=="unknown"
    assert p.ask("Хочу отремонтировать ноутбук в сервисе. Отнести телефон или пешком?").status=="unknown"
    a=p.ask("Хочу отремонтировать ноутбук в сервисе. Пешком или отнести ноутбук?")
    assert a.value=="отнести ноутбук" and {e.rel for e in a.evidence}=={IS,NEED,MOVE}
    assert p.remember("Ноутбук у сервиса.")
    assert p.ask("Хочу отремонтировать ноутбук в сервисе. Он уже там?").status=="unknown"
    assert p.remember("Ноутбук в сервисе.")
    assert p.ask("Хочу отремонтировать ноутбук в сервисе. Он уже там?").status=="fact"
    assert p.ask("Хочу отремонтировать ноутбук в ателье. Он уже там?").status=="unknown"
    # No class edges should be needed to remember a location.
    empty=Planner(World([]),full.nodes)
    assert empty.remember("Рюкзак лежит в кабинете.")
    assert empty.ask("Где рюкзак?").value=="в кабинете"
    # An illustrative held-out link recovered by the model. Not part of the 30.
    question="Нужно набрать воду. Взять термос или ручку?"
    base=Planner(visible,full.nodes)
    assert base.ask(question).status=="unknown"
    assisted=Planner(visible,full.nodes,Proposals(visible))
    a=assisted.ask(question)
    assert a.value=="термос" and a.status=="guess"
    assert sum(e.weight==0 for e in a.evidence)==1 and "предположение модели" in str(a)
    assert not assisted.memory.sources() and not visible.links("термос",CAN)==full.links("термос",CAN)
    assert assisted.remember("Термос не работает.")
    assert assisted.ask(question).status=="unknown"
    assert "dialog_encoder" not in sys.modules
    print("OK — разделение графа, маска, память, отрицание, альтернативы, цепочки и догадки.")

if __name__=="__main__":
    test()
