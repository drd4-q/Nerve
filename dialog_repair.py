"""Conversation-only repair goals. No proposed goal is itself a fact."""
import re
from graph import AT
from travel import alternatives
from dialog_items import parse, inflect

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


def participle(morph,verb,noun):
    return next((a.word for p in morph.parse(DAMAGE[verb])
                 for a in p.lexeme if a.tag.POS=="PRTS" and agree(noun,a)),None)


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
                    state=participle(morph,v.normal_form,n)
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


def located_item(words,morph):
    """Use identical keys for statements and questions with a stative verb."""
    if item:=parse(morph," ".join(words)):
        return item,"есть"
    if len(words)<3:
        return None
    for i,w in enumerate(words):
        if not any(v.tag.tense=="pres" and v.normal_form in {"стоять","лежать","висеть","находиться","храниться"}
                   for v in morph.parse(w)):
            continue
        if item:=parse(morph," ".join(words[:i]+words[i+1:])):
            if any(v.tag.tense=="pres" and v.tag.person=="3per" and
                   v.tag.number==item.head.tag.number for v in morph.parse(w)):
                return item,w
    return None


def item_cards(line,morph):
    """Validate a whole noun phrase before creating an opaque Card key."""
    if not re.fullmatch(r"[а-яё ]+[.?!]?",line.casefold()):
        return None
    words=line.casefold().rstrip("!?.").split()
    if len(words)<3:
        return None
    ask=line.endswith("?")
    mark="?" if ask else "+"
    held=False
    for i in range(len(words)-1):
        if words[i:i+2]==["у","меня"]:
            del words[i:i+2]
            held=True
            break
    if held:
        name=words[1:] if words[:1]==["есть"] else words
        if item:=parse(morph," ".join(name)):
            return line,[f"{mark} h меня {item.token()}"]
    if not held and ask and words[0]=="где":
        if located:=located_item(words[1:],morph):
            item,verb=located
            return line,[f"? где p {item.token()} {verb}"]
    if not held and words[0]=="я" and len(words)>3:
        verb=next((v for v in morph.parse(words[1]) if v.tag.POS=="VERB"
                   and v.tag.tense=="past" and v.normal_form in {"починить","отремонтировать","сломать"}),None)
        item=parse(morph," ".join(words[2:]),"accs")
        if item and verb:
            return line,[f"{mark} r я {verb.word} {item.token()}"]
    # The predicate can precede or follow the complete name.
    for size in (1,2):
        for start in (0,len(words)-size):
            pred=words[start:start+size]
            name=words[:start]+words[start+size:]
            if len(name)<2:
                continue
            neg=pred[0]=="не"
            if neg and size==1:
                continue
            for v in morph.parse(pred[int(neg)]):
                if not v.is_known:
                    continue
                stopped=(pred[1:]==["работать"] and v.tag.POS=="VERB"
                         and v.tag.tense=="past" and v.normal_form=="перестать")
                if not stopped and (size!=1+int(neg) or not (
                    v.tag.POS=="PRTS" and v.normal_form in {*DAMAGE.values(),"починить","отремонтировать"}
                    or v.tag.POS=="ADJS" and v.normal_form in ("исправный","неисправный")
                    or v.tag.POS=="VERB" and (v.normal_form in DAMAGE and v.tag.tense=="past"
                    or v.normal_form=="работать" and v.tag.tense=="pres" and v.tag.person=="3per"))):
                    continue
                item=parse(morph," ".join(name))
                if not item:
                    continue
                if v.tag.number!=item.head.tag.number or v.tag.gender and not agree(item.head,v):
                    continue
                tag=item.token()
                if held and ask:
                    # Do not answer a two-part question using just one assertion.
                    return None
                lines=[f"+ h меня {tag}"] if held else []
                action="/".join(pred[int(neg):])
                lines.append(f"{mark} {'!' if neg else ''}p {tag} {action}")
                checked=line
                if not (ask or neg):
                    if stopped:
                        verb="работают" if v.tag.number=="plur" else "работает"
                        checked=line.rstrip(".!")+", а "+" ".join(name)+" не "+verb+"."
                        lines.append(f"+ !p {tag} {verb}")
                    elif v.normal_form in DAMAGE:
                        result=participle(morph,v.normal_form,item.head)
                        if result:
                            lines.append(f"+ p {tag} {result}")
                return checked,lines


