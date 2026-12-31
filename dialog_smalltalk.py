"""Fixed replies to small talk. Whole phrases only; no memory or dialogue state.

«да» and «нет» must never appear here: they answer pending questions.
"""
import re

SKILLS=("Могу запомнить факты и ответить по ним, подсказать, как что-то сделать, "
        "и прочитать текст через /load. Например: «У меня сломался велосипед». "
        "Все команды — /help.")

REPLIES=(
    ("Привет!",
     "привет|приветик|приветствую|здравствуй|здравствуйте|здарова|здорово|салют|хай|хелло|"
     "доброе утро|добрый день|добрый вечер|доброго времени суток"),
    ("Всё работает, спасибо. Чем помочь?",
     "как дела|как ты|как поживаешь|как жизнь|как сам|как настроение|как твои дела|у тебя как дела"),
    ("Жду вопрос, факт или задачу.",
     "что делаешь|чем занят|чем занимаешься|ты тут|ты здесь"),
    ("Я nerve — небольшая модель: граф фактов и понятий вместо большой LLM.",
     "кто ты|ты кто|кто ты такой|что ты такое|как тебя зовут|как твое имя|представься"),
    (SKILLS,
     "что ты умеешь|что умеешь|что ты можешь|что можешь|чем можешь помочь|чем ты можешь помочь|"
     "помоги|помощь|мне нужна помощь|что ты знаешь|расскажи о себе"),
    ("Автор идеи и проекта: drd4-q. Разработано с помощью Codex и Claude.",
     "кто тебя создал|кто тебя сделал|кто тебя придумал|кто твой автор|кто твой создатель"),
    ("Нет, писать код я не умею.",
     "ты можешь написать код|ты сможешь написать код|можешь написать код|сможешь написать код|"
     "ты умеешь писать код|умеешь писать код|напиши код"),
    ("Пожалуйста!",
     "спасибо|спасибо большое|большое спасибо|благодарю|спс"),
    ("Рад помочь.",
     "молодец|отлично|супер|круто"),
    ("Хорошо.",
     "понятно|понял|поняла|ясно|ок|окей|ладно|хорошо"),
    ("До встречи! Чтобы выйти, введите /quit.",
     "пока|до свидания|до встречи|прощай|спокойной ночи|доброй ночи"),
    ("С Новым годом!",
     "с новым годом|с наступающим|с наступающим новым годом"),
)

PHRASES={phrase:answer for answer,group in REPLIES for phrase in group.split("|")}
LONGEST=max(len(phrase.split()) for phrase in PHRASES)
FILLERS={"а","и","ну","же","еще"}


def reply(line):
    """Answer only if the whole line consists of known phrases, else None."""
    line=line.strip()
    if not line or line[0] in "/+?!=":
        return None
    text=line.casefold().replace("ё","е")
    if re.search(r"[^а-я ,.!?()\-—]",text):
        return None
    # Filler words do not change the meaning of a fixed phrase.
    words=[w for w in re.findall(r"[а-я]+",text) if w not in FILLERS]
    answers=[]
    start=0
    while start<len(words):
        for size in range(min(LONGEST,len(words)-start),0,-1):
            answer=PHRASES.get(" ".join(words[start:start+size]))
            if answer:
                answers.append(answer)
                start+=size
                break
        else:
            return None
    return " ".join(dict.fromkeys(answers)) or None
