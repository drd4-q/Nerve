"""Conversation-level answers and presentation, independent of model weights."""
import re

UNSUPPORTED = "Этого я пока не умею."
HELP = ("Введите фразу или вопрос. Для подтверждения ответьте «да».\n"
        "Разбор — /edit. Прочитать текст — /load путь. Пропущенные предложения — /skipped.\n"
        "«Нет», пустая строка или /cancel отменяют текущий запрос.\n"
        "/reset очищает память разговора. /quit завершает диалог.")
NAME = "nerve"
SKILLS = ("Я запоминаю факты в этом разговоре, сравниваю предметы и проверяю условия. "
          "Могу ответить «да», «нет», «неизвестно» и на вопросы «кто», «что», «где», «куда», «откуда», «когда», «во сколько», «сколько», «кого», «на ком», «на чём», «на что», «кому», «с кем», «чем».")


def direct_reply(text, morph, *, self_description=True):
    """Keep self-description and unsupported intents out of fact memory."""
    words = re.findall(r"[^\W\d_]+",text.casefold())
    phrase = " ".join(words)
    if not words:
        return UNSUPPORTED
    if self_description and re.fullmatch(r"(?:а )?(?:(?:как (?:тебя|вас)|(?:тебя|вас) как) (?:зовут|звать)|"
                    r"как (?:зовут|звать) (?:тебя|вас)|"
                    r"(?:какое |назови )?(?:у тебя |у вас |твоё |твое |ваше )имя|"
                    r"как (?:твоё|твое|ваше) имя|представься|кто ты)",phrase):
        return f"Меня зовут {NAME}."
    if self_description and re.fullmatch(r"(?:а )?что (?:ты |вы )?(?:можешь|умеешь|можете|умеете)"
                    r"(?: делать)?|(?:твои|ваши) возможности",phrase):
        return SKILLS
    # Specific questions about the project belong to normal dialogue.
    if not self_description:
        if re.fullmatch(r"кто (?:тебя (?:создал|сделал|придумал)|твой (?:автор|создатель))",phrase):
            return "Автор идеи и проекта — drd4-q. Разработано с помощью Codex и Claude."
        if re.fullmatch(r"(?:(?:ты )?(?:(?:с?можешь) написать|умеешь писать)|напиши) код",phrase):
            return "Нет, писать код я не умею."
        if phrase in ("помоги","помощь","мне нужна помощь"):
            return HELP
    # "Что я сломал?" is a question about facts. "Что мне делать?" is not.
    if words[0]=="что" or words[:2]==["а","что"]:
        rest = words[words.index("что")+1:]
        finite = any(p.tag.POS=="VERB" and "indc" in p.tag
                     for p in (morph.parse(w)[0] for w in rest))
        held = len(rest)==3 and rest[0]=="у" and rest[2]=="есть"
        comparison = any(p.tag.POS=="COMP" for w in rest for p in morph.parse(w))
        return None if finite or held or comparison else UNSUPPORTED
    if words[:2]==["как","зовут"] and text.endswith("?"):
        from dialog_assembly import naming
        if naming(morph,text):
            return None
    # Unsupported question types and requests are not assertions.
    # Let the guarded parser check counts, including any dates.
    if words[0]=="сколько" and text.endswith("?"):
        return None
    if words[0] in {"как","что","зачем","почему","отчего","сколько"}:
        return UNSUPPORTED
    first = morph.parse(words[0])[0]
    if first.tag.POS=="VERB" and ("impr" in first.tag or
            (first.tag.person=="1per" and not {"я","мы"}.intersection(words))):
        return UNSUPPORTED
    if len(words)==2 and first.tag.POS=="ADJF" and morph.parse(words[1])[0].tag.POS=="NOUN":
        return UNSUPPORTED
    if not any(p.is_known and p.tag.POS in {"NOUN","VERB","ADJS","ADJF","PRTS","COMP","INFN"}
               for w in words for p in morph.parse(w)):
        return UNSUPPORTED
    return None


def plain_result(out):
    """Turn protocol acknowledgements and unproven premises into readable replies."""
    if re.fullmatch(r"(?:#\d+\s*)+",out):
        return "Запомнил.\n"
    if out.startswith("Память заполнена"):
        return out
    if out.startswith("Ошибка:"):
        return "Не удалось сохранить фразу.\n"
    def missing(match):
        neg,kind,subject,predicate = match.groups()
        if kind=="h":
            claim = f"{subject} {'не ' if neg else ''}имеет {predicate}"
        elif kind=="m":
            claim = f"{subject} — {'не ' if neg else ''}{predicate}"
        else:
            claim = f"{subject} {'не ' if neg else ''}{predicate}"
        return "Не удалось подтвердить утверждение «"+claim+"»."
    return re.sub(r"(?m)^Не доказано: (?:@\S+ )?(!?)([pmhr]) (\S+) (.+)$",missing,out)
