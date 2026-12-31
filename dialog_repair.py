"""Conversation-only repair goals. No proposed goal is itself a fact."""
import re
from graph import AT

DAMAGE={"сломаться":"сломать","поломаться":"поломать",
        "порваться":"порвать","разбиться":"разбить"}
RESULTS={"pass/"+v for v in DAMAGE.values()}
REPAIR={"чинить","ремонтировать","починить","отремонтировать"}
SERVICE={"pass/чинить","pass/ремонтировать"}
TRAVEL={"идти","пойти","обратиться","ехать","поехать","обращаться","нести","отнести"}

def split_turn(line,questions,morph):
    """Split an asserted clause and a separate question, never indirect speech."""
    if line.startswith(("/","+","?","=","!")) or "." in line.rstrip(".?"):
        return None
    pieces=re.split(r"\s*[,;]\s*",line.rstrip(".?"))
    if len(pieces)!=2 or not all(pieces):
        return None
    fact,query=pieces
    words=fact.casefold().split()
    if (not words or words[0] in questions or set(words)&{"если","ли","что","якобы","вдруг","кажется","возможно","бы","когда"}
            or not re.fullmatch(r"[а-яёА-ЯЁ -]+",fact)):
        return None
    query=re.sub("^а +","",query,flags=re.I)
    q=query.casefold().split()
    if not q or query.startswith(("/","+","?","=","!")):
        return None
    if not line.endswith("?") and not (q[0] in {"куда","где","что"} and
            (len(q)==1 or any(w in TRAVEL|{"делать","предпринять"} for w in q))):
        return None
    if q[0]=="чем" and any(p.tag.POS=="COMP" for w in words for p in morph.parse(w)):
        return None
    if any(p.normal_form in {"спросить","спрашивать","знать","уточнить","сообщить","сказать","говорить","интересоваться"}
           for w in words for p in morph.parse(w) if p.tag.POS=="VERB"):
        return None
    interrogative=q[0] in questions|{"зачем","сколько"} or q[:2]==["у","кого"] or q[1:2]==["ли"]
    if not interrogative:
        if not line.endswith("?") or len(q)<2:
            return None
        if not (q[0] in {"можно","нужно","стоит"} or
                any(p.tag.POS in ("NOUN","NPRO") and p.tag.case=="nomn" for p in morph.parse(q[0]))):
            return None
    return fact+".",query+"?"


def agree(noun,pred):
    return noun.tag.number==pred.tag.number and (noun.tag.number=="plur" or noun.tag.gender==pred.tag.gender)


def state_phrase(line,morph,*,stopped=False):
    """Match the whole clause, including agreement and the optional possessor."""
    text=line.casefold().rstrip(".!?")
    if not re.fullmatch(r"[а-яё ]+",text):
        return None
    words=text.split()
    held=False
    for i in range(len(words)-1):
        if words[i:i+2]==["у","меня"]:
            held=True
            del words[i:i+2]
            break
    question=line.endswith("?")
    if len(words) not in (2,3) or question and not stopped:
        return None
    for i,name in enumerate(words):
        rest=words[:i]+words[i+1:]
        for n in morph.parse(name):
            if not n.is_known or n.tag.POS!="NOUN" or n.tag.case!="nomn" or n.tag.animacy!="inan":
                continue
            if rest[0]=="не" and len(rest)==2 and held and not stopped:
                verb="работают" if n.tag.number=="plur" else "работает"
                if rest[1]==verb:
                    return f"У меня есть {name}, а {name} не {verb}."
            for v in morph.parse(rest[0]):
                if not v.is_known or not agree(n,v):
                    continue
                event=""
                if len(rest)==1 and v.tag.POS=="PRTS" and v.normal_form in DAMAGE.values():
                    state=v.word
                elif v.tag.POS=="VERB" and v.tag.tense=="past" and v.normal_form in DAMAGE and len(rest)==1:
                    event=f"{name} {v.word}, а "
                    state=next((a.word for p in morph.parse(DAMAGE[v.normal_form])
                                for a in p.lexeme if a.tag.POS=="PRTS" and agree(n,a)),None)
                    if not state:
                        continue
                elif v.tag.POS=="VERB" and v.tag.tense=="past" and v.normal_form=="перестать" and rest[1:]==["работать"]:
                    if stopped:
                        return n.normal_form
                    state="не работают" if n.tag.number=="plur" else "не работает"
                else:
                    continue
                if stopped:
                    return None
                prefix=f"У меня есть {name}, а " if held else ""
                return prefix+event+name+" "+state+"."
    return None


