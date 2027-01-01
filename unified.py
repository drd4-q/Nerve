"""One conversational front end. C owns assertions, Personal owns general knowledge."""
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
import re
import sqlite3
import sys

import dialog_encoder as dialog
from dialog_document import sentences

sys.path.insert(0,str(Path(__file__).resolve().parent/"brains"))
from cli import Session as Brain
from graph import LOC, IS, NEED, CAN, MOVE
from personal import Personal, database, TEXT, SOURCE, key
from plan import WORDS, Gap
import dialog_repair as repair
import dialog_smalltalk as smalltalk

HELP="""Вводите факты, вопросы и задачи обычными фразами.
Ясный факт запоминаю в этом разговоре. При сомнении предложу выбор.
/load файл — прочитать текст как факты разговора. После /reset они исчезнут.
/learn файл — предложить общие связи. Только подтверждённые останутся после выхода.
/why — показать объяснение и источники, не прерывая уточнения.
/facts — факты разговора. /links — общие связи пользователя и источники.
/skipped — пропуски последнего файла. /report — отчёт о /learn.
/yes и /no — оценка последнего совета. /undo и /delete номер — отмена записи в графе.
/edit — исправить текущий разбор. /find слово — поиск в базе знаний.
/cancel — отменить уточнение. /reset — очистить разговор. /quit — выйти."""
CHOICE="Уточните, нужен факт или совет? Ответьте «факт» или «совет»."
BRAIN_COMMANDS={"/learn","/links","/report","/guess","/undo","/delete","/yes","/no"}
QUESTION={"где","куда","откуда","когда","кто","кого","кому","какой","какая","какие","чем","что","как","почему"}
GOAL={"хочу","хотим","надо","нужно","необходимо","требуется","собираюсь","собираемся","пора","нужен","нужна"}
WANT={"лучше","удобнее","проще","выбрать","взять","воспользоваться","искать","поискать"}
STATICS={"лежать","стоять","висеть","находиться","быть","есть","храниться"}

def cite(source):
    kind="текст" if "предложение №" in source else "факт разговора"
    return f"Источник — {kind} «{source}»."

class Backend(dialog.Backend):
    def citations(self,ids):
        refs=dict.fromkeys(self.sources[i] for i in ids if i in self.sources)
        return "".join("Источник — текст, "+src.cite()+"\n" for src in refs)

    def answer_text(self,out,question):
        out=super().answer_text(out,question)
        if self.waiting or not self.proof or out.startswith("неизвестно"):
            return out
        if any(i not in self.sources for i in self.proof):
            out+="Источник — факт разговора.\n"
        return out

class Facts(dialog.Session):
    self_description=False  # this session uses the learned intent head

    def owned_state(self,line):
        """Decompose only a possessive with an agreeing predicative adjective."""
        if not re.fullmatch(r"у меня [а-яё]+ [а-яё]+[.!]?",line.casefold()):
            return None
        x,y=WORDS.findall(line.casefold())[2:]
        morph=self.backend.keys.morph
        for name,state in ((x,y),(y,x)):
            for n in morph.parse(name):
                if not n.is_known or n.tag.POS!="NOUN" or n.tag.case!="nomn":
                    continue
                for p in morph.parse(state):
                    if (p.is_known and p.tag.POS in ("PRTS","ADJS") and p.tag.number==n.tag.number
                            and (p.tag.number=="plur" or p.tag.gender==n.tag.gender)):
                        return f"У меня есть {name}, а {name} {state}."
        return None

    def phrase(self,line,*,importing=False):
        card=repair.place_card(line,self.backend.keys.morph)
        parsed=(line,[card]) if card else repair.item_cards(line,self.backend.keys.morph)
        if parsed:
            checked,lines=parsed
            if self.guard is None:
                self.guard=dialog.CardGuard(self.backend.keys.morph)
            self.draft=dialog.Draft(checked,self.previous,lines,guard=self.guard)
            try:
                self.preview_input()
                self.draft.text=line
                if line.endswith("?") and not importing:
                    self.confirm()
                else:
                    self.draft.show()
            except ValueError as error:
                self.reject(error)
            return
        expanded=repair.state_phrase(line,self.backend.keys.morph) or self.owned_state(line)
        super().phrase(expanded or line,importing=importing)
        if expanded and self.draft:
            self.draft.text=line

    def pending(self):
        return bool(self.draft or self.choices or self.resolving or self.clarifying or self.backend.waiting)

