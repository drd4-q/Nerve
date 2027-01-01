"""Confirmation UI for ./nerve dialog. The C process owns all facts and proofs."""
import json
import os
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import dialog_time as timing
import dialog_open
import dialog_nominals
import dialog_items
import dialog_assembly
import dialog_quantity
import dialog_document
import dialog_events
import dialog_fields
import dialog_readings
import dialog_modifiers
import dialog_clauses
from knowledge import Knowledge
from dialog_words import Words
from dialog_ui import HELP, UNSUPPORTED, direct_reply, plain_result
from dialog_gap import Clarification, actor_subject, coordinated_subject
from dialog_conditions import bind_rule, compile_rule
from morph_actions import PredicateKeys, comparative, person_name, item_noun
from dialog_guard import CardGuard, IncompleteCard, PRONOUN

DATA = Path(os.environ.get("NERVE_DATA", Path.home() / "ds")).resolve()
FEEDBACK = Path(os.environ.get("NERVE_FEEDBACK", DATA / "dialog-corrections.jsonl")).resolve()
MAX_CARDS = 12
MODEL_SLOTS = 3
KINDS = ("PROPERTY", "MEMBER", "HAS", "RELATION", "SAID", "SUBSET", "EXCLUDES")
SOURCES = ("FACT", "RUMOR", "REPORT", "CONDITION")
CODES = dict(zip(KINDS, "pmhrsbx"))
REPLACE = re.compile(r"нет,\s+не\s+([^,\s]+),?\s+а\s+(\S+?)\.?$", re.I)


class TooManyCards(ValueError):
    pass


# Lexical classes for complements whose case alone is insufficient.
PLACE_CASES = {"вдоль":("gent",), "в":("loct","loc2","accs"), "на":("loct","loc2","accs"),
               "под":("ablt","accs"), "над":("ablt",), "перед":("ablt",),
               "за":("ablt",), "у":("gent",), "около":("gent",), "возле":("gent",)}
TIME_UNITS = set(("секунда минута час день неделя месяц год утро вечер ночь полдень полночь "
                  "понедельник вторник среда четверг пятница суббота воскресенье "
                  "январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь").split())
DIRECTIONS = {"домой","сюда","туда","назад","вперёд","вперед","вниз","вверх","обратно"}


class SeparateGroups(ValueError):
    pass


@dataclass
class Reading:
    lines: list
    joint: list = field(default_factory=list)
    actors: list = field(default_factory=list)
    owner: list = field(default_factory=list)


