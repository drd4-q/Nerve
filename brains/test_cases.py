"""Regression tests with new nouns, actions, word orders and rejected alternatives."""
from pathlib import Path
from tempfile import TemporaryDirectory
from cli import Session
from personal import Personal,key
from reading import Grammar
from graph import IS,LOC,CAN,NEED,AT

def test():
    with TemporaryDirectory() as root:
        store=Personal(Path(root)/"test.db")
        s=Session(store)
        grammar=Grammar(s.planner,s.classes)
        def check(sentence,*gold):
            rows,_=grammar.extract(sentence)
            got=[key(e) for e in rows]
            assert set(got)==set(gold) and len(got)==len(gold),(sentence,got)
        check("Мелом рисуют круги и линии.",("мел",CAN,"рисовать круги"),("мел",CAN,"рисовать линии"))
        check("Мешок можно перевязать верёвкой.",("верёвка",CAN,"перевязать мешок"))
        check("Венчиком взбивают.",("венчик",CAN,"взбивать"))
        check("Полотенцем вытирают мокрые руки.",("полотенце",CAN,"вытирать мокрые руки"))
        check("На чердаке лежат чемодан, зонт и сапоги.",
              ("чемодан",LOC,"чердак"),("зонт",LOC,"чердак"),("сапог",LOC,"чердак"))
        check("Вазы и чашки стоят на подносе.",("ваза",LOC,"поднос"),("чашка",LOC,"поднос"))
        check("Для измерения роста нужен ростомер.",("ростомер",NEED,"измерение роста"))
        check("Воск нужен для защиты древесины.",("воск",NEED,"защита древесины"))
        check("Кузница — место, где куют металл.",("кузница",IS,"место"),("ковать металл",AT,"кузница"))
        check("В духовке запекают рыбу и курицу.",("запекать рыбу",AT,"духовка"),("запекать курицу",AT,"духовка"))
        for sentence in ("Венчиком не взбивают краску.","Сказали, что мелом рисуют круги.",
                         "В духовке запекают рыбу?", "Если мелом рисуют линии, их стирают.",
                         "Ваза стояла в комнате.", "Сегодня в шкафу лежит шапка.",
                         "Лампу поставят на подоконник.", "Дедушка рисует мелом круг.",
                         "Карандашом рисуют не круги, а линии.", "Карандашом рисуют круг или линию.",
                         "Карандашом рисуют круг на бумаге.", "На крючке красные и белые сумки."):
            check(sentence)
        file=Path(root)/"text.txt"
        file.write_text("В духовке запекают рыбу и курицу. Мелом рисуют линии и круги. На подносе стоят чашки.")
        ask=s.handle
        a=ask("/learn "+str(file))
        assert "запекать рыбу" in a and "предложение №1" in a
        assert not store.items()
        assert "запекать курицу" in ask("да")
        ask("нет")
        ask("да")
        ask("нет")
        ask("да")
        assert len(store.items())==3
        store.db.close()
        reopened=Personal(Path(root)/"test.db")
        ask=Session(reopened).handle
        assert "Предположение — в духовке" in ask("Где запекают рыбу?")
        assert "в духовке" not in ask("Где запекают курицу?")
        assert "Предположение — мел" in ask("Чем рисуют линии?")
        assert "Предположение — мел" not in ask("Чем рисуют круги?")
        locations=ask("Где стоят чашки?")
        assert locations.startswith("неизвестно") and "на подносе" in locations and "на кухне" in locations
        reopened.db.close()
        print("OK — падежи, списки, сохранение дополнения, подтверждения и отрицательные случаи.")

if __name__=="__main__":
    test()