class Advice(Brain):
    def ride(self,text,selection):
        """The generic capability 'ехать' must not override an observed fault.
        Delivery goals with an object already have a richer transport planner."""
        words=WORDS.findall(text.casefold())
        motion=self.memory.motion
        if not motion or not set(words)&{"ехать","поехать","доехать","ездить","кататься"}:
            return None
        p=self.planner
        if any(p.world.inc.get((w,"нужно для")) for w in words):
            return None
        names={p.lang.word(w) for w in words if p.world.isa(p.lang.word(w),"транспорт")}
        if not names and {"нём","нем","ней"} & set(words):
            names=set(motion)
        if len(names)!=1:
            return None
        x=next(iter(names))
        if x not in motion:
            return None
        if selection and selection[0]==x:
            motion[x]=(selection[1],x+(" на ходу" if selection[1]=="yes" else " не на ходу"))
        state,source=motion[x]
        self.clear()
        if state=="uncertain":
            self.pending=(text,Gap("ride",x))
            self.prompt=f"На ходу ли {x}? Ответьте «да» или «нет»."
            answer=self.prompt
        elif state in ("no","flat"):
            answer="Не могу предложить ехать своим ходом."
        else:
            answer="неизвестно\nИсправности недостаточно, чтобы выбрать способ передвижения."
        return answer+"\n"+cite(source)

    def ask(self,text,selection=None):
        ride=self.ride(text,selection)
        if ride:
            return ride
        result=super().ask(text,selection)
        labels=[]
        for edge in self.proof:
            if edge.origin==SOURCE:
                labels.append("пользователь")
            elif edge.origin!=TEXT:
                labels.append("граф")
            if edge.origin==TEXT or key(edge) in self.references:
                labels.append("текст")
        if self.aspect and self.aspect!=self.planner.actions.partners.get(self.aspect[0],(None,))[0]:
            labels.append("пользователь")
        for mention in result.split("из разговора —")[1:]:
            labels.append("текст" if "предложение №" in mention.split("»",1)[0] else "факт разговора")
        if result.startswith("Предположение"):
            labels.append("догадка")
        if labels:
            result+="\nИсточник — "+", ".join(dict.fromkeys(labels))+"."
        return result

    def pending_turn(self):
        return bool(self.pending or self.review or self.correction or self.reading and self.reading.current)