class Encoder:
    def __init__(self, checkpoint="tiny7000/model.pt"):
        # The existing local encoder modules use relative paths and change cwd.
        # Keep the CLI and feedback paths independent of that convention.
        pointer = DATA / "pointer"
        sys.path.insert(0, str(pointer))
        here = Path.cwd()
        try:
            os.chdir(pointer)
            from tiny import Tiny, torch, M
            from safeguards import extract, morph
            from morph7000 import decode
            torch.set_num_threads(2)
            self.checkpoint = Path(checkpoint).resolve()
            ck = torch.load(checkpoint, map_location="cpu", weights_only=True)
            if ck.get("fields_version"):
                from extended import DialogTiny, VERSION, extract
                if ck["fields_version"]!=VERSION:
                    raise ValueError("Неизвестная версия полей encoder.")
                Tiny = DialogTiny
            net = Tiny(len(ck["ops"]), False)
            net.load_state_dict(ck["model"])
            self.pair = net.eval(), ck["ops"]
            self.morph, self.extract, self.decode = morph(), extract, decode
            self.tokens = M.toks
            from tiny import tokenizer
            tokenizer()
        finally:
            os.chdir(here)

    def noun(self, word):
        if not word.isalpha() or PRONOUN.fullmatch(word):
            return word
        parses = [p for p in self.morph.parse(word) if p.is_known and p.tag.POS == "NOUN"]
        if word.istitle() and (name := person_name(parses)):
            word = name.normal_form.capitalize()
            parses = [p for p in self.morph.parse(word) if p.is_known and p.tag.POS=="NOUN"]
        names = [p for p in parses if "Name" in p.tag and p.normal_form == word.lower()]
        if names:
            word = word.capitalize()
            parses = names
        if not parses:
            return word
        tag = parses[0].tag
        if "ms-f" in tag or (names and len({p.tag.gender for p in names}) != 1):
            return word
        label = "мн" if tag.number == "plur" else {
            "masc": "м", "femn": "ж", "neut": "ср"}.get(tag.gender)
        return word + ":" + label if label else word

    def atom(self, a, mention="", tags=True):
        kind = a["kind"]
        key = CODES.get(kind, "<?>")
        subject = a["subject"] or mention or "_"
        value = a["value"]
        if key == "r" and value and (not a["action"] or a["action"] == value):
            # With a lone predicate the manual representation is unary.
            key = "p"
        if tags and key not in ("b", "x"):
            subject = self.noun(subject)
            if key in ("h", "r"):
                value = self.noun(value)
        fields = [("!" if a["neg"] else "") + key, subject]
        if key in ("r", "s"):
            fields.append(a["action"] or "<?>")
        if key != "s":
            fields.append(value or "<?>")
        return " ".join(fields)

    def noun_list(self, words, case, negative=False, *, held=False):
        """Parse a whole list. Pronouns retain the exact case used by the speaker."""
        if len(words)==1 and words[0] in ("кто","что","что-то","кто-то") and case=="nomn":
            return words.copy()
        if not words or len(words)%2==0 or any(w not in ("и",",") for w in words[1::2]):
            return []
        found = []
        for w in words[::2]:
            pronoun = PRONOUN.fullmatch(w)
            pos = "NPRO" if pronoun else "NOUN"
            parses = [p for p in self.morph.parse(w) if p.is_known and p.tag.POS==pos and "Abbr" not in p.tag]
            options = [p for p in parses if p.tag.case==case]
            if not options and case=="accs" and negative:
                options = [p for p in parses if p.tag.case=="gent"]
            if not options:
                return []
            form = (item_noun(options,case) if held and not pronoun else None)
            form = form or person_name(options) or next((p for p in options if "Pltm" in p.tag),options[0])
            if not held and not pronoun and case=="nomn" and form.tag.number=="plur":
                name = w+":мн"
            else:
                name = w if pronoun else self.noun(form.normal_form)
                if (not pronoun and form.tag.number=="plur" and "Name" not in form.tag
                        and name.endswith((":м",":ж",":ср"))):
                    name += "+мн"
            if name not in found:
                found.append(name)
        return found

    @staticmethod
    def predicate(form, subject):
        """Same finite form for a distributed statement and its question."""
        if subject.endswith(":мн"):
            return form.word
        gender = {"м":"masc", "ж":"femn", "ср":"neut", "он":"masc",
                  "она":"femn","оно":"neut"}.get(subject.partition(":")[2] or subject)
        grams = {"sing"}
        if form.tag.tense=="past" or form.tag.POS in ("ADJS","PRTS"):
            if not gender:
                # Common-gender names do not justify picking masc or femn.
                return form.normal_form if form.tag.POS=="VERB" else form.word
            grams.add(gender)
        elif form.tag.tense:
            person = {"я":"1per","ты":"2per"}.get(subject,"3per")
            grams.update({form.tag.tense, person})
        inflected = form.inflect(grams)
        return inflected.word if inflected else form.word

    def possession(self, words, question, owner):
        if words[:1]==["у"]:
            pos = next((i for i,w in enumerate(words) if w in ("есть","нет")),None)
            if pos is None:
                return None
            owner = self.noun_list(words[1:pos],"gent")
            words = words[pos:]
        if not owner or words[0] not in ("есть","нет"):
            return None
        neg = words[0]=="нет"
        objects = self.noun_list(words[1:],"gent" if neg else "nomn",held=True)
        if not objects:
            return None
        sign = "?" if question else "+"
        kind = "!h" if neg else "h"
        lines = [f"{sign} {kind} {s} {o}" for s in owner for o in objects]
        return Reading(lines, owner=owner)

    def qualified_order(self,words,question):
        """Keep adjectives on graph nodes so two different items cannot
        become the intermediate node of a transitive proof."""
        def endpoint(group,case):
            if len(group)==1:
                names=self.noun_list(group,case)
                return names[0] if names else None
            item=dialog_items.parse(self.morph," ".join(group),case)
            return item.token() if item else None

        candidates=set()
        for i in range(1,len(words)-1):
            if not comparative(self.morph,words[i]):
                continue
            neg=words[i-1]=="не"
            than=words[i+1]=="чем"
            left,right=words[:i-int(neg)],words[i+1+int(than):]
            if not left or not right or len(left)==len(right)==1:
                continue
            a=endpoint(left,"nomn")
            b=endpoint(right,"nomn" if than else "gent")
            if a and b:
                sign="?" if question else "+"
                kind="!r" if neg else "r"
                candidates.add(f"{sign} {kind} {a} {words[i]} {b}")
        if len(candidates)>1:
            raise IncompleteCard("Уточните, какие предметы сравниваются.")
        return next(iter(candidates),None)

    def comparison(self, words, question, prior=None):
        """Binary order, optionally qualified by the action being ordered."""
        words = [w for w in words if w!="ли"]
        markers = [i for i,w in enumerate(words) if w in ("после","более","менее")
                   or comparative(self.morph,w)]
        if len(markers)!=1:
            return None
        i = markers[0]
        before,after = words[:i],words[i+1:]
        action = words[i]
        if action in ("более","менее") and after:
            adjective = next((p for p in self.morph.parse(after[0]) if
                              p.tag.POS in ("ADJF","ADJS","ADVB")),None)
            if adjective:
                action += "/"+after[0]
                after = after[1:]
        if after[:1]==[","]:
            after = after[1:]
        than = after[:1]==["чем"]
        if than:
            after = after[1:]
        neg = before.count("не")==1
        if neg:
            before.remove("не")
        if not before and prior and len(prior.actors)==1:
            before = [prior.actors[0].partition(":")[0].lower()]
        if len(before) not in (1,2,3) or len(after) not in (1,4):
            return None
        if len(before)>=2:
            verb = next((p for p in self.morph.parse(before[1]) if p.is_known and
                         p.tag.POS=="VERB" and "indc" in p.tag),None)
            if not verb:
                return None
            action += "/"+verb.normal_form
            if len(before)==3:
                objects = self.noun_list(before[2:],"accs",neg)
                if not objects or "tran" not in verb.tag:
                    return None
                action += "/"+objects[0].partition(":")[0]
        left = self.noun_list(before[:1],"nomn")
        right = self.noun_list(after[:1],"nomn" if than else "gent")
        if len(before[0])==len(after[0])==1 and before[0].isalpha() and after[0].isalpha():
            left,right = [before[0].upper()],[after[0].upper()]
        if not left or not right:
            return None
        kind = "!r" if neg else "r"
        prefix = f"{'?' if question else '+'} {kind} {left[0]}"
        lines = [f"{prefix} {action} {right[0]}"]
        if len(after)==4:
            # Preserve the exact difference. Only a positive, asserted
            # difference also entails the plain order. Do not add differences.
            _,prep,n,unit = after
            if prep!="на" or not self.positive_number(n) or not any(
                    p.tag.POS=="NOUN" and p.is_known for p in self.morph.parse(unit)):
                return None
            base,sep,event = action.partition("/")
            exact = f"{prefix} {base}:на:{n}:{unit}{sep}{event} {right[0]}"
            if question or neg:
                lines = []
            lines.append(exact)
        return Reading(lines,actors=left)

    def positive_number(self, word):
        return (int(word)>0 if word.isdecimal() else any(
            p.is_known and (p.tag.POS=="NUMR" or p.normal_form=="один") and
            p.tag.case in ("nomn","accs") for p in self.morph.parse(word)))

    def place_phrase(self, words):
        """Separate a prepositional adjunct. Reject multiple possible sites."""
        found = []
        for i,prep in enumerate(words[:-1]):
            prep = self.morph.parse(prep)[0].normal_form
            # Without an independent event, "у + genitive" may be possession.
            if prep=="у" and not any(p.tag.POS=="VERB" and "indc" in p.tag and
                    p.normal_form!="быть" and w not in ("есть","нет")
                    for w in words for p in self.morph.parse(w)):
                if not dialog_items.spatial_genitive(self.morph,words[i+1]):
                    continue
            if prep not in PLACE_CASES:
                continue
            forms = [p for p in self.morph.parse(words[i+1]) if p.is_known and
                     p.tag.POS=="NOUN" and "Abbr" not in p.tag and p.tag.case in PLACE_CASES[prep]]
            if not forms:
                continue
            # Accusative after a preposition may be a destination. Only
            # attach it to a clause that already has a direct object.
            form = max(forms,key=lambda p:(p.tag.case!="accs",p.score,-len(p.normal_form)))
            if form.normal_form in TIME_UNITS:
                continue
            found.append((i,prep,form))
        if len(found)!=1:
            return None
        i,prep,form = found[0]
        return words[:i]+words[i+2:],prep,form

    def at_place(self, question, prior, site):
        rest,prep,place = site
        rest = [w for w in rest if w!="ли"]
        if not rest:
            return None
        sign = "?" if question else "+"
        reading = self.comparison(rest,question,prior)
        if not reading and rest[0]=="ни" and rest.count("ни")>=2 and "не" in rest:
            # Paired ни ... ни ... with a shared negative predicate.
            rest = [w for w in rest if w!="ни"]
        if not reading:
            reading = self.simple_clause(rest,question,prior)
        # A destination belongs to the participant slot. Never use the
        # location as a fallback if that reading failed.
        if place.tag.case=="accs":
            return None
        if not reading:
            # A subjectless past neuter sound or event has no named actor.
            marker = int(rest[:1]==["не"])
            if len(rest)==marker+1 and dialog_events.form(self.morph,rest[marker],
                    "VERB","indc","intr","past","neut"):
                reading = Reading([f"{sign} {'!p' if marker else 'p'} ~ {rest[marker]}"])
        if not reading:
            # A bare noun in a place is an existential, as is "есть N".
            neg = rest[0]=="нет"
            nouns = rest[1:] if rest[0] in ("есть","нет") else rest
            subjects = self.noun_list(nouns,"gent" if neg else "nomn")
            if subjects:
                kind = "!p" if neg else "p"
                reading = Reading([f"{sign} {kind} {s} есть" for s in subjects])
            elif not neg and len(nouns)==2 and self.positive_number(nouns[0]):
                subjects = self.noun_list(nouns[1:],"gent")
                if subjects:
                    reading = Reading([f"{sign} r {subjects[0]} количество {nouns[0]}"])
        if not reading:
            return None
        for lines in (reading.lines,reading.joint):
            for j,line in enumerate(lines):
                lines[j] = f"{sign} %{prep}:{place.normal_form} {line[2:]}"
        return reading

    def clause(self, words, question, prior=None):
        if not words:
            return None
        # Fronted source + inverted, explicitly named subject.
        if (len(words)==4 and words[0] in ("из","изо") and
                self.noun_list(words[1:2],"gent") and self.noun_list(words[3:],"nomn") and
                dialog_events.form(self.morph,words[2],"VERB","indc")):
            words = [words[3],words[2]]+words[:2]
        special = (dialog_events.passive(self,words,question) or
                   dialog_events.complements(self,words,question,prior))
        if special:
            fields = special.split()
            return Reading([special],actors=[fields[1+dialog_events.predicate_index(fields)]])
        site = self.place_phrase(words)
        if site:
            located = self.at_place(question,prior,site)
            if located:
                return located
        return self.comparison(words,question,prior) or self.simple_clause(words,question,prior)

    def simple_clause(self, words, question, prior=None):
        if not words:
            return None
        has = self.possession(words, question, prior.owner if prior else [])
        if has:
            return has
        together = "вместе" in words
        each = any(w in ("каждый","каждая","поодиночке") for w in words)
        if together and each:
            return None
        words = [w for w in words if w not in ("вместе","каждый","каждая","поодиночке","ли")]
        if question and words and words[-1] in ("один","одна","сам","сама"):
            words.pop()
        for pos,word in enumerate(words):
            verbs = [p for p in self.morph.parse(word) if p.is_known and
                     ((p.tag.POS=="VERB" and "indc" in p.tag) or
                      p.tag.POS in ("ADJS","PRTS"))]
            if not verbs:
                continue
            neg = pos>0 and words[pos-1]=="не"
            left,right = words[:pos-int(neg)],words[pos+1:]
            if question and len(left)>1 and left[-1] in ("один","одна","сам","сама"):
                left = left[:-1]
            if (len(left)==2 and not right and PRONOUN.fullmatch(left[-1])
                    and self.noun_list(left[-1:],"accs") and self.noun_list(left[:1],"nomn")
                    and any("tran" in v.tag for v in verbs)):
                left,right = left[:1],left[-1:]
            if left:
                splits = [(self.noun_list(left,"nomn"),right)]
                if question or not splits[0][0]:
                    splits.append((self.noun_list(right,"nomn"),left))
            elif prior and prior.actors:
                # Only inherit an omitted subject, never polarity or an object.
                splits = [(prior.actors,right)]
            else:
                splits = [(self.noun_list(right[:i],"nomn"),right[i:])
                          for i in range(1,len(right)+1,2)]
            for subjects,after in splits:
                if not subjects:
                    continue
                multiple = len(subjects)>1
                plural = multiple or subjects[0] in ("мы","вы","они") or subjects[0].endswith(":мн")
                person = ("1per" if any(s in ("я","мы") for s in subjects) else
                          "2per" if any(s in ("ты","вы") for s in subjects) else "3per")
                verb = next((v for v in verbs if v.tag.number==("plur" if plural else "sing")
                             and v.tag.person in (None,person)),None)
                if not verb or ((together or each) and not multiple):
                    continue
                direction = len(after)==1 and after[0] in DIRECTIONS
                if not after:
                    # Inverted transitive predicates may have an object but no subject.
                    if "tran" in verb.tag and not prior:
                        possible_objects = left or right
                        if (not left or multiple) and self.noun_list(possible_objects,"accs"):
                            continue
                    objects = [""]
                elif verb.tag.POS!="VERB":
                    continue
                elif direction:
                    objects = after
                elif after[0] in ("с","со","к","ко") and len(after)>1:
                    case = "ablt" if after[0] in ("с","со") else "datv"
                    objects = self.noun_list(after[1:],case)
                elif after[0] in ("в","во","на","из","изо","от","ото","за","под"):
                    case = "gent" if after[0] in ("из","изо","от","ото") else "accs"
                    objects = self.noun_list(after[1:],case)
                elif "tran" in verb.tag:
                    objects = self.noun_list(after,"accs",neg)
                else:
                    objects = self.noun_list(after,"datv")
                if not objects:
                    continue
                kind = "r" if after else "p"
                prefix = ("? " if question else "+ ") + ("!" if neg else "") + kind
                suffix = ""
                if after and after[0] in ("с","со","к","ко"):
                    suffix = "/"+after[0][0]
                elif after and after[0] in ("в","во","на","из","изо","от","ото","под","за"):
                    suffix = "/"+{"во":"в","изо":"из","ото":"от"}.get(after[0],after[0])
                joint = []
                if multiple and (together or (after and not direction and not each)):
                    group = "+".join(sorted(s.split(":")[0] for s in subjects)) + ":мн"
                    joint = [f"{prefix} {group} {verb.word}{suffix} {o}".rstrip() for o in objects]
                    if together:
                        return Reading(joint,actors=subjects)
                lines = []
                for s in subjects:
                    action = self.predicate(verb,s) if multiple else verb.word
                    lines.extend(f"{prefix} {s} {action}{suffix} {o}".rstrip() for o in objects)
                return Reading(lines,joint,actors=subjects)
        return None

    def relation_lists(self, text, *, split=False):
        body = text.rstrip(".!?").strip().lower()
        if not re.fullmatch(r"(?:(?:что|кто)-то|[а-яёa-z0-9,\s])+",body):
            return None
        words = re.findall(r"(?:что|кто)-то|[а-яёa-z]+|[0-9]+|,", body)
        question = text.endswith("?") or "ли" in words
        reading = self.clause(words,question)
        if not reading and split:
            # Try a boundary only if both halves are complete clauses.
            for i,w in enumerate(words):
                if w not in ("и","а","но") or not i:
                    continue
                left = self.clause(words[:i-int(words[i-1]==",")],question)
                if not left:
                    continue
                right = self.clause(words[i+1:],question,left)
                if not right:
                    continue
                if left.joint and right.joint and left.actors!=right.actors:
                    # Two unrelated group choices cannot share a single toggle.
                    raise SeparateGroups
                joint = []
                if left.joint or right.joint:
                    joint = (left.joint or left.lines) + (right.joint or right.lines)
                reading = Reading(left.lines+right.lines,joint)
                break
        if not reading:
            return None
        if len(reading.lines)>MAX_CARDS:
            raise TooManyCards(len(reading.lines))
        group = ""
        if (reading.actors and len(reading.actors)>1
                and all(not PRONOUN.fullmatch(s.split(":")[0]) for s in reading.actors)):
            names = {s.split(":")[0] for s in reading.actors}
            if len(names)==len(reading.actors):
                group = "+".join(sorted(names))
        return Draft(text,"",reading.lines,joint=reading.joint,group=group)

    def conditional(self, text):
        line = compile_rule(self,text)
        return Draft(text,"",[line]) if line else None

    def coordinated(self, text):
        """Return just the shared unary statements, without splitting clauses."""
        if "?" in text or "и" not in text.lower().split():
            return []
        d = self.relation_lists(text)
        if d and len(d.lines)>1 and all(x.startswith(("+ p ","+ !p ")) for x in d.lines):
            return d.lines
        return []

    def example(self, text):
        """A syntax hint only, never injected into memory or feedback."""
        words = re.findall(r"[а-яёa-z]+|\d+", text, re.I)
        if not words:
            return ""
        nouns, predicates = [], []
        for word in words:
            variants = self.morph.parse(word)
            noun = next((p for p in variants if p.is_known and p.tag.POS=="NOUN"
                         and p.tag.case=="nomn"), None)
            if noun:
                nouns.append(self.noun(noun.normal_form))
            elif variants[0].tag.POS in ("VERB","ADJS","PRTS","ADVB"):
                predicates.append(word.lower())
        subject = nouns[0] if nouns else "_"
        value = predicates[-1] if predicates else words[-1].lower()
        sign = "?" if "?" in text else "+"
        kind = "!p" if "не" in text.lower().split() else "p"
        return f"{sign} {kind} {subject} {value}"

    def literal_decode(self, row, ops, output):
        # Morphology must not change the form of a pronoun selected by a pointer.
        result = self.decode(row,ops,output)
        words = self.tokens(row)
        for card,positions in zip(result["cards"],output[1]):
            for slot,pos in zip(("claim","premise"),(0,3)):
                for key,j in (("subject",pos),("value",pos+2)):
                    token = words[positions[j]].lower()
                    if card[slot][key] and PRONOUN.fullmatch(token):
                        card[slot][key] = token
                    elif (card[slot]["kind"]=="RELATION" and card[slot][key]
                          and comparative(self.morph,card[slot]["action"])):
                        # A genitive comparative complement may have been
                        # lemmatised as a singular homonym of a plural-only noun.
                        case="gent" if key=="value" else "nomn"
                        forms=self.morph.parse(token)
                        noun=item_noun(forms,case)
                        if noun and "Pltm" in noun.tag and any(
                                p.tag.POS=="NOUN" and p.tag.case==case and
                                p.normal_form==card[slot][key].lower() for p in forms):
                            card[slot][key]=noun.normal_form
            speaker = words[positions[6]].lower()
            if card["speaker"] and PRONOUN.fullmatch(speaker):
                card["speaker"] = speaker
        return result

    def dated_draft(self, text, previous):
        parts = [timing.extract(t,self.morph) for t in timing.segments(text)]
        if not any(when for _,when in parts):
            return None
        # A question word at the start makes it a question even without "?".
        question = text.endswith("?") or bool(not text.endswith(".") and
            re.match(r"(?:а\s+)?(?:что|кто|где|когда|куда|откуда|кого|на (?:что|кого|ком|ч[её]м)|кому|с кем|чем)\b",parts[0][0].strip().lower()))
        lines,joint = [],[]
        main = None
        for raw,when in parts:
            clause = raw.strip(" .!?,")+("?" if question else ".")
            # An omitted predicate in a parallel clause may be copied only
            # from a single positive unary event. Never copy its time.
            actors = self.noun_list(raw.strip(" .!?").lower().split(),"nomn") if lines else []
            prior = lines[0].split() if len(lines)==1 else []
            if actors and len(actors)==1 and prior[-3:-2]==["p"] and len(prior) in (4,5):
                verb = next((p for p in self.morph.parse(prior[-1]) if p.tag.POS=="VERB"),None)
                if verb and (len(prior)==4 or prior[1].startswith("@")):
                    clause = raw.strip(" .!?")+" "+self.predicate(verb,actors[0])+("?" if question else ".")
            draft = self.draft(clause,previous)
            if not draft.lines or (len(parts)>1 and draft.joint):
                raise IncompleteCard(f"Уточните событие «{raw}».")
            if draft.quantity:
                raise IncompleteCard("Уточните время и количество для одного события.")
            if len(parts)==1:
                main = draft.main_event
            lines.extend(timing.stamp(draft.lines,when))
            joint.extend(timing.stamp(draft.joint,when))
        return Draft(text,previous,lines,joint=joint,main_event=main)

    def draft(self, text, previous):
        # The pointer must not copy a name or a predicate from a previous
        # sentence. Resolve open slots against the full C dialogue instead.
        rule = self.conditional(text)
        if rule:
            return rule
        if re.search(r"\bчтобы\b",text,re.I):
            raise IncompleteCard("Желаемое событие нельзя записать как факт.")
        parts = dialog_clauses.split(self,text)
        if parts:
            if len(parts)>MAX_CARDS:
                raise TooManyCards(len(parts))
            drafts = []
            for part in parts:
                if not part.strip() or "," in part:
                    raise IncompleteCard("Разделите вложенные предложения.")
                item = self.draft(part.strip()+".","")
                if (not item.lines or item.joint or item.parts or any(not re.match(
                        r"^\+ (?:[@%^]\S+ )*!?[prhm] ",x) for x in item.lines)):
                    raise IncompleteCard("Уточните каждую часть предложения.")
                drafts.append(item)
            lines = [line for item in drafts for line in item.lines]
            if len(lines)>MAX_CARDS:
                raise TooManyCards(len(lines))
            return Draft(text,previous,lines,parts=drafts)
        modal = dialog_clauses.modal(self,text)
        if modal:
            return Draft(text,previous,[modal])
        count=dialog_quantity.quantity(self.morph,text)
        if count:
            return Draft(text,previous,[count.line],quantity=count)
        # Resolve qualified comparison endpoints before separating modifiers.
        if re.fullmatch(r"[а-яёА-ЯЁ ]+[.?!]?",text):
            words=text.rstrip(".?!").lower().split()
            if len(words)>=4 and (order:=self.qualified_order(words,text.endswith("?"))):
                return Draft(text,previous,[order])
        core,residual = dialog_modifiers.separate(text,self.morph)
        site=dialog_items.location(self.morph,text)
        if site and len(site[1])==len(residual):
            return Draft(text,previous,[site[0]],residual=residual)
        if residual:
            draft = self.draft(core,previous)
            if (len(draft.lines)!=1 or draft.joint or draft.residual or draft.quantity or not re.fullmatch(
                    r"[+?] (?:[@%^]\S+ |где |когда |во-сколько |куда |откуда |на-ком |на-чём )*!?[prh] .+",draft.lines[0])):
                raise IncompleteCard("Неясно, к какому факту относится описание.")
            draft.text,draft.residual = text,residual
            return draft
        dated = self.dated_draft(text,previous)
        if dated:
            return dated
        pair = dialog_events.gerund(self,text,Reading([],actors=["_"]))
        if pair:
            return Draft(text,previous,pair,main_event=0)
        enriched = dialog_assembly.event(self,text)
        if enriched:
            return Draft(text,previous,[enriched])
        opened = dialog_open.parse(self,text)
        if opened:
            return Draft(text,previous if PRONOUN.search(text) else "",opened)
        relations = self.relation_lists(text, split=True)
        if relations:
            relations.previous = previous if PRONOUN.search(text) else ""
            return relations
        if re.fullmatch(r"[а-яёА-ЯЁ ]+[.!?]?",text):
            state = dialog_assembly.state(self,text.rstrip(".!?").casefold().split(),text.endswith("?"))
            if state:
                return Draft(text,previous,[state])
        return self.pointer(text,previous)

    def pointer(self, text, previous):
        """Obtain an independent reading, without consulting the rule parser."""
        row = dict(text=text, previous="")
        self.tokens(row)
        pronouns = PRONOUN.findall(text.lower())
        context = previous if pronouns else ""
        try:
            self.tokens(dict(text=text, previous=context))
        except ValueError:
            context = ""
        pred = self.extract(self.pair, [row], self.literal_decode)[0][0]
        cards = pred["cards"]
        if pred.get("invalid") or not cards:
            raise IncompleteCard("Не удалось собрать полную карточку. Уточните фразу.")
        question = text.endswith("?") or pred["mode"] == "question"
        mention = pronouns[0] if len(pronouns)==1 and pronouns[0] in (
            "я","ты","мы","вы","он","она","оно","они") else ""
        lines = []
        extensions = pred.get("fields")
        indices,descriptions = [],[]
        for j,c in enumerate(cards):
            a = c["claim"].copy()
            tokens = ["?" if question else "+"]
            if c["time"] >= 0:
                tokens.append("@"+str(c["time"]))
            if extensions is not None:
                words=self.tokens(row)
                ext=dialog_fields.decode(words,extensions[j],self.morph)
                dialog_fields.attach(tokens,a,ext)
                indices.append(ext["rest"])
                descriptions.append(tuple(words[i].lower() for i in ext["rest"]))
            if c["source"] == "RUMOR":
                tokens.append("U")
            if c["source"] == "REPORT":
                tokens.append("R:" + (self.noun(c["speaker"]).split(":")[0] or "<?>"))
            if c["source"] == "CONDITION":
                tokens += ["if", self.atom(c["premise"], tags=False), ">"]
            tokens.append(self.atom(a, mention, c["source"]!="CONDITION"))
            if a["kind"] == "SAID":
                tokens += [">", self.atom(c["premise"], tags=False)]
            lines.append(" ".join(tokens))
        return Draft(text, context, lines, neural=True, field_indices=indices,
                     field_descriptions=descriptions)


