"""Russian templates for previews, verified premises and unanswered goals."""
import re

import dialog_open
from dialog_guard import fields
from morph_actions import comparative, INVERSE


def sentence(s):
    return s[:1].upper()+s[1:]


class Words:
    def __init__(self, keys):
        self.keys = keys
        self.morph = keys.morph

    def noun(self, word, case="nomn"):
        if "/от/" in word:
            head,tail=word.split("/от/",1)
            return self.noun(head,case)+" от "+tail
        if "/" in word and all(part.isalpha() for part in word.split("/")):
            from dialog_items import inflect
            return inflect(self.morph,word.replace("/"," "),case)
        if "+" in word:
            return " и ".join(self.noun(x,case) for x in word.split("+"))
        if word=="~":
            return ""
        if word=="_":
            return "кто-то"
        if word in ("что","кто","это"):
            return word
        if case=="gent" and word in ("я","ты","мы","вы","он","она","они"):
            return dict(я="меня",ты="тебя",мы="нас",вы="вас",он="него",она="неё",они="них")[word]
        parses = [p for p in self.morph.parse(word) if p.is_known and p.tag.POS=="NOUN"]
        if not parses or case=="nomn":
            return word
        p = max(parses,key=lambda p:(word.istitle() and "Name" in p.tag,
                                     p.normal_form==word.lower(),p.score))
        changed = p.inflect({case})
        if not changed:
            return word
        return sentence(changed.word) if word.istitle() else changed.word

    def atom(self, a, when=""):
        s, v, op = self.noun(a.subject), a.value, a.action
        no = "не " if a.neg else ""
        if a.kind=="h":
            owner="кого" if a.subject=="кто" else self.noun(a.subject,"gent")
            body = "у "+owner+(" нет "+self.noun(v,"gent") if a.neg else " есть "+self.noun(v))
        elif a.kind=="m":
            body = s+" — "+no+v.replace("/"," ")
        elif a.kind=="b":
            body = "класс «"+s+"» входит в класс «"+v+"»"
        elif a.kind=="x":
            body = "группы «"+s+"» и «"+v+"» несовместимы"
        elif a.kind=="p" and v.startswith("impers/"):
            body = self.noun(a.subject,"accs")+" "+no+v.split("/",1)[1]
        elif a.kind=="p":
            body = s+" "+no+("находится" if v=="есть" and a.place else v.replace("/"," "))
        elif op=="столица":
            body = sentence(v.replace("-"," "))+" — "+no+"столица "+self.noun(sentence(s),"gent")
        elif op=="страна":
            body = sentence(s)+" "+no+"находится в "+self.noun(sentence(v),"loct")
        elif a.kind=="s":
            body = s+" "+no+op
        else:
            verb,_,prep = op.removeprefix("grnd/").partition("/")
            if comparative(self.morph,verb):
                body = s+" "+no+op.replace("/"," ")+", чем "+v
            elif prep in ("с","к","из"):
                body = s+" "+no+verb+" "+prep+" "+self.noun(v,{"с":"ablt","к":"datv","из":"gent"}[prep])
            else:
                body = s+" "+no+op.removeprefix("grnd/").replace("/"," ")+" "+self.noun(v,"accs")
        if a.participant:
            role,other = a.participant
            if role in dialog_open.ROLES.values():
                arg = dialog_open.participant(role,other,self.morph)
                if not arg:
                    prep = {"с":"с ","на/acc":"на "}.get(role,"")
                    arg = prep+self.noun(other,{"datv":"datv","на/acc":"accs"}.get(role,"ablt"))
            else:
                arg = dialog_open.place(role+":"+other,self.morph)
            body += " "+arg
        if a.place:
            body += " "+dialog_open.place(":".join(a.place),self.morph)
        if when:
            body += " "+dialog_open.moment(when,{})
        return body.strip()

    def line(self, line):
        """Render a previously validated command, without its protocol fields."""
        tokens = line.split()
        if tokens[1]=="if":
            left,right = line[5:].split(" > ")
            return "если "+" и ".join(self.line("+ "+p) for p in left.split(" & "))+", то "+self.line("+ "+right)
        atoms,_,speakers = fields([line])
        stamp = next((x[1:] for x in tokens if x.startswith("@")),"")
        body = self.atom(atoms[0],stamp)
        if atoms[0].value=="что" and body.endswith(" что"):
            body = "что "+body[:-4]
        if len(atoms)>1:
            body += ", что "+self.atom(atoms[1])
        if speakers:
            body = "по словам "+self.noun(speakers[0],"gent")+", "+body
        if "U" in tokens:
            body = "по слухам, "+body
        for target in ("где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём"):
            if target in tokens:
                body = target.replace("-"," ")+" "+body
        return body

    def description(self, lines):
        return " ".join(sentence(self.line(line))+("?" if line.startswith("?") else ".")
                        for line in lines)

    def agreement(self, lines):
        for atom in fields(lines)[0]:
            # A plural past-tense verb cannot have a single singular actor.
            if atom.kind!="p" or not atom.value.isalpha():
                continue
            verbs = [p for p in self.morph.parse(atom.value) if p.is_known and p.tag.POS=="VERB"]
            nouns = [p for p in self.morph.parse(atom.subject) if p.is_known and p.tag.POS=="NOUN"]
            if (verbs and nouns and all(p.tag.tense=="past" and p.tag.number=="plur" for p in verbs)
                    and all(p.tag.number=="sing" for p in nouns)):
                return False
        return True

    @staticmethod
    def reason(facts):
        parts = []
        for fact in facts:
            if fact.startswith("если "):
                fact = "действует правило «"+fact+"»"
            elif re.search(r"\b(?:я|меня|мне|мой|мы|нам|ты|тебе|тебя)\b",fact,re.I):
                fact = "в разговоре подтверждено «"+fact+"»"
            parts.append(fact)
        join = ", а " if len(parts)==2 and all(", чем " in part for part in parts) else " и "
        body = ", ".join(parts[:-1])+join+parts[-1] if len(parts)>1 else parts[0]
        return "Потому что "+body+"."

    def signature(self, lines):
        """Ignore order, gender annotations, case variants and verb agreement."""
        def identity(token):
            word = re.sub(r":(?:м|ж|ср|мн)(?:\+мн)?$","",token)
            if word.istitle():
                name = next((p for p in self.morph.parse(word) if "Name" in p.tag),None)
                if name:
                    word = name.normal_form
            return word.casefold().replace("ё","е")
        return sorted(tuple(identity(w) for w in self.keys.command(line).split()) for line in lines)

    def record(self, parts, original, stored):
        """Use C's resolved subjects and values. Restore only the predicate's form."""
        if parts[1]=="3":  # Stored rule, including all AND premises. Rules cannot be edited.
            return self.line(original)
        canonical = self.keys.command(original)
        forms = {k:values[0] for k,values in stored.items()} if original.startswith("! ") else {}
        forms.update({k:v for k,v in zip(canonical.split(),original.split()) if k!=v})
        def atom(i):
            k,neg,s,op,v = parts[i:i+5]
            if k=="3" and op in INVERSE.values() and op in forms:
                if self.keys.action(forms[op],"r") in INVERSE:
                    s,v = v,s
            if k=="0":
                v = forms.get(v,v)
            return " ".join(x for x in (("!" if int(neg) else "")+"pmhrsbx"[int(k)],s,forms.get(op,op),v) if x)
        prefix = []
        if parts[17]:
            prefix.append("@"+parts[17])
        if parts[15]:
            prefix.append("%"+parts[15]+":"+parts[16])
        if parts[19]:
            prefix.append("^"+parts[19]+":"+parts[20])
        if parts[1]=="1":
            prefix.append("U")
        if parts[1]=="2":
            prefix.append("R:"+parts[4])
        body = atom(5)
        if parts[5]=="4":
            body += " > "+atom(10)
        return self.line(" ".join(["+",*prefix,body]))

    def missing(self, out, goal):
        gaps = []
        for line in out.splitlines()[1:]:
            kind,_,raw = line.partition(": ")
            if kind in ("Не доказано","Опровергнуто"):
                label = "Не подтверждено" if kind=="Не доказано" else "Опровергнуто условие"
                gaps.append(label+" «"+self.line("+ "+raw)+"».")
        if gaps:
            return " ".join(dict.fromkeys(gaps))
        if goal.split()[0] in ("кто","что","где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём") or re.search(r"\b(что|кому|кем|чем)\b",goal):
            return "Не установлено, "+goal+"."
        return "Нет данных, верно ли «"+goal+"»."
