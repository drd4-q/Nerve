"""Ask for explicit referents after a turn was lost, before touching memory."""
from dataclasses import dataclass
import re
from dialog_guard import PRONOUN

@dataclass
class Clarification:
    commands: list
    manual: bool = False
    actor: bool = False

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