def unpack(parts):
    def atom(i):
        return dict(kind=KINDS[int(parts[i])], neg=bool(int(parts[i+1])),
                    subject=parts[i+2].lower(), action=parts[i+3].lower(), value=parts[i+4].lower())
    card = dict(source=SOURCES[int(parts[1])], time=int(parts[2]),
                ref=int(parts[3]), speaker=parts[4].lower(),
                claim=atom(5), premise=atom(10), missing=0)
    if parts[15]:
        card["place"] = dict(relation=parts[15].lower(),object=parts[16].lower())
    if len(parts)>20 and parts[19]:
        card["participant"] = dict(role=parts[19],object=parts[20].lower())
    for i,key in ((17,"when"),(18,"premise_when")):
        if len(parts)>i and parts[i]:
            moment = timing.from_token("@"+parts[i])
            card[key] = moment.fields()
            if key=="when" and ":" in moment.clock:
                h,m = map(int,moment.clock.split(":"))
                card["time"] = 60*h+m
    if len(parts)>21 and parts[21]:
        card["residual"] = []
        for entry in parts[21].split(","):
            slot,sep,word=entry.partition("=")
            card["residual"].append(word if sep else entry)
            if sep:
                card.setdefault("qualifiers",{}).setdefault(slot,[]).append(word)
    if len(parts)>=26:
        for i,key in ((22,"claim"),(24,"premise")):
            for offset,role in enumerate(("subject","value")):
                if parts[i+offset]=="1":
                    card[key][role+"_number"]="plur"
    return int(parts[0]),card


