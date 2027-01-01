"""Small talk lives outside fact memory and never answers a pending prompt."""
from pathlib import Path
import sys
from intent_head import Intent,eligible

RESPONSES={
    "greeting": "Привет!",
    "wellbeing": "Всё работает, спасибо. Чем помочь?",
    "identity": "Я nerve. Запоминаю факты и отвечаю на вопросы по ним.",
    "skills": ("Могу запоминать факты, отвечать по тексту и помогать с бытовыми задачами. "
               "Для чтения файла есть /load. Все команды — /help."),
    "thanks": "Пожалуйста!",
    "farewell": "До встречи! Чтобы выйти, введите /quit.",
}


class Reply(str):
    """The console must keep the previous explanation for /why."""


class Responder:
    def __init__(self,path):
        self.path=Path(path)
        self.model=None
        self.disabled=False

    def reply(self,line,facts):
        if self.disabled or not eligible(line) or line.casefold().rstrip(" .!?") in ("да","нет"):
            return None
        if self.model is None:
            try:
                import dialog_encoder as dialog
                if facts.encoder is None:
                    facts.encoder=dialog.Encoder()
                self.model=Intent(facts.encoder,self.path)
            except (ImportError,OSError,RuntimeError,ValueError,KeyError) as exc:
                self.disabled=True
                print(f"Определение намерений недоступно ({exc}). Продолжаю обычный разбор.",file=sys.stderr)
                return None
        label=self.model.predict([line])[0]
        if label!="other":
            return Reply(RESPONSES[label])
        return None
