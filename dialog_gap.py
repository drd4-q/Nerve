"""Ask for explicit referents after a turn was lost, before touching memory."""
from dataclasses import dataclass
import re
from dialog_guard import PRONOUN

# OpenCorpora animacy also includes animals. For automatic binding require
# positive evidence of a human, not merely a masculine animate noun.
PERSON = frozenset(("человек мужчина мальчик юноша парень ребёнок подросток старик "
                    "отец папа брат муж дед дедушка сын друг сосед коллега ученик студент "
                    "учитель врач водитель продавец рабочий хозяин сотрудник").split())


def person_subject(commands, backend):
    """Return None outside the governed construction, possibly empty choices inside."""
    morph = backend.keys.morph
    for line in commands:
        words = line.split()
        i = 1
        while i<len(words) and (words[i].startswith(("@","%","^")) or words[i] in ("когда","где")):
            i += 1
        if (len(words)==i+4 and words[i].lstrip("!")=="r" and
                words[i+1].split(":")[0].lower()=="он" and words[-1]!="_" and
                any(p.is_known and p.tag.POS=="VERB" and "indc" in p.tag and "tran" in p.tag
                    for p in morph.parse(words[i+2]))):
            break
    else:
        return None
    people = []
    listing,_ = backend.send("/actors")
    for row in listing.splitlines():
        if not row:
            continue
        name,gender,group = row.split("\t")
        personal = any(p.is_known and p.tag.POS=="NOUN" and
                       p.tag.grammemes.intersection({"Name","Surn","Patr"}) and
                       p.normal_form==name.lower() and p.tag.case=="nomn"
                       for p in morph.parse(name))
        human = group=="человек" or name.lower() in PERSON or (personal and name.istitle())
        # An animate common noun could denote a profession or an animal.
        # It can force a clarification, but cannot by itself select the actor.
        uncertain = any(p.is_known and p.tag.POS=="NOUN" and p.tag.animacy=="anim"
                        and p.normal_form==name.lower() and p.tag.case=="nomn"
                        for p in morph.parse(name))
        if human or uncertain:
            people.append((name,human and gender=="1"))
    return people


@dataclass
class Clarification:
    commands: list
    manual: bool = False
    actor: bool = False
    people: tuple | None = None

    def next_slot(self, morph):
        # Only free references reach here. Local links inside a rule are
        # already bound. Work on a copy so feedback retains the pronoun.
        for i,cmd in enumerate(self.commands):
            for j,field in enumerate(cmd.split()):
                word = field.partition(":")[0].casefold()
                if word=="_" and self.actor:
                    return i,j,word
                if field.startswith(("%","^")):
                    word = field.partition(":")[2].casefold()
                if PRONOUN.fullmatch(word) and any(
                        p.tag.POS=="NPRO" and p.normal_form in ("он","она","оно","они")
                        for p in morph.parse(word)):
                    return i,j,word
        return None

    def prompt(self, morph):
        slot = self.next_slot(morph)
        if not slot:
            return False
        if self.people and slot[2]=="он":
            names = list(self.people)
            options = ", ".join(names[:-1])+" или "+names[-1] if len(names)>1 else names[0]
            print("Кто: "+options+"?")
            return True
        if slot[2]=="_":
            print("Кто совершил оба действия?")
            return True
        print(f"Кто: о ком речь («{slot[2]}»)?")
        return True

    def answer(self, line, backend, encoder):
        morph = backend.keys.morph
        i,j,word = self.next_slot(morph)
        name = line.removeprefix("=").strip().rstrip(".")
        if (name.casefold() in {"да","нет","неизвестно"} or (PRONOUN.fullmatch(name) and name.casefold() not in ("я","ты","мы","вы"))
                or not re.fullmatch(r"[^\W\d_]+(?:[-+][^\W\d_]+)*",name)):
            return False
        if name.isalpha() and not PRONOUN.fullmatch(name) and not any(p.tag.POS=="NOUN" for p in morph.parse(name)):
            return False
        if self.people and len(self.people)>1 and word=="он" and name.lower() not in {n.lower() for n in self.people}:
            return False
        if encoder:
            nouns = encoder.noun_list([name.lower()],"nomn")
            name = nouns[0] if nouns else encoder.noun(name)
        # Distributed readings of a single pronoun share a referent.
        updated = self.commands.copy()
        for k in range(i,len(updated)):
            fields = updated[k].split()
            if word=="_" and self.actor and "_" in fields:
                fields[fields.index("_")] = name
                updated[k] = " ".join(fields)
            elif j<len(fields) and fields[j].startswith(("%","^")) and fields[j].partition(":")[2].casefold()==word:
                fields[j] = fields[j].partition(":")[0]+":"+name.partition(":")[0]
                updated[k] = " ".join(fields)
            elif j<len(fields) and fields[j].partition(":")[0].casefold()==word:
                fields[j] = name
                updated[k] = " ".join(fields)
        try:
            backend.validate(updated)
        except ValueError:
            return False
        self.commands = updated
        return True