class Backend:
    def __init__(self, exe, trace):
        args = [exe, "dialog", "--wire"] + (["--trace"] if trace else [])
        self.child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      text=True, encoding="utf-8")
        self.trace = trace
        self.event = 0
        self.waiting = False
        import pymorphy3
        self.keys = PredicateKeys(pymorphy3.MorphAnalyzer())
        self.rule_phrases = {}
        self.saved_state = None
        self.surface = {}
        self.calendar = {}
        self.words = Words(self.keys)
        self.evidence = {}
        self.utterances = {}
        self.full = False  # Keep the low-level card API compact. The terminal opts in.
        self.pending_forms = None
        self.records = {}
        self.sources = {}
        self.document = False
        self.proof = []
        self.knowledge = None
        db = Path(os.environ.get("NERVE_KB",Path(exe).resolve().with_name("knowledge.sqlite3")))
        if db.is_file():
            self.knowledge = Knowledge(db)
        self.claims = {}
        self.last_claim = None

    def correction(self, line):
        fields = line.split()
        if len(fields)==3:
            claim = self.last_claim
        elif len(fields)==4 and fields[1].startswith("#") and fields[1][1:].isdecimal():
            claim = self.claims.get(int(fields[1][1:]))
        else:
            return line
        if not claim or claim["kind"] not in ("RELATION","PROPERTY"):
            return line
        kind = CODES[claim["kind"]]
        old,new = fields[-2:]
        if old.lower()==claim["subject"] or (kind=="r" and old.lower()==claim["value"]):
            return line
        predicate = claim["action" if kind=="r" else "value"]
        if self.keys.action(old,kind)==predicate:
            fields[-2:] = [predicate,self.keys.action(new,kind)]
        return " ".join(fields)

    def remember_rule(self, line):
        # Restore the wording of a missing premise in the diagnostic message.
        for atom,key in zip(re.split(r" [&>] "," ".join(line.split()[2:])),
                            re.split(r" [&>] ",self.keys.command(line)[5:])):
            fields = atom.split()
            i = int(fields[0].startswith("@"))
            fields[i+1] = fields[i+1].partition(":")[0]
            if fields[i].lstrip("!") in ("r","h"):
                fields[-1] = fields[-1].partition(":")[0]
            phrase = " ".join(fields)
            canonical = key.split()
            canonical[i+1] = fields[i+1]
            if fields[i].lstrip("!") in ("r","h"):
                canonical[-1] = fields[-1]
            self.rule_phrases[" ".join(canonical)] = phrase

    def explain(self, message):
        prefix,sep,atom = message.rstrip("\n").partition(": ")
        if sep and atom in self.rule_phrases:
            return prefix+sep+self.rule_phrases[atom]+"\n"
        # Each proof row uses the inflections of its own supporting card.
        row = re.match(r"^\s*#([0-9]+) ",message)
        if row:
            forms = self.surface.get(int(row[1]),{})
            words = {key:iter(values) for key,values in forms.items()}
            return re.sub(r"\S+",lambda m: next(words[m[0]],m[0]) if m[0] in words else m[0],message)
        return message

    def send(self, line, residual=(), *, names_only=False):
        # Preview keeps the wording. The wire carries canonical predicates,
        # including for directly typed cards in the encoder interface.
        original = line
        self.proof = []
        self.problem = self.goal = ""
        self.question_card = None
        if line=="/reset":
            self.evidence.clear()
            self.utterances.clear()
            self.records.clear()
            self.sources.clear()
            self.document = False
            self.event = 0
            self.rule_phrases.clear()
            self.surface.clear()
            self.calendar.clear()
            self.claims.clear()
            self.last_claim = None
        if line.startswith("! ") and not self.waiting:
            line = self.correction(line)
        if line=="/begin":
            self.saved_state = (self.rule_phrases.copy(), self.claims.copy(),
                                self.last_claim, self.surface.copy(), self.records.copy(),
                                self.evidence.copy(),self.utterances.copy(),self.sources.copy())
        if line=="/rollback" and self.saved_state is not None:
            (self.rule_phrases,self.claims,self.last_claim,self.surface,self.records,
             self.evidence,self.utterances,self.sources) = self.saved_state
        if line in ("/commit","/rollback","/reset"):
            self.saved_state = None
        if line.startswith(("+ ","? ")):
            line = self.keys.command(line)
            # Only a bare present-state question may request dated evidence.
            # Use the conversation date, even when the host clock differs.
            if (re.fullmatch(r"\? p \S+ pass/\S+",line)
                    and "/" not in original.split()[-1]):
                line = "? asof/"+timing.TODAY.isoformat()+"/-/- "+line[2:]
            if re.fullmatch(r"\? когда r \S+ (?:сделать|делать) это",line):
                fields = line.split()
                fields[-2] = "event/"+str(self.event)
                line = " ".join(fields)
        # A choice of antecedent is not a new assertion. Keep the original
        # verb form for that turn even if the final input is just a name.
        source = self.pending_forms if self.waiting else original
        wire = line
        if residual:
            wire = line[:2]+"~"+",".join(residual)+" "+line[2:]
            if len(wire.encode())>=2047:
                raise ValueError("Слишком длинное описание.")
        self.child.stdin.write(wire+"\n")
        self.child.stdin.flush()
        output, applied = [], []
        support = {}
        for s in self.child.stdout:
            if s.startswith("\x1fend\t"):
                self.waiting = int(s.split("\t")[1]) != 0
                self.pending_forms = source if self.waiting else None
                for idx,card in applied:
                    self.last_claim = card["claim"]
                    if idx:
                        self.utterances.pop(idx,None)
                        self.sources.pop(idx,None)
                        self.records[idx] = card
                        self.claims[idx] = self.last_claim
                        forms = {}
                        for key,word in zip(line.split(),original.split()):
                            if key!=word:
                                forms.setdefault(key,[]).append(word)
                        if original.startswith("! "):
                            forms = {**self.surface.get(idx,{}),**forms}
                        self.surface[idx] = forms
                if applied and original.startswith("+ if "):
                    self.remember_rule(original)
                return "".join(output), applied
            if s.startswith("\x1fsupport\t"):
                idx,*path = map(int,s.split()[1:])
                support[idx] = path
            elif s.startswith("\x1fanswers\t"):
                used = []
                output.insert(0,dialog_open.render(s,self.keys.morph,self.calendar,self.utterances,used,names_only=names_only,records=self.records))
                self.proof = [i for idx in used for i in support.get(idx,[idx])]
            elif s.startswith("\x1fproof"):
                self.proof = [int(i) for i in s.split()[1:]]
            elif s.startswith("\x1fconflict"):
                self.problem = "Есть доказательства и за, и против."
            elif s.startswith("\x1flimit"):
                self.problem = "Поиск доказательства не завершён."
            elif s.startswith("\x1fcard\t"):
                parts = s.rstrip("\n").split("\t")[1:]
                applied.append(unpack(parts))
                if self.full:
                    idx = int(parts[0])
                    wording = self.words.record(parts,source or original,self.surface.get(idx,{}))
                    if parts[21]:
                        detail = " ".join(applied[-1][1]["residual"])
                        wording += " (с уточнением «"+detail+"»)"
                    if idx:
                        self.evidence[idx] = wording
                    else:
                        self.goal = wording
                        self.question_card = applied[-1][1]
            else:
                output.append(self.explain(s))
        raise RuntimeError("Процесс nerve завершился")

    def direct_reason(self):
        """One exact conversational fact, possibly refuting the question.
        A single supporting ID can also be an inference, e.g. inverse order."""
        if len(self.proof)!=1 or not self.question_card:
            return None
        idx = self.proof[0]
        fact = self.records.get(idx)
        if idx in self.sources or not fact or fact["source"]!="FACT" or idx not in self.evidence:
            return None
        def key(card):
            return {**{k:v for k,v in card.items() if k!="residual"},"claim":{**card["claim"],"neg":False}}
        if key(fact)!=key(self.question_card):
            return None
        original = self.utterances.get(idx)
        if original:
            return "Ты это говорил: «"+original.rstrip(".")+"»."
        return "Ты это говорил: "+self.evidence[idx]+"."

    def citations(self, ids):
        refs = dict.fromkeys(self.sources[i] for i in ids if i in self.sources)
        return "".join("Источник — "+src.cite()+"\n" for src in refs)

    def answer_text(self, out, question):
        answer = self.explanation(out,question)
        if self.waiting or not answer.strip() or answer.startswith("неизвестно"):
            return answer
        return answer+self.citations(self.proof)

    def explanation(self, out, question):
        """Format each result before a subsequent command can replace its proof."""
        if not self.full or self.trace or not out.strip() or self.waiting:
            return out
        answer = out.splitlines()[0]
        if answer=="неизвестно":
            if self.problem:
                detail = self.problem
            elif not self.goal:
                detail = "Не удалось определить, о ком или о чём речь."
            else:
                goal = self.goal
                if dialog_open.PREFIX.intersection(question.split()):
                    goal = self.words.line(question)
                detail = self.words.missing(out,goal)
            return answer+"\n"+detail+"\n"
        if answer in ("да","нет") or answer.startswith("да ("):
            if self.problem or not self.proof or any(i not in self.evidence for i in self.proof):
                return "неизвестно\n"+(self.problem or "Нет полного доказательства.")+"\n"
            facts = list(dict.fromkeys(self.evidence[i] for i in self.proof))
            return answer+"\n"+(self.direct_reason() or self.words.reason(facts))+"\n"
        return out

    def validate(self, lines):
        if not 1<=len(lines)<=MAX_CARDS or any(not x.startswith(("+ ", "? ")) for x in lines):
            raise ValueError(f"Нужно от 1 до {MAX_CARDS} карточек с + или ?.")
        if len({x[0] for x in lines})!=1:
            raise ValueError("Разделите вопросы и сообщения.")
        for i,cmd in enumerate(lines, 1):
            if len(cmd.encode())>=2047:
                raise ValueError("Слишком длинная карточка.")
            canonical = self.keys.command(cmd)
            if (any(mark in cmd for mark in ("<?>","<turn>","<null>")) or self.send("/check " + cmd)[0].strip()!="OK" or
                    (canonical!=cmd and self.send("/check " + canonical)[0].strip()!="OK")):
                raise ValueError(f"Проверьте тип и поля карточки №{i}.")

    def close(self):
        if self.knowledge:
            self.knowledge.close()
        self.child.stdin.close()
        self.child.stdout.close()
        return self.child.wait()