class Session:
    def __init__(self,backend,store):
        backend.full=True
        self.facts=Facts(backend,auto=True)
        self.smalltalk=smalltalk.Responder(dialog.DATA/'pointer'/'intent'/'head.pt')
        self.brain=Advice(store)
        self.choice=None
        self.last_file=None
        self.repairs=repair.Repairs(self.brain.planner.lang)
        self.followup=None
        self.seen={}
        self.places={}

    def project(self):
        """Only committed, unqualified, current FACT cards enter the temporary planner."""
        b=self.facts.backend
        p=self.brain.planner
        memory=p.memory
        if any(b.records.get(i)!=c for i,c in self.seen.items()):
            # A correction may replace an entity. Do not keep its old state.
            self.seen.clear()
            self.places.clear()
            self.repairs=repair.Repairs(self.brain.planner.lang)
            self.brain.memory=p.memory=memory=type(memory)()
        for i,c in b.records.items():
            if i in self.seen:
                continue
            self.seen[i]=c
            if (c["source"]!="FACT" or c["time"]!=-1 or c.get("when") or c.get("residual")
                    or c.get("participant") or c.get("ref")):
                continue
            atom=c["claim"]
            x,verb,val,neg=atom["subject"],atom["action"],atom["value"],atom["neg"]
            src=b.sources.get(i)
            d=self.facts.history.get(i)
            source=src.cite() if src else b.utterances.get(i) or (d.text if d and not d.edited else b.evidence.get(i,x))
            if c.get("place"):
                place=c["place"]
                if atom["kind"]=="PROPERTY" and val in repair.SERVICE:
                    phrase=place["relation"]+" "+p.lang.form(place["object"],"loct")
                    self.repairs.sites.setdefault(x.replace("/"," "),{})[phrase]=(neg,cite(source))
                    continue
                if atom["kind"]!="PROPERTY" or val not in STATICS or place["relation"] not in ("в","на","у","во"):
                    continue
                x=x.replace("/"," ")
                y=place["object"]
                prep=place["relation"]
                places=self.places.setdefault(x,{})
                if neg:
                    memory.excluded[x,y]=source
                    places.pop((prep,y),None)
                else:
                    memory.excluded.pop((x,y),None)
                    phrase=prep+" "+p.lang.form(y,"gent" if prep=="у" else "loct")
                    places[prep,y]=(y,source,phrase)
                # Several undated locations do not establish a move.
                if len(places)==1:
                    memory.where[x]=next(iter(places.values()))
                else:
                    memory.where.pop(x,None)
                continue
            if atom["kind"]=="RELATION" and not neg:
                x,val=val,"pass/"+verb
            elif atom["kind"]!="PROPERTY":
                continue
            x=x.replace("/"," ")
            fault=val in repair.RESULTS or val in repair.DAMAGE or val in {"неисправен","неисправна","неисправно","неисправны"}
            working=val in {"работать","исправен","исправна","исправно","исправны"}
            repaired=val in {"pass/починить","pass/отремонтировать"}
            if not (fault or working or repaired and not neg):
                continue
            broken=fault and not neg or working and neg
            if broken and (repair.parse(p.lang.morph,x) or any(
                    n.is_known and n.tag.POS=="NOUN" and n.tag.animacy=="inan" for n in p.lang.morph.parse(x))):
                self.repairs.faults[x]=cite(source)
                if neg and val=="работать" and d and repair.state_phrase(d.text,b.keys.morph,stopped=True)==x:
                    self.repairs.stopped[x]=cite(source)
            else:
                self.repairs.faults.pop(x,None)
            if p.world.isa(x,"транспорт"):
                # A broken component alone says nothing about mobility.
                if broken and memory.motion.get(x,(None,))[0] in ("no","flat"):
                    continue
                state="uncertain" if broken or neg or repaired else "yes"
                memory.motion[x]=(state,source)
            elif broken:
                memory.broken[x]=source
            else:
                memory.broken.pop(x,None)

    def fact(self,line):
        b=self.facts.backend
        if line=="/skipped":
            with redirect_stdout(StringIO()) as stream:
                self.facts.handle(line)
            return stream.getvalue().strip()
        self.brain.clear()
        before=len(b.records)
        with redirect_stdout(StringIO()) as stream:
            self.facts.handle(line)
            d=self.facts.draft
            if (d and not self.facts.choices and not self.facts.clarifying and not d.editing
                    and not d.blocked and not d.joint and d.lines and all(x.startswith("+ ") for x in d.lines)):
                stream.seek(0)
                stream.truncate()
                self.facts.confirm()
        out=stream.getvalue().strip()
        if out.startswith("неизвестно") and not b.problem and re.fullmatch(r"где [а-яё ]+\?",line.casefold()):
            target=line.casefold()[4:-1].strip()
            if " " not in target:
                name=self.brain.planner.lang.word(target)
            else:
                item=repair.parse(b.keys.morph,target)
                name=item.form("nomn") if item else None
            location=self.brain.memory.where.get(name)
            if location:
                place,source,phrase=location
                out=phrase+"\n"+cite(source)
        if len(b.records)!=before or line.startswith("!") or dialog.REPLACE.fullmatch(line):
            self.project()
        if "Из базы Wikidata" in out:
            out+="\nИсточник — граф Wikidata."
        elif len(b.records)>before and not line.startswith("/load"):
            out+="\nИсточник — факт разговора."
        return out

    def motion(self,line):
        """Only explicit mobility statements not representable as ordinary places."""
        raw=line.casefold().strip(" .!?")
        match=re.fullmatch(r"(?:у меня )?([а-яё]+) (на ходу|не на ходу|не заводится|не едет)",raw)
        flat=re.fullmatch(r"у ([а-яё]+) (?:спущено колесо|колесо спущено)",raw)
        if not match and not flat:
            return None
        p=self.brain.planner
        x=p.lang.word((match or flat)[1])
        if not p.world.isa(x,"транспорт"):
            return None
        if line.endswith("?"):
            state,source=p.memory.motion.get(x,(None,None))
            if not source:
                return "неизвестно"
            if raw==source.casefold().strip(" .!"):
                answer="да"
            elif match and match[2] in ("на ходу","не на ходу") and state in ("yes","no"):
                answer="да" if (state=="yes")== (match[2]=="на ходу") else "нет"
            else:
                return "неизвестно"
            return answer+"\n"+cite(source)
        if p.remember(line):
            return "Запомнил. Источник — факт разговора."

    def route(self,line):
        words=WORDS.findall(line.casefold())
        if not words or line.startswith(("+ ","? ","! ","= ")) or dialog.REPLACE.fullmatch(line):
            return "fact"
        p=self.brain.planner
        vocab=set(words)
        question=line.endswith("?") or words[0] in QUESTION
        if not question and ("если" in vocab or "что" in vocab):
            return "fact"
        verbs=[(i,v) for i,w in enumerate(words) for v in p.cases.parse(w) if v.tag.POS=="INFN" and v.is_known]
        if len(list(sentences(line)))>1 and "где" in vocab:
            return "task"
        if verbs and (vocab & GOAL or question and vocab & (WANT|{"или","либо","можно","стоит"})):
            return "task"
        if words[0] in ("где","чем","как"):
            if "обычно" in vocab or vocab & {"искать","поискать"}:
                return "task"
            if verbs and (len(words)>2 or words[0]!="где" or not any(
                    x.tag.POS=="NOUN" for x in p.cases.parse(words[-1]))):
                return "task"
            if words[0]=="где" and len(words)==2:
                x=p.lang.word(words[1])
                mentions=any(x in (c["subject"],c["value"]) for c in self.facts.backend.claims.values())
                if not mentions and (p.world.links(x,LOC) or x in p.memory.where):
                    return "choose"
            if words[0] in ("где","чем") and any(v.tag.person=="3per" and v.tag.number=="plur"
                    and v.normal_form not in STATICS for i,v in p.cases.verbs(words)):
                # A named subject already present in the dialogue points to a
                # factual question. An impersonal plural may request a method.
                actors={claim["subject"] for claim in self.facts.backend.claims.values()}
                if any(w in actors or any(a.normal_form in actors for a in p.cases.forms(w,{"NOUN"},{"nomn"}))
                       for w in words[1:]):
                    return "fact"
                return "choose"
        if words[:3]==["что","нужно","для"] or words[:2]==["что","необходимо"] and "для" in words:
            return "task"
        if question and "или" in vocab and not verbs:
            return "choose"
        return "fact"

    def task(self,line):
        self.brain.clear()
        line=re.sub(r"^где (?:обычно )?(?:по)?искать ", "Где ",line,flags=re.I)
        return self.brain.ask(line)

    def handle(self,line):
        line=line.strip()
        cmd=line.split(maxsplit=1)[0] if line else ""
        chat=self.smalltalk.reply(line,self.facts)
        if chat:
            return chat
        b=self.brain
        if line=="/quit":
            return False
        if line=="/help":
            return HELP
        if line=="/reset":
            self.choice=self.last_file=self.followup=None
            self.seen.clear()
            self.places.clear()
            self.repairs=repair.Repairs(self.brain.planner.lang)
            self.fact(line)
            return b.handle(line)
        if line=="/cancel":
            self.choice=self.followup=None
            self.repairs.cancel()
            if self.facts.pending():
                self.fact(line)
            return b.handle(line)
        if line=="/facts":
            backend=self.facts.backend
            rows=[backend.sources[i].cite() if i in backend.sources else backend.evidence.get(i,"")
                  for i in backend.records]
            return "\n".join(dict.fromkeys(rows+b.memory.sources())) or "Фактов нет."
        if line=="/links":
            return b.show()
        if line=="/skipped":
            return b.handle(line) if self.last_file=="learn" else self.fact(line)
        if line=="/report":
            return b.handle(line)
        if self.repairs.pending:
            if line.endswith("?"):
                self.repairs.cancel()
            else:
                return self.repairs.reply(line,b)
        if cmd=="/guess":
            out=b.handle(line)
            return out+"\nИсточник — граф, догадка." if out.startswith("Предположение") else out
        if self.choice:
            reply=line.casefold().strip(" .!")
            if reply in ("факт","1","совет","2"):
                original,self.choice=self.choice,None
                if reply in ("совет","2"):
                    return self.task(original)
                return self.fact(original)
            if reply in ("нет",""):
                self.choice=None
                return "Отменено."
            return CHOICE
        if cmd in ("/learn","/load"):
            if self.facts.pending() or b.pending_turn():
                return "Сначала завершите уточнение или введите /cancel."
            self.last_file=cmd[1:]
        if self.facts.pending():
            if cmd in BRAIN_COMMANDS:
                return "Сначала завершите уточнение или введите /cancel."
            before=len(self.facts.backend.records)
            out=self.fact(line)
            if self.followup and not self.facts.pending():
                followup,self.followup=self.followup,None
                if len(self.facts.backend.records)>before:
                    return self.handle(followup)
            return out
        if b.pending_turn() and line.endswith("?") and not (b.reading and b.reading.current):
            # A new question is not consent to write. A list of tools can
            # itself end with '?' and should complete a pending comparison.
            words=WORDS.findall(line.casefold())
            if not (b.pending and b.pending[1].kind=="tools" and not QUESTION.intersection(words)
                    and not b.planner.cases.verbs(words)):
                b.clear()
        if b.pending_turn() or cmd in BRAIN_COMMANDS:
            return b.handle(line)
        if not line:
            return ""
        if cmd.startswith("/"):
            if cmd in ("/load","/find","/edit"):
                return self.fact(line)
            return "Не знаю такую команду. Введите /help."
        if len(line.encode())>=2047 or any(ord(c)<32 for c in line):
            return dialog.UNSUPPORTED
        b.clear()
        parts=repair.split_turn(line,QUESTION,self.facts.backend.keys.morph)
        if parts:
            assertion,question=parts
            before=len(self.facts.backend.records)
            observation=self.motion(assertion)
            if not observation:
                out=self.fact(assertion)
                if self.facts.pending():
                    self.followup=question
                    return out
                if len(self.facts.backend.records)==before:
                    return out
            subjects=(c["claim"]["subject"].replace("/"," ") for c in list(self.seen.values())[before:])
            focus=tuple(dict.fromkeys(x for x in subjects if x in self.repairs.faults))
            if focus:
                prompt=self.repairs.question(question,b,focus)
                if prompt:
                    return prompt
            return self.handle(question)
        observation=self.motion(line)
        if observation:
            return observation
        words=WORDS.findall(line.casefold())
        if words and words[0] in QUESTION and line[-1] not in ".!?" and not line.startswith(("+","!","=")):
            line+="?"
        suggestion=self.repairs.question(line,b)
        if suggestion:
            return suggestion
        route=self.route(line)
        if route=="choose":
            self.choice=line
            return CHOICE
        if route=="task":
            return self.task(line)
        return self.fact(line)