def place_card(line,morph):
    """A present repair service or the physical location of a named item."""
    raw=line.casefold().rstrip(".!?")
    if not re.fullmatch(r"[а-яё ]+",raw):
        return None
    words=raw.split()
    if len(words)<4:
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
        if len(rest)<2:
            continue
        mark="?" if line.endswith("?") else "+"
        if located:=located_item(rest,morph):
            item,verb=located
            if not neg or (j==i if verb=="есть" else rest.index(verb)==j):
                return f"{mark} %{prep}:{place.normal_form} {'!' if neg else ''}p {item.token()} {verb}"
        for k,verb in enumerate(rest):
            if neg and j!=k:
                continue
            if not any(p.tag.POS=="VERB" and p.tag.person=="3per" and p.tag.number=="plur"
                       and p.tag.tense=="pres" and p.normal_form in REPAIR for p in morph.parse(verb)):
                continue
            if len(rest)>2:
                item=parse(morph," ".join(rest[:k]+rest[k+1:]),"accs")
                if item:
                    return f"{mark} %{prep}:{place.normal_form} {'!' if neg else ''}p {item.token()} impers/{verb}"
                continue
            obj=rest[1-k]
            for n in morph.parse(obj):
                if n.is_known and n.tag.POS=="NOUN" and n.tag.animacy=="inan" and n.tag.case=="accs":
                    patient=obj+":мн" if n.tag.number=="plur" else n.normal_form
                    return f"{mark} %{prep}:{place.normal_form} {'!' if neg else ''}p {patient} impers/{verb}"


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

    def patient(self,item):
        return inflect(self.lang.morph,item,"accs") if " " in item else self.lang.form(item,"accs")

    def prompt(self,items):
        self.pending=tuple(items)
        self.why="\n".join(dict.fromkeys(self.faults[x] for x in items))
        if len(items)>1:
            return "Какой предмет вы имеете в виду — "+alternatives(items)+"?"
        patient=self.patient(items[0])
        return f"Хотите починить {patient}? да/нет"

    def reply(self,line,brain):
        reply=line.casefold().strip(" .!")
        if reply in ("нет","/no"):
            self.cancel()
            return "Хорошо. Уточните, что хотите сделать."
        if len(self.pending)>1 and (item:=parse(self.lang.morph,reply,"accs")):
            reply=item.form("nomn")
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
        if rest[0] in ("где","куда") and len(rest)>=2:
            for i in range(1,len(rest)):
                if not any(v.normal_form in REPAIR and (v.tag.POS=="INFN" or
                           v.tag.POS=="VERB" and v.tag.tense=="pres" and v.tag.person=="3per"
                           and v.tag.number=="plur") for v in self.lang.morph.parse(rest[i])):
                    continue
                obj=rest[1:i]+rest[i+1:]
                if not obj or len(obj)==1 and obj[0] in ("его","её","ее","их"):
                    items=focus or tuple(self.faults)
                    if len(items)==1:
                        return self.answer(items[0],brain)
                elif len(obj)>1:
                    item=parse(self.lang.morph," ".join(obj),"accs")
                    if item:
                        return self.answer(item.form("nomn"),brain)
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
        patient=self.patient(item)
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
                acc=self.patient(subject)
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
            result="Предположение — "+alternatives(dict.fromkeys(places))+"."
            result+=f"\nЦель — починить {patient}. Точный адрес не установлен."
        else:
            result=f"Не знаю, где можно починить {patient}."
        if proof:
            brain.proof=tuple(dict.fromkeys(proof))
            for e in brain.proof:
                reasons.append(f"{e.head} → {e.rel} → {e.tail}. Источник — {e.origin or 'граф'}.")
                reasons.extend(brain.references.get((e.head,e.rel,e.tail),()))
        return "\n".join(dict.fromkeys([result,*reasons]))