@dataclass
class Draft:
    text: str
    previous: str
    lines: list
    edited: bool = False
    applied: list = field(default_factory=list)
    saved_id: str = ""
    example: str = ""
    editing: bool = False
    failure: ValueError | str | None = None
    blocked: bool = False
    joint: list = field(default_factory=list)
    guard: CardGuard = None
    clarification: str = ""
    bound: list = field(default_factory=list)
    links: list = field(default_factory=list)
    ambiguous: timing.AmbiguousHour = None
    quiet: bool = False
    main_event: int | None = None
    neural: bool = False
    selected: bool = False
    residual: tuple = ()
    attached: tuple = ()
    quantity: dialog_quantity.Quantity | None = None
    parts: list = field(default_factory=list)

    group: str = ""
    field_indices: list = field(default_factory=list)
    field_descriptions: list = field(default_factory=list)

    def descriptions(self,wire=False):
        if self.quantity and self.quantity.numeral:
            q=self.quantity
            return [("count="+q.numeral,"unit="+q.surface) if wire else (q.numeral,q.surface)]
        if any(self.field_descriptions):
            return self.field_descriptions
        if not self.parts:
            return [(self.attached if wire and self.attached else self.residual)]*len(self.lines)
        return [rest for part in self.parts for rest in part.descriptions(wire)]

    def error(self, message):
        # Keep the last valid draft for editing but never commit it by accident.
        self.blocked = True
        self.failure = message
        if not self.editing and not isinstance(message,timing.AmbiguousHour):
            print(UNSUPPORTED)
            return
        if isinstance(message, IncompleteCard):
            if isinstance(message,timing.AmbiguousHour):
                self.ambiguous = message
            self.clarification = str(message)
            print(self.clarification)
            if self.ambiguous:
                print("Укажите часть дня или точное время. Для отмены ответьте «нет».")
                return
            print("Уточните формулировку. Как записать эту фразу целиком?")
            print("Введите её заново, исправьте карточки или ответьте «нет».")
            return
        print("Ошибка формата.", message)
        if self.example:
            print("Пример для вашей фразы")
            print(self.example)
        print("Введите исправленную строку или «нет».")

    def preview(self, backend, lines, edited=False, replacements=(), *, show=True):
        bound,links = bind_rule(self.text,lines,self.guard) if self.guard else (lines,[])
        if self.parts:
            backend.validate(lines)
            if len(lines)!=sum(len(part.lines) for part in self.parts):
                raise IncompleteCard("Проверьте число карточек в каждой части.")
            offset = 0
            for part in self.parts:
                end = offset+len(part.lines)
                part.guard = self.guard
                part.preview(backend,lines[offset:end],edited,replacements,show=False)
                offset = end
        elif self.guard:
            backend.validate(bound)
            core = self.text
            if self.quantity:
                if (self.quantity!=dialog_quantity.quantity(self.guard.morph,self.text)
                        or lines!=[self.quantity.line]):
                    raise IncompleteCard("Проверьте число и предмет.")
                if self.quantity.numeral:
                    core=self.quantity.core
            if any(self.field_descriptions):
                if len(lines)!=len(self.field_descriptions) or self.residual:
                    raise IncompleteCard("Уточните, к чему относится описание.")
                core=dialog_fields.check_text(core,self.field_indices,self.field_descriptions)
                for line,rest in zip(lines,self.field_descriptions,strict=True):
                    if rest:
                        backend.validate([line[:2]+"~"+",".join(rest)+" "+line[2:]])
            if self.residual:
                removed=[]
                core,rest = dialog_modifiers.separate(self.text,self.guard.morph,removed)
                if (rest!=self.residual or len(lines)!=1 or not re.fullmatch(
                        r"[+?] (?:[@%^]\S+ |где |когда |во-сколько |куда |откуда |на-ком |на-чём )*!?[prh] .+",lines[0]) or
                        len((lines[0]+",".join(rest)).encode())>2040):
                    raise IncompleteCard("Не удалось сохранить описание.")
                if "не" in core.casefold().split() and (
                        len(rest)!=1 or rest[0].casefold() not in ("ещё","еще") or
                        not re.search(r" ![pr] ",lines[0])):
                    raise IncompleteCard("Потеряно отрицание при уточнении.")
                self.attached=dialog_modifiers.attach(self.text,lines[0],rest,removed,self.guard.morph)
                if len(",".join(self.attached).encode())>=288:
                    raise IncompleteCard("Слишком длинное описание.")
            self.guard.check(core,lines,edited=edited,replacements=replacements)
        if not edited:
            missing = set(PRONOUN.findall(self.text.lower())) - set(PRONOUN.findall(" ".join([*lines,*self.residual]).lower()))
            if missing:
                raise IncompleteCard("Потеряно местоимение «" + "», «".join(sorted(missing)) + "».")
        if not self.guard:
            backend.validate(lines)
        self.clarification = ""
        self.ambiguous = None
        if edited:
            self.joint = []
        self.lines = lines
        self.bound = bound if links else []
        self.links = links
        if not self.example or edited:
            self.example = " ; ".join(lines)
        self.failure = None
        self.blocked = False
        self.edited |= edited
        if show:
            self.show()

    def show(self):
        if self.quiet and not self.editing and not self.joint:
            return
        if not self.editing:
            if self.joint:
                print("Они действовали каждый по отдельности или вместе? Ответьте «каждый» или «вместе».")
            else:
                print("Подтвердить? да / нет  ·  /edit для проверки")
            return
        if self.joint:
            print("Как понимать общее действие?")
            print(f"1 — каждый по отдельности ({len(self.lines)})")
            print("\n".join(self.lines))
            print(f"2 — вместе, одной группой ({len(self.joint)})")
            print("\n".join(self.joint))
            print("Выберите «каждый» или «вместе». Можно ввести свои карточки или «нет».")
            return
        print("Карточка" if len(self.lines)==1 else "Карточки")
        print("\n".join(self.lines) or "Нет разбора.")
        for i,rest in enumerate(self.descriptions(),1):
            if rest:
                print("Остаток"+(f" №{i}" if self.parts else "")+" · "+", ".join(rest))
        if self.links:
            print(", ".join(self.links))
        print("Подтвердить? да / нет / исправленная карточка")

    def select(self, together, backend):
        selected = self.joint if together else self.lines
        # A group key may exceed the C word size even though each individual fits.
        backend.validate(selected)
        if self.guard:
            self.guard.check(self.text,selected)
        self.clarification = ""
        self.lines = selected
        self.joint = []
        self.example = " ; ".join(selected)
        self.blocked = False
        self.show()

    def edit(self, line, encoder, backend):
        replacements = []
        m = REPLACE.fullmatch(line)
        if m or line.startswith("! "):
            if self.joint:
                raise ValueError("Сначала выберите «каждый» или «вместе».")
            if not m and len(line.split())!=3:
                raise ValueError("После ! нужны старое и новое значения.")
            old, new = m.groups() if m else line[2:].split()
            items = [cmd.split() for cmd in self.lines]
            hits = [(cmd, i) for cmd in items for i,w in enumerate(cmd)
                    if i>=2 and w.split(":")[0].casefold()==old.casefold()]
            if len(hits)!=1:
                raise ValueError("Укажите карточку целиком.")
            cmd, i = hits[0]
            cmd[i] = new
            replacements.append((old.partition(":")[0],new.partition(":")[0]))
            lines = [" ".join(cmd) for cmd in items]
        else:
            lines = [x.strip() for x in line.split(";")]
        self.preview(backend, [tag_fields(x, encoder) for x in lines], edited=True, replacements=replacements)
        if not replacements:
            self.main_event = None

    def lexical_cards(self, cards):
        """Undo dialogue resolution only in the feedback copy of simple atoms."""
        wanted = set(PRONOUN.findall(self.text.lower()))
        if not wanted:
            return True
        seen = set()
        for cmd,card in zip(self.lines,cards):
            words = cmd.lower().split()
            i = 1
            while i<len(words) and (words[i].startswith(("@","%","^","r:")) or words[i] in ("u","где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём")):
                i += 1
            if i>=len(words) or words[i].lstrip("!") not in ("p","h","m","r"):
                return False
            atom = card["claim"].copy()
            for key,word in (("subject",words[i+1]),("value",words[-1])):
                token = word.partition(":")[0]
                if token in wanted:
                    atom[key] = token
                    seen.add(token)
            card["claim"] = atom
        return wanted==seen

    def save(self):
        # References in a training row are local to that row, not session IDs.
        index = {i:k+1 for k,(i,_) in enumerate(self.applied) if i}
        cards = [dict(c, ref=index.get(c["ref"], 0)) for i,c in self.applied]
        compound = any(c["source"]=="CONDITION" and c["ref"] for _,c in self.applied)
        target = FEEDBACK
        mode = "question" if self.applied[0][0]==0 else "statement"
        for k,c in enumerate(cards):
            if c["ref"]:
                first = cards[c["ref"]-1]
                if (c["ref"]>k or first["source"]!="REPORT" or
                        first["claim"]!=c["premise"] or first["speaker"]!=c["speaker"]):
                    raise ValueError("Нарушена связь между сообщением и цитатой.")
        row = dict(id="dialog-"+uuid.uuid4().hex, text=self.text, previous=self.previous,
                   mode=mode, cards=cards, refs=[], group="dialog", typo=False,
                   commands=self.lines)
        if not self.lexical_cards(cards):
            # Explicit replacements of pronouns are dialogue annotations.
            target = FEEDBACK.with_suffix(".context.jsonl")
            row["format"] = "dialog-context"
        elif any("participant" in c for c in cards):
            target = FEEDBACK.with_suffix(".participants.jsonl")
            row["format"] = "dialog-participant"
        elif any("when" in c or "premise_when" in c for c in cards):
            target = FEEDBACK.with_suffix(".time.jsonl")
            row["format"] = "dialog-time"
        elif any("place" in c for c in cards):
            # The frozen network has no place head. Preserve its full target.
            target = FEEDBACK.with_suffix(".places.jsonl")
            row["format"] = "dialog-place"
        elif len(cards)>MODEL_SLOTS or any("+" in c["claim"]["subject"] for c in cards):
            # Preserve the entire correction; the frozen network has only
            # three slots and cannot point at a synthetic group name.
            target = FEEDBACK.with_suffix(".lists.jsonl")
            row["format"] = "dialog-list"
        if any(x.startswith("? ") and dialog_open.TARGETS.intersection(x.split()) for x in self.lines):
            target = FEEDBACK.with_suffix(".open.jsonl")
            row["format"] = "dialog-open"
        if compound:
            # Current heads cannot label AND_PART. Keep the complete commands
            # separately, never train on a rule silently reduced to one premise.
            target = FEEDBACK.with_suffix(".rules.jsonl")
            row.pop("cards")
            row["format"] = "dialog-rule"
        if self.saved_id:
            row["supersedes"] = self.saved_id
        raw = (json.dumps(row, ensure_ascii=False, separators=(",",":"))+"\n").encode()
        fd = os.open(target, os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd,"ab",buffering=0) as f:
            if f.write(raw)!=len(raw):
                raise OSError("Неполная запись.")
        self.saved_id = row["id"]
        print("Исправление сохранено.")