def short_question(gap):
    """Display the planner's existing alternatives without selecting one."""
    options=repair.alternatives(gap.options)
    if gap.kind=="ride":
        return f"На ходу ли {gap.key}? да/нет"
    if gap.kind=="choice":
        return f"Какой способ выбрать — {options}?" if len(gap.options)>1 else f"Подходит способ «{options}»? да/нет"
    if gap.kind=="tools":
        return f"Что выбрать — {options}? Или назовите критерий." if options else "Какие средства сравнить?"
    if gap.kind==MOVE:
        return f"Что перемещает «{gap.key}» — {options}?"
    if gap.kind==IS:
        return f"Что такое «{gap.key}»? Например, {options}."
    if gap.kind==CAN:
        return f"Чем можно выполнить действие «{gap.key}»?" + (f" Варианты — {options}." if options else "")
    if gap.kind==NEED:
        return f"Что нужно уметь, чтобы {gap.target or gap.key}? Назовите действие или предмет."
    if gap.kind==LOC:
        return f"Где обычно искать «{gap.key}»?"
    return None


class Console:
    """Presentation only. /why reads the last explanation without sending a reply."""
    def __init__(self,session):
        self.session=session
        self.why=""

    def handle(self,line):
        line=line.strip()
        b=self.session.brain
        if line=="/why":
            if b.review:
                return (self.why+"\n" if self.why else "")+b.repeat()
            return self.why or "Пока нет объяснения."
        previous=b.pending
        out=self.session.handle(line)
        return self.display(line,out,previous)

    def display(self,line,out,previous):
        if isinstance(out,smalltalk.Reply):
            return out
        b=self.session.brain
        if line in ("/reset","/cancel"):
            self.why=""
            return out
        if not out or line in ("/help","/facts","/links","/skipped","/report") or line.startswith("/find "):
            return out
        if out.startswith("Сначала завершите уточнение"):
            return out
        if self.session.repairs.pending:
            self.why=self.session.repairs.why+"\nЦель ремонта пока не подтверждена."
            return out
        if self.session.choice:
            self.why=f"«{self.session.choice}» можно понять как вопрос о фактах или просьбу о совете."
            return "Нужен факт или совет?"
        if b.reading and b.reading.current:
            # /learn is an explicit review of a citation before a persistent write.
            self.why=out
            return out
        if b.correction:
            return "\n".join(b.pick_prompt().splitlines()[:-1])
        if b.review:
            return b.repeat().splitlines()[0]
        if b.pending:
            gap=b.pending[1]
            if b.pending is previous and out=="Ничего не записано.":
                return out
            if b.pending is not previous:
                details=out.removeprefix("неизвестно\n")
                if gap.kind=="tools" and gap.options:
                    # The usual rendering abbreviates this proof to a list of tools.
                    full=replace(b.last_answer,gap=None)
                    details=details.replace(str(b.last_answer),str(full).removeprefix("неизвестно\n"),1)
                if gap.kind=="aspect":
                    a,c,patient,role=gap.decision
                    other=c if a==gap.key else a
                    details=f"В полном словаре есть пара «{a} / {c}». Для «{gap.target}» её нужно подтвердить."
                    for edge in b.planner.actions.index.get((other,tuple(patient.split())),()):
                        if edge.rel==role and edge.origin in (SOURCE,TEXT):
                            details+=f"\n{edge.head} → {edge.rel} → {edge.tail} ({edge.origin})"
                            for ref in b.references.get(key(edge),()):
                                details+="\n"+ref
                self.why=details
            return short_question(gap) or b.prompt
        self.why=out
        facts=self.session.facts
        if facts.backend.waiting or facts.clarifying:
            self.why="Нужно уточнить участника, чтобы проверить факты. "+out
        answer=b.last_answer
        if answer and answer.status=="unknown" and answer.chain and out.startswith("неизвестно\n"):
            # A rephrasing request can have a question but no pending slot.
            last=answer.chain[-1]
            if last.endswith("?"):
                return last.rsplit(". ",1)[-1]
            if last.startswith(("Уточните ","Задайте ")):
                return last
        return out


def main():
    store=Personal(database())
    backend=Backend(sys.argv[1],False)
    try:
        s=Console(Session(backend,store))
        if sys.stdin.isatty():
            print("Введите факт, вопрос или задачу. /help — помощь, /quit — выход.")
        for line in sys.stdin:
            try:
                out=s.handle(line)
                if out is False:
                    break
                if out:
                    print(out)
            except (sqlite3.Error,ValueError) as error:
                print("Не удалось выполнить запрос.",error)
    except KeyboardInterrupt:
        pass
    finally:
        backend.close()
        store.db.close()

if __name__=="__main__":
    main()
