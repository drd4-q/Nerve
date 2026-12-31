"""Review text in isolated databases, never accepting anything on behalf of a real user."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess
import sys
from cli import Session
from graph import IS, CAN, LOC, MOVE, NEED
from personal import Personal, TEXT_WEIGHT, TEXT, MIN_WEIGHT, key

def test():
    with TemporaryDirectory() as directory:
        root=Path(directory)
        db=root/"test.db"
        path=root/"страница с пробелом.txt"
        filetext="Иглой можно прошить. Нож это инструмент. Кисть — инструмент, ею можно красить. Мячом нельзя рисовать."
        path.write_text(filetext,encoding="utf-8-sig")
        def run(*lines):
            return subprocess.run([sys.executable,"-B",str(Path(__file__).with_name("cli.py"))],
                input="\n".join((*lines,"/quit","")),text=True,check=True,timeout=20,
                env=dict(os.environ,NERVE_BRAIN_DB=str(db)),capture_output=True).stdout

        load=f'/learn "{path}"'
        assert "предложение №1" in run(load)
        assert "Пользовательских связей нет" in run("/links")
        out=run(load,"","да","/yes","нет","/no","/report","/skipped")
        assert "Найдено связей 4" in out and "Подтверждено 2" in out and "Отклонено 2" in out
        assert "№5" not in out and "№4 · отрицание" in out
        assert out.count("Кисть — инструмент, ею можно красить.")==2
        assert "Вес не изменён" in out
        assert "повторных источников 2" in run(load,"да","да","/cancel")
        path.unlink()
        out=run("Чем прошить?","/links")
        assert "Предположение — игла" in out and "Иглой можно прошить." in out and "из текста" in out
        assert "кисть" not in out.casefold()
        assert "Источник удалён" in run("/undo")
        assert "Нож это инструмент" not in run("/links")
        assert "Связь удалена" in run("/delete 1")
        assert "Пользовательских связей нет" in run("/links")
        assert "Не удалось" in run(load)
        path.write_bytes(b"\xff\xfe")
        assert "Не удалось" in run(load)

        path.write_text("Карандашом можно чертить\nЛупа — инструмент\n")
        store=Personal(db)
        s=Session(store)
        ask=s.handle
        a=ask(load)
        assert "1 из 2" in a and not store.items()
        assert ask("")==a and ask("не уверен")==a
        ask("да")
        assert len(store.items())==1
        assert store.items()[0][1].origin==TEXT
        assert MIN_WEIGHT<=store.items()[0][1].weight==TEXT_WEIGHT
        assert "без решения 1" in ask("/cancel")
        assert "из текста" in ask("Чем чертить?")
        ask("/no")
        ask("1")
        assert "слабая" in ask("/links")
        assert "Предположение — карандаш" not in ask("Чем чертить?")
        ask(load)
        ask("да")
        ask("/cancel")
        assert "слабая" in ask("/links")
        ask("/undo")
        assert not store.citations()
        path.write_text("/quit. /yes. Если приехать, можно ждать. «Пилой можно резать». "
                        "Зубило не инструмент. Он сказал, что вилкой можно мешать. "
                        "Лампа стояла в спальне. Утюг — молоток. Крючком можно вязать?")
        ask(load)
        assert not s.reading.proposed and not store.items()
        path.write_text("Степлер — инструмент. Ручкой можно писать. Кран перемещает груз. "
                        "Чтобы закрепить, нужно закрутить. Пальто обычно висит в прихожей.")
        ask(load)
        assert {c.edge.rel for c in s.reading.proposed}=={IS,CAN,MOVE,NEED,LOC}
        assert all(c.sentence in path.read_text() for c in s.reading.proposed)
        for _ in range(5):
            ask("да")
        assert len(store.citations())==5
        store.db.close()
        print("OK — все типы связей, подтверждение, источники, отмена, дубли, слабый вес и перезапуск.")

if __name__=="__main__":
    test()