def tag_fields(line, encoder):
    """Manual edits keep explicit labels, otherwise infer noun gender."""
    words = line.split()
    i = 1
    while i<len(words) and (words[i].startswith(("@","%","^","R:")) or words[i] in ("U","где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём")):
        i += 1
    if i+2<len(words) and words[i].lstrip("!") in ("p","h","m","r","s"):
        words[i+1] = encoder.noun(words[i+1])
        if words[i].lstrip("!") in ("h","r"):
            words[-1] = encoder.noun(words[-1])
    return " ".join(words)


class Session:
    self_description=True

    def __init__(self, backend, auto=False):
        self.backend = backend
        self.auto = auto  # answer questions without asking "Подтвердить?"
        self.rules_first = os.environ.get("NERVE_RULES_FIRST") == "1"
        self.encoder = None
        self.guard = None
        self.reset()

    def reset(self):
        self.draft = self.rejected = self.resolving = self.last = None
        self.choices = None
        self.gap = False
        self.clarifying = None
        self.role_event = 0
        self.history = {}
        self.report = None
        self.previous = ""

    def mark_gap(self, text=""):
        self.gap = True
        # An unanswered question cannot supersede a confirmed event. Keep
        # the independent clarification guard for third-person pronouns.
        draft = self.resolving or self.draft
        if draft and draft.lines:
            question = draft.lines[0].startswith("? ")
        else:
            text = draft.text if draft else text
            question = text.endswith("?") or text.startswith("? ")
        if not question:
            self.role_event = 0
            self.backend.event = 0

    def check_gap(self, commands, manual=False):
        if not self.gap:
            return False
        pending = Clarification(commands.copy(),manual)
        if not pending.prompt(self.backend.keys.morph):
            return False
        self.clarifying = pending
        return True

    def reject(self, error):
        d = self.draft
        d.error(error)
        if not d.editing and not d.ambiguous:
            # An unsupported phrase must not consume the next utterance as an edit.
            self.mark_gap()
            self.rejected,self.draft = d,None

    def cancel(self):
        current = self.resolving or self.draft
        if current:
            self.mark_gap()
            current.editing = False
            self.rejected = current
        self.choices = None
        self.clarifying = self.resolving = self.draft = None
        out,_ = self.backend.send("/cancel")
        print(out,end="")
        if current:
            print("Отменено.")

    def display(self, out, draft):
        if draft and not draft.editing and not self.backend.trace:
            out = plain_result(out)
        print(out,end="")

    def confirm(self, resolved=None):
        d = self.draft
        if d.blocked:
            if d.ambiguous:
                d.error(d.ambiguous)
            else:
                self.reject(IncompleteCard(d.clarification) if d.clarification else "Сначала исправьте карточку.")
            return
        if d.joint:
            print("Сначала выберите «каждый» или «вместе».")
            return
        commands = resolved or d.bound or d.lines
        if not resolved and any("grnd/" in x for x in commands) and any(" _ " in x for x in commands):
            self.clarifying = Clarification(commands.copy(),actor=True)
            self.clarifying.prompt(self.backend.keys.morph)
            return
        if not resolved and self.check_gap(commands):
            return
        if not resolved:
            selection = (coordinated_subject(commands,self.backend,self.history)
                         or actor_subject(commands,self.backend))
            if selection is not None:
                pronoun,people = selection
                if len(people)!=1 or not people[0][1]:
                    self.clarifying = Clarification(commands.copy(),people=tuple(n for n,_ in people))
                    self.clarifying.prompt(self.backend.keys.morph)
                    return
                # Bind only the subject. C still resolves object pronouns.
                actor = people[0][0] + (":мн" if "+" in people[0][0] else "")
                commands = [re.sub(rf"(?<=[pr] ){pronoun}(?::\S+)?(?= )",lambda _:actor,line)
                            for line in commands]
        multi = len(d.lines)>1
        if multi:
            self.backend.send("/begin")
        messages = []
        d.applied = []
        for cmd,rest in zip(commands,d.descriptions(wire=True),strict=True):
            names_only = (cmd.startswith("? m кто ") and
                          bool(dialog_assembly.naming(self.backend.keys.morph,d.text)))
            out, records = self.backend.send(cmd,rest,names_only=names_only)
            if cmd.startswith("?") and not d.editing:
                out = self.backend.answer_text(out,cmd)
                if self.backend.full and d.residual and out.startswith("неизвестно\n") and not self.backend.problem:
                    out = "неизвестно\nНет подтверждения с уточнением «"+" ".join(d.residual)+"».\n"
            if self.backend.waiting and not multi:
                if (not d.editing and not self.gap and cmd.startswith("? ")
                        and self.backend.send("/unproven")[0].strip()=="EMPTY"):
                    self.backend.send("/cancel")
                    self.draft = None
                    print("неизвестно")
                    if self.backend.full:
                        print("Ни для одного из возможных участников нет ответа на вопрос «"+d.text.rstrip(" ?")+"?».")
                    return
                self.resolving, self.draft = d, None
                print(out, end="")
                return
            if len(records)!=1:
                self.mark_gap()
                if "Память заполнена" in out:
                    self.draft = None
                if multi:
                    self.backend.send("/rollback")
                    if "Память заполнена" in out:
                        print("Память заполнена. Всё предложение отклонено.")
                        return
                    print("Набор не принят. Уточните поля всех карточек." if d.editing else "Уточните участников каждого действия отдельно.")
                else:
                    self.display(out,d)
                    if out.startswith("неизвестно"):
                        self.rejected,self.draft=d,None
                return
            if multi and cmd.startswith("?"):
                out = (cmd+" → " if d.editing else str(len(messages)+1)+". ") + out
            messages.append(out)
            d.applied.extend(records)
        if multi:
            self.backend.send("/commit")
        self.draft = None
        self.display("".join(messages),d)
        self.accepted(d)

    def accepted(self, d):
        self.gap = False
        self.previous = d.text
        self.last = d
        if d.applied and d.applied[0][0]:
            self.backend.event = dialog_events.focus(d,self.backend.keys.morph)
            # A bare role question must refer to a unique confirmed event.
            ids = [i for i,c in d.applied if "participant" in c and c["source"]=="FACT"
                   and not c["claim"]["neg"]]
            self.role_event = ids[0] if len(ids)==1 else 0
        for i,_ in d.applied:
            if i:
                self.history[i] = d
                # Only cite an exact, self-contained utterance. After a correction,
                # a choice or reference binding use the current resolved fact.
                if (len(d.applied)==1 and not d.edited and not d.selected
                        and not any(x.lower() not in ("я","ты","мы","вы") for x in PRONOUN.findall(d.text))
                        and " _" not in d.lines[0]):
                    self.backend.utterances[i] = d.text
                    if self.backend.records[i].get("residual"):
                        self.backend.evidence[i] = d.text.rstrip(".!")
                self.backend.calendar[i] = dialog_open.date_words(d.text,self.backend.keys.morph)
        if d.edited:
            try:
                d.save()
            except (OSError,ValueError) as error:
                print("Ответ принят. Исправление не записано.",error)

    def manual(self, line, correction):
        was_waiting = self.backend.waiting
        target = self.last
        if correction and line.startswith("! #"):
            key = line.split()[1][1:]
            target = self.history.get(int(key)) if key.isdecimal() else None
        if correction and target and self.encoder and not was_waiting:
            m = REPLACE.fullmatch(line)
            fields = line.split()
            if m or len(fields) in (3,4):
                old,new = m.groups() if m else fields[-2:]
                # Apply the same spelling and gender convention as for a draft.
                old = self.encoder.noun(old).split(":")[0]
                idx = target.applied[-1][0]
                if not m and len(fields)==4 and fields[1][1:].isdecimal():
                    idx = int(fields[1][1:])
                a = next((c["claim"] for i,c in target.applied if i==idx), None)
                if a and (a["subject"]==old.lower() or
                          (a["kind"] in ("HAS","RELATION") and a["value"]==old.lower())):
                    new = self.encoder.noun(new)
                line = " ".join(["!"]+([] if m else fields[1:-2])+[old,new])
        out, records = self.backend.send(line)
        if was_waiting and self.resolving and self.resolving.lines[0].startswith("?"):
            out = self.backend.answer_text(out,self.resolving.lines[0])
        elif records and not records[0][0] and not out.startswith("неизвестно"):
            out += self.backend.citations(self.backend.proof)
        self.display(out,self.resolving if was_waiting else target if correction else None)
        if was_waiting:
            if not self.backend.waiting:
                d,self.resolving = self.resolving,None
                if d and records:
                    d.applied = records
                    self.accepted(d)
                else:
                    self.last = None
            return
        if correction and target and records:
            key,card = records[0]
            for j in reversed(range(len(target.applied))):
                i = target.applied[j][0]
                if i==key:
                    target.applied[j] = (key,card)
                    target.lines[j] = line
                    target.edited = True
                    self.accepted(target)
                    return
        if records:
            if records[0][0]:
                self.role_event = records[0][0]
                self.backend.event = 0
            self.gap = False
            self.last = None
            self.previous = ""

    def unproven_variants(self, drafts):
        if self.gap or self.backend.trace:
            return False
        for draft in drafts:
            draft.guard = self.guard
            draft.preview(self.backend,draft.lines,show=False)
        return dialog_readings.no_answer(self.backend,drafts)

    def unanswered_hour(self, line, error):
        if not isinstance(error,timing.AmbiguousHour) or not line.endswith("?"):
            return False
        try:
            options = [error.clarify(line,f"{h:02d}:00") for h in (error.hour,error.hour+12)]
            if not all(options):
                return False
            return self.unproven_variants([self.encoder.draft(t,self.previous) for t in options])
        except (ValueError,IndexError,AssertionError):
            return False

    def preview_input(self):
        """In rules-first mode, retry a rejected simple draft at most once."""
        d = self.draft
        try:
            d.preview(self.backend,d.lines,show=False)
        except ValueError as original:
            # Never override a request for a choice or salvage just one
            # clause of a compound statement. Keep the original diagnostic.
            if (not self.rules_first or d.neural or d.joint or d.parts or
                    len(d.lines)!=1 or " > " in d.lines[0] or
                    not hasattr(self.encoder,"pointer")):
                raise
            try:
                other = self.encoder.pointer(d.text,self.previous)
                if (len(other.lines)!=1 or other.lines[0][:1]!=d.lines[0][:1]
                        or " > " in other.lines[0]):
                    raise original
                other.guard = d.guard
                other.preview(self.backend,other.lines,show=False)
            except (ValueError,IndexError,AssertionError,RuntimeError):
                raise original from None
            other.quiet = d.quiet
            self.draft = other

    def compare(self, draft):
        """Only offer plausible readings that can change a confident answer."""
        if draft.joint or any(draft.descriptions()) or draft.parts or not self.encoder:
            return False
        first = draft.bound or draft.lines
        words = self.backend.words
        candidates = []
        if len(first)==1:
            reverse = dialog_readings.reversed_roles(draft.text,first[0],words.morph)
            if reverse:
                candidates.append(Draft(draft.text,draft.previous,[reverse]))
        if not self.rules_first and not draft.neural and hasattr(self.encoder,"pointer"):
            try:
                candidates.append(self.encoder.pointer(draft.text,self.previous))
            except (ValueError,IndexError,AssertionError,RuntimeError):
                pass
        for other in candidates:
            try:
                other.guard = self.guard or CardGuard(self.encoder.morph)
                other.preview(self.backend,other.lines,show=False)
                second = other.bound or other.lines
                if not dialog_readings.plausible(draft.text,first,second,words):
                    continue
                options = [words.description(lines) for lines in (first,second)]
                if options[0]!=options[1] and dialog_readings.different_outcome(self.backend,first,second):
                    break
            except (ValueError,IndexError,AssertionError,StopIteration):
                continue
        else:
            return False
        self.draft = draft
        self.choices = other
        print("Что вы имели в виду?")
        for i,label in enumerate(options,1):
            print(f"{i}. {label}")
        print("Выберите 1 или 2. Для отмены ответьте «нет».")
        return True

    def choose(self, reply):
        if reply not in ("1","2","первый","второй"):
            print("Выберите 1 или 2. Для отмены ответьте «нет».")
            return
        other = self.choices
        self.choices = None
        if reply in ("2","второй"):
            self.draft = other
        self.draft.selected = True
        if self.draft.joint:
            self.draft.show()
        else:
            self.confirm()

    def handle(self, line):
        line = line.strip()
        if line=="/quit":
            return False
        if line=="/reset":
            self.reset()
            out,_ = self.backend.send(line)
            print(out,end="")
            return
        if line=="/help":
            print(HELP)
            return
        pending = self.draft or self.clarifying or self.resolving or self.backend.waiting
        if line=="/load" or line.startswith("/load "):
            if pending or self.choices:
                print("Сначала завершите текущую реплику или введите /cancel.")
                return
            name=line[5:].strip()
            if len(name)>=2 and name[0] in ("'",'"') and name[-1]==name[0]:
                name=name[1:-1]
            dialog_document.load(self,name)
            return
        if line=="/skipped":
            if not self.report or not self.report.skipped:
                print("Нет пропущенных предложений.")
            else:
                for src,reason,detail in self.report.skipped:
                    print(src.cite(), "·", reason,detail)
            return
        if line=="/cancel" or not line or (pending and line.casefold().rstrip(".!") in ("нет","н","no","n")):
            self.cancel()
            return
        if any(ord(c)<32 for c in line) or len(line.encode())>=2047:
            if self.draft:
                self.reject("Слишком длинная строка или управляющий символ.")
            else:
                print(UNSUPPORTED)
            return
        if self.choices:
            if line=="/edit" or line.startswith("/edit "):
                self.choices = None
            else:
                self.choose(line.casefold())
                return
        if line=="/edit" and (self.resolving or self.clarifying):
            self.backend.send("/cancel")
            self.draft = self.resolving or self.draft
            self.resolving = self.clarifying = None
        if self.clarifying:
            pending = self.clarifying
            if not pending.answer(line,self.backend,self.encoder):
                pending.prompt(self.backend.keys.morph)
                return
            if pending.prompt(self.backend.keys.morph):
                return
            self.clarifying = None
            if pending.manual:
                self.manual(pending.commands[0],False)
            else:
                self.confirm(pending.commands)
            return
        correction = line.startswith("! ") or bool(REPLACE.fullmatch(line))
        if self.backend.waiting:
            if self.resolving and not correction:
                line = line.rstrip(".")
                if line and not line.startswith("="):
                    line = self.encoder.noun(line).split(":")[0]
            if line:
                self.manual(line, correction)
            return
        if line=="/edit" or line.startswith("/edit "):
            if not self.draft:
                self.draft,self.rejected=self.rejected,None
            if not self.draft:
                print("Пока нечего исправлять.")
                return
            self.draft.editing = True
            if line=="/edit":
                if self.draft.blocked:
                    self.draft.error(self.draft.failure or "Сначала исправьте карточку.")
                else:
                    self.draft.show()
                return
            line=line[6:].strip()
        if self.draft:
            reply = line.casefold()
            if self.draft.joint and reply in ("1","каждый","по отдельности","отдельно","2","вместе"):
                try:
                    self.draft.select(reply in ("2","вместе"), self.backend)
                except ValueError as error:
                    self.reject(error)
            elif reply in ("да","д","yes","y","ок"):
                self.confirm()
            elif self.draft.clarification and not correction and not line.startswith(("+","?","!","/")):
                # A clarification is a fresh utterance. The rejected reading
                # has never touched dialogue memory or the correction journal.
                if self.draft.ambiguous:
                    replacement = self.draft.ambiguous.clarify(self.draft.text,line)
                    if replacement:
                        line = replacement
                    elif len(line.split())<=2:
                        self.draft.error(self.draft.ambiguous)
                        return
                if not self.draft.ambiguous:
                    self.mark_gap()
                self.draft = None
                self.handle(line)
            elif not self.draft.editing:
                print("Ответьте «да» или «нет». Для исправления введите /edit.")
            else:
                try:
                    self.draft.edit(line,self.encoder,self.backend)
                except ValueError as error:
                    self.reject(error)
            return
        self.rejected = None
        if line in ("+","?","=","!"):
            print(UNSUPPORTED)
            return
        if line.split()[0] in ("+","?","!","=") or correction:
            if line.split()[0] in ("+","?") and self.backend.send("/check "+line)[0].strip()=="OK":
                if self.guard is None:
                    import pymorphy3
                    self.guard = CardGuard(pymorphy3.MorphAnalyzer())
                try:
                    self.guard.check("",[line])
                except IncompleteCard as error:
                    self.mark_gap()
                    print(error, "Уточните карточку и введите её заново.")
                    return
                if self.check_gap([line],manual=True):
                    return
            self.manual(line,correction)
            return
        kb = self.backend.knowledge
        if kb and line.startswith("/find "):
            results = list(kb.search(line[6:].strip()))
            for a,k,p,b,guid in results:
                print(a,p or ("⊆" if k=="b" else "→"),b,"· Wikidata",guid.split("$")[0])
            if not results:
                print("неизвестно")
            return
        self.phrase(line)

    def phrase(self, line, *, importing=False):
        kb = self.backend.knowledge
        if kb and (parsed:=kb.parse(line)):
            query,ask = parsed
            if importing and ask:
                return
            if query.mode=="check":
                self.draft = Draft(line,"",[query.command("?" if ask else "+")])
                try:
                    self.draft.preview(self.backend,self.draft.lines,show=False)
                except ValueError as error:
                    self.reject(error)
                    return
                # This grammar requires an explicit country/capital or class
                # construction. A pointer cannot change that semantic role.
            if ask:
                self.draft = None
                print(kb.answer(query,self.backend))
            else:
                self.draft.show()
            return
        if line.startswith("/") or line.casefold() in ("да","нет"):
            print("Введите фразу или /help.")
            return
        role = dialog_open.ROLES.get(line.casefold().rstrip(" ?"))
        if role:
            if importing:
                return
            out,_ = self.backend.send(f"/role {self.role_event} {role}")
            if self.backend.full and out.strip()=="неизвестно":
                out += "Нет подтверждённого события с ответом на вопрос «"+line.rstrip(" ?")+"?».\n"
            print(out+self.backend.citations(self.backend.proof),end="")
            return
        reply = direct_reply(line,self.backend.keys.morph,self_description=self.self_description)
        if reply:
            print(reply)
            return
        if self.encoder is None:
            try:
                self.encoder = Encoder()
            except (ImportError,OSError,RuntimeError) as error:
                print("Не удалось загрузить локальный encoder.",error)
                return
        try:
            nominal = dialog_assembly.nominal(self.encoder,line) or dialog_nominals.parse(self.encoder,line)
            job = dialog_assembly.occupation(self.encoder,line) if not nominal else None
            self.draft = (Draft(line,self.previous,[nominal]) if nominal else
                          Draft(line,self.previous,job) if job else self.encoder.draft(line,self.previous))
            if self.guard is None:
                self.guard = CardGuard(self.encoder.morph)
            self.draft.guard = self.guard
        except IncompleteCard as error:
            if self.guard is None:
                self.guard = CardGuard(self.encoder.morph)
            if self.unanswered_hour(line,error):
                print("неизвестно")
                if self.backend.full:
                    print("Нет ответа ни для одного из двух вариантов времени.")
                return
            self.draft = Draft(line,"",[],guard=self.guard)
            self.reject(error)
            return
        except SeparateGroups:
            self.mark_gap(line)
            print("Разделите действия двух групп на две фразы.")
            return
        except TooManyCards as error:
            self.mark_gap(line)
            print("Слишком много действий. Разделите фразу.")
            return
        except ValueError:
            self.mark_gap(line)
            print(UNSUPPORTED)
            return
        except (IndexError, AssertionError, RuntimeError) as error:
            self.mark_gap(line)
            print(UNSUPPORTED)
            return
        # A question changes nothing in memory, so it needs no approval.
        self.draft.quiet = (not importing and self.auto and not self.draft.joint and
                            bool(self.draft.lines) and self.draft.lines[0].startswith("? "))
        try:
            self.preview_input()
            if (self.draft.joint and self.draft.lines[0].startswith("? ")
                    and self.unproven_variants([self.draft,Draft(line,self.previous,self.draft.joint)])):
                self.draft = None
                print("неизвестно")
                if self.backend.full:
                    print("Нет данных ни о совместном, ни об отдельных действиях.")
                return
            if self.compare(self.draft):
                return
            self.draft.show()
            if self.draft.quiet:
                self.confirm()
        except IncompleteCard as error:
            self.reject(error)
        except ValueError as error:
            hint = self.encoder.example(line)
            try:
                self.backend.validate([hint])
            except ValueError:
                hint = ""
            self.draft.example = hint
            self.reject(error)


def main():
    backend = Backend(sys.argv[1], "--trace" in sys.argv[2:])
    backend.full = True
    session = Session(backend, auto=sys.stdin.isatty())
    if sys.stdin.isatty():
        print("Введите фразу или /help. Выход /quit.")
    try:
        for s in sys.stdin:
            line = s.strip()
            if session.handle(line) is False:
                break
    except KeyboardInterrupt:
        pass
    except (BrokenPipeError,RuntimeError) as error:
        print(error,file=sys.stderr)
        return 2
    finally:
        status = backend.close()
    return status


if __name__=="__main__":
    sys.exit(main())
