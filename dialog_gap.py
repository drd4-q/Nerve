"""Ask for explicit referents after a turn was lost, before touching memory."""
from dataclasses import dataclass
import re
from dialog_guard import PRONOUN

def coordinated_subject(commands, backend, history):
    """Only explicitly coordinated subjects form a group, never arbitrary pairs."""
    if len(commands)!=1 or not re.match(r"^[+?] (?:[@%^]\S+ )*!?[pr] они ",commands[0]):
        return None
    groups = set()
    for idx,draft in history.items():
        if not draft.group or draft.edited or not draft.applied or draft.applied[0][0]!=idx:
            continue
        if all(backend.records.get(i)==card for i,card in draft.applied):
            groups.add(draft.group)
    if not groups:
        return None
    listing,_ = backend.send("/actors они")
    groups.update(row.split("\t")[0] for row in listing.splitlines())
    return "они", [(name,True) for name in sorted(groups)]


def actor_subject(commands, backend):
    """Return None outside the governed construction, possibly empty choices inside."""
    # A previous clause in the same transaction can introduce another
    # candidate. Never resolve a later subject against pre-turn memory.
    if len(commands)>1:
        return None
    morph = backend.keys.morph
    for line in commands:
        words = line.split()
        i = 1
        while i<len(words) and (words[i].startswith(("@","%","^")) or words[i] in ("когда","где","куда","откуда","на-ком","на-чём")):
            i += 1
        if (len(words)==i+4 and words[i].lstrip("!")=="r" and
                words[i+1].split(":")[0].lower() in ("он","она") and words[-1]!="_" and
                any(p.is_known and p.tag.POS=="VERB" and "indc" in p.tag and "tran" in p.tag
                    for p in morph.parse(words[i+2]))):
            break
    else:
        return None
    pronoun = words[i+1].partition(":")[0].lower()
    listing,_ = backend.send("/actors "+pronoun)
    # An explicit recipient or direct object cannot be the subject
    # of the same non-reflexive event. Do not rank the remaining actors.
    occupied = {words[-1].split(":")[0].casefold()}
    occupied.update(w.split(":")[1].casefold() for w in words[1:i] if w.startswith("^datv:"))
    actors = []
    for row in listing.splitlines():
        name,gender,group = row.split("\t")
        if name.casefold() in occupied:
            continue
        forms = [p for p in morph.parse(name) if p.is_known and p.tag.POS=="NOUN"
                 and p.normal_form==name.lower() and p.tag.case=="nomn"]
        # Animacy alone cannot resolve an ambiguous homonym. Keep it as
        # a possible actor, but do not select it without confirmation.
        animate = {p.tag.animacy for p in forms}
        explicit = group in ("человек","животное")
        if explicit or "anim" in animate or not forms:
            certain = explicit or animate=={"anim"} or (name.istitle() and
                       any("Name" in p.tag for p in forms))
            actors.append((name,certain and gender==("1" if pronoun=="он" else "2")))
    return pronoun,actors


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
        if self.people and slot[2] in ("он","она","они"):
            names = list(self.people)
            names = [x.replace("+"," и ") for x in names]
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
        if self.people and word=="они":
            name = re.sub(r"\s+и\s+", "+", name)
            match = next((n for n in self.people if n.casefold()==name.casefold()),None)
            if not match:
                return False
            name = match
        if (name.casefold() in {"да","нет","неизвестно"} or (PRONOUN.fullmatch(name) and name.casefold() not in ("я","ты","мы","вы"))
                or not re.fullmatch(r"[^\W\d_]+(?:[-+][^\W\d_]+)*",name)):
            return False
        if name.isalpha() and not PRONOUN.fullmatch(name) and not any(p.tag.POS=="NOUN" for p in morph.parse(name)):
            return False
        if self.people and len(self.people)>1 and word in ("он","она") and name.lower() not in {n.lower() for n in self.people}:
            return False
        if "+" in name and word=="они":
            name += ":мн"
        elif encoder:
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