def service_card(line,morph):
    """Indefinite-person present, one patient and a locative, in any order."""
    raw=line.casefold().rstrip(".!")
    if not re.fullmatch(r"[а-яё ]+",raw):
        return None
    words=raw.split()
    if len(words) not in (4,5):
        return None
    for i,prep in enumerate(words[:-1]):
        if prep not in {"в","на","во"}:
            continue
        place=next((p for p in morph.parse(words[i+1]) if p.is_known and p.tag.POS=="NOUN"
                    and p.tag.case in ("loct","loc2")),None)
        if not place:
            continue
        rest=words[:i]+words[i+2:]
        neg="не" in rest
        if neg:
            j=rest.index("не")
            rest.pop(j)
        if len(rest)!=2:
            continue
        for k,verb in enumerate(rest):
            if neg and j!=k:
                continue
            if not any(p.tag.POS=="VERB" and p.tag.person=="3per" and p.tag.number=="plur"
                       and p.tag.tense=="pres" and p.normal_form in REPAIR for p in morph.parse(verb)):
                continue
            obj=rest[1-k]
            for n in morph.parse(obj):
                if n.is_known and n.tag.POS=="NOUN" and n.tag.animacy=="inan" and n.tag.case=="accs":
                    patient=obj+":мн" if n.tag.number=="plur" else n.normal_form
                    return f"+ %{prep}:{place.normal_form} {'!' if neg else ''}p {patient} impers/{verb}"


class Repairs:
    def __init__(self,lang):
        self.lang=lang
        self.faults={}
        self.stopped={}
        self.sites={}
        self.pending=()
        self.why=""

    def cancel(self):
        self.pending=()
        self.why=""

    def prompt(self,items):
        self.pending=tuple(items)
        self.why="\n".join(dict.fromkeys(self.faults[x] for x in items))
        if len(items)>1:
            return "Какой предмет вы имеете в виду — "+" или ".join(items)+"?"
        patient=self.lang.form(items[0],"accs")
        return f"Хотите починить {patient}? да/нет"

    def reply(self,line,brain):
        reply=line.casefold().strip(" .!")
        if reply in ("нет","/no",""):
            self.cancel()
            return "Хорошо. Уточните, что хотите сделать."
        if len(self.pending)>1 and reply in self.pending:
            return self.prompt([reply])
        if len(self.pending)==1 and reply in ("да","/yes"):
            item=self.pending[0]
            self.cancel()
            return self.answer(item,brain)
        return self.prompt(self.pending)

    def question(self,line,brain,focus=()):
        if not line.endswith("?"):
            return None
        item=state_phrase(line,self.lang.morph,stopped=True)
        if item:
            # A failure now is not evidence of a transition from a working state.
            return "да\n"+self.stopped[item] if item in self.stopped else "неизвестно"
        words=line.casefold()[:-1].split()
        if not words:
            return None
        rest=[w for w in words if w not in {"мне","нам","теперь","же","лучше","можно","нужно","сейчас"}]
        if rest[:1]==["а"]:
            rest=rest[1:]
        if not rest:
            return None
        if rest[0] in ("где","куда") and len(rest) in (2,3):
            for i in range(1,len(rest)):
                if not any(v.normal_form in REPAIR and (v.tag.POS=="INFN" or
                           v.tag.POS=="VERB" and v.tag.tense=="pres" and v.tag.person=="3per"
                           and v.tag.number=="plur") for v in self.lang.morph.parse(rest[i])):
                    continue
                obj=rest[1:i]+rest[i+1:]
                if not obj or obj[0] in ("его","её","ее","их"):
                    items=focus or tuple(self.faults)
                    if len(items)==1:
                        return self.answer(items[0],brain)
                elif (item:=brain.planner.cases.phrase(obj,"accs")):
                    return self.answer(item,brain)
        if not self.faults:
            return None
        if rest[0]=="что" and "с" in rest:
            i=rest.index("с")
            if rest[i+1:i+2] in (["ним"],["ней"],["ними"]):
                del rest[i:i+2]
        if (rest in (["что","делать"],["что","предпринять"]) or
                rest[0] in ("куда","где") and (len(rest)==1 or len(rest)==2 and rest[1] in TRAVEL)):
            return self.prompt(list(focus or self.faults))
        return None

    def answer(self,item,brain):
        p=brain.planner
        reasons=[]
        patient=p.lang.form(item,"accs")
        if item in self.faults:
            reasons.append(self.faults[item])
        # A storage location or a person's workplace is not a repair service.
        local=self.sites.get(item,{})
        places=[phrase for phrase,(neg,source) in local.items() if not neg]
        if local:
            reasons.extend(source for neg,source in local.values())
        proof=[]
        if not places:
            for subject,path in p.world.parents(item):
                acc=p.lang.form(subject,"accs")
                args=p.actions.arguments("чинить "+acc)[1]
                for verb in sorted(REPAIR):
                    for e in p.actions.index.get((verb,args),()):
                        if e.rel!=AT or e.tail in p.memory.broken:
                            continue
                        phrase=p.place_of(e)
                        if phrase in local:
                            continue
                        places.append(phrase)
                        proof.extend((*path,e))
        if places:
            result="Предположение — "+ " или ".join(dict.fromkeys(places))+"."
            result+=f"\nЦель — починить {patient}. Точный адрес не установлен."
        else:
            result=f"Не знаю, где можно починить {patient}."
        if proof:
            brain.proof=tuple(dict.fromkeys(proof))
            for e in brain.proof:
                reasons.append(f"{e.head} → {e.rel} → {e.tail}. Источник — {e.origin or 'граф'}.")
                reasons.extend(brain.references.get((e.head,e.rel,e.tail),()))
        return "\n".join(dict.fromkeys([result,*reasons]))
