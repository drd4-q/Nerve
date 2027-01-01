"""Lossless noun groups and agreeing state predicates for the frozen parser."""
import re
from dialog_events import form

WORD = r"[а-яё]+"
DIVIDER = r"(?:\s*[—–]\s*|\s+-\s+| это )"


def noun(morph, word, case="nomn"):
    return next((p for p in morph.parse(word) if p.is_known and p.tag.POS=="NOUN"
                 and p.tag.case==case and p.tag.number=="sing" and "Abbr" not in p.tag),None)


def agrees(a,b):
    return a.tag.number==b.tag.number and (a.tag.number=="plur" or
            not a.tag.gender or not b.tag.gender or a.tag.gender==b.tag.gender)


def group(morph, words):
    """Retain the dependent and any identifying letter inside the same slot."""
    if len(words)!=2:
        return None
    head,tail=words
    left,right=head.casefold(),tail.casefold()
    n=noun(morph,left)
    poss=next((p for p in morph.parse(left) if p.is_known and p.tag.POS=="ADJF"
               and p.normal_form in ("мой","твой","наш","ваш") and p.tag.case=="nomn"),None)
    if poss and (item:=noun(morph,right)) and agrees(poss,item):
        return left+"/"+right, right
    if not n or "Name" in n.tag or morph.parse(left)[0].tag.POS!="NOUN":
        return None
    if len(tail)==1 and tail.isalpha() and tail.isupper():
        return left+"/"+tail, left
    if (noun(morph,right,"gent") and not form(morph,right,"VERB","indc")
            and not any(p.tag.POS=="PREP" for p in morph.parse(right))):
        return left+"/"+right, left


def role(morph, phrase):
    if noun(morph,phrase):
        return phrase
    words=phrase.split()
    # Retain agreeing titles and their genitive dependent as one key.
    # No implication that a former or prospective employee holds a post.
    from dialog_modifiers import modifier
    for i in range(1,len(words)):
        head=noun(morph,words[i])
        if not head or head.tag.animacy!="anim" or "Name" in head.tag:
            continue
        if not all(any(modifier(p,head) or
                    (p.is_known and p.tag.POS=="ADJF" and "Anum" in p.tag
                     and p.tag.case=="nomn" and agrees(p,head)) for p in morph.parse(w))
                   for w in words[:i]):
            continue
        if len(words)==i+1 or (len(words)==i+2 and noun(morph,words[-1],"gent")):
            return "/".join(words)
    pair=group(morph,words)
    return pair[0] if pair else None


def naming(morph,text):
    """The accusative names the role. The nominative supplies the name."""
    body=" ".join(text.rstrip(".!?").split())
    ask=text.endswith("?")
    pattern=rf"как зовут ({WORD})" if ask else rf"({WORD}) зовут ({WORD})"
    match=re.fullmatch(pattern,body,re.I)
    if not match:
        return None
    obj=noun(morph,match[1],"accs")
    if not obj or obj.tag.animacy!="anim" or "Name" in obj.tag:
        return None
    if ask:
        return "кто",obj.normal_form
    name=match[2]
    if name.istitle() and form(morph,name,"NOUN","nomn","Name"):
        return name,obj.normal_form


def nominal(parser,text):
    morph=parser.morph
    ask=text.endswith("?")
    sign="?" if ask else "+"
    if pair:=naming(morph,text):
        name,title=pair
        return f"{sign} m {parser.noun(name)} {title}"
    body=" ".join(text.rstrip(".!?").casefold().split())
    if ask and body.startswith("кто ") and len(body.split())>=3:
        title=role(morph,body[4:])
        if title:
            return "? m кто "+title
    sides=re.split(DIVIDER,body)
    if len(sides)!=2:
        return None
    left,right=sides
    if " " not in left and " " not in right:
        return None
    # Invert a role followed by a proper name, never an arbitrary noun.
    if form(morph,right,"NOUN","Name","nomn") and not form(morph,left,"NOUN","Name","nomn"):
        left,right=right,left
    subject,title=role(morph,left),role(morph,right)
    if subject and title:
        return f"{sign} m {parser.noun(subject)} {title}"


def occupation(parser,text):
    """Present affirmative with an animate instrumental, no preposition."""
    if not re.fullmatch(r"[а-яёА-ЯЁ ]+[.!]?",text):
        return None
    words=text.rstrip(".!").lower().split()
    if len(words)!=3:
        return None
    m=parser.morph
    for i,w in enumerate(words):
        v=form(m,w,"VERB","indc","pres","sing","3per")
        if not v or v.normal_form!="работать":
            continue
        others=words[:i]+words[i+1:]
        for actor,title in (others,others[::-1]):
            n=noun(m,actor)
            job=noun(m,title,"ablt")
            if not (n and job and n.tag.animacy==job.tag.animacy=="anim"):
                continue
            if job.tag.grammemes.intersection({"Name","Surn","Patr","Geox"}):
                continue
            who=parser.noun(n.normal_form)
            role=job.normal_form
            return [f"+ ^ablt:{parser.noun(role)} p {who} {w}",f"+ m {who} {role}"]


def state(parser, words, question):
    """Use agreement to retain the number before any lemmatization."""
    if not 2<=len(words)<=4:
        return None
    subj,*middle,pred=words
    m=parser.morph
    neg="не" in middle
    if neg:
        middle.remove("не")
    if len(middle)>1:
        return None
    aux=form(m,middle[0],"VERB","indc") if middle else None
    if middle and (not aux or aux.normal_form!="быть"):
        return None
    for n in m.parse(subj):
        if not n.is_known or n.tag.POS not in ("NOUN","NPRO") or n.tag.case!="nomn" or "Abbr" in n.tag:
            continue
        if aux and not agrees(n,aux):
            continue
        for adj in m.parse(pred):
            if (not adj.is_known or adj.tag.POS!="ADJF" or adj.tag.case!="nomn"
                    or adj.tag.grammemes.intersection({"Apro","Anum"}) or not agrees(adj,n)):
                continue
            name=subj+":мн" if n.tag.number=="plur" and n.tag.POS=="NOUN" else parser.noun(subj)
            value="/".join(middle+[pred])
            return f"{'?' if question else '+'} {'!' if neg else ''}p {name} {value}"


def event(parser,text):
    """Reparse the ordinary core, restoring the entire subject in its slot."""
    raw=text.rstrip(".!?").split()
    if len(raw)<3 or not all(w.isalpha() for w in raw):
        return None
    question=text.endswith("?")
    words=[w.casefold() for w in raw]
    # An adverb is a place only if the verb and its object are
    # independently accounted for. "Купил дома" can mean houses.
    for i,w in enumerate(words):
        if w not in ("дома","снаружи","внутри","наверху","внизу") or not form(parser.morph,w,"ADVB"):
            continue
        reading=parser.clause(words[:i]+words[i+1:],question)
        if reading and not reading.joint and len(reading.lines)==1:
            fields=reading.lines[0].split()
            if fields[1].lstrip("!")=="r" and form(parser.morph,fields[3],"VERB","tran"):
                return fields[0]+" %наречие:"+w+" "+" ".join(fields[1:])
    if group_key:=group(parser.morph,raw[:2]):
        full,head=group_key
        core=[head]+words[2:]
        reading=parser.clause(core,question)
        lines=reading.lines if reading and not reading.joint else []
        if not lines and (line:=state(parser,core,question)):
            lines=[line]
        if len(lines)==1:
            fields=lines[0].split()
            i=next((i for i,k in enumerate(fields) if k.lstrip("!") in ("p","r")),None)
            if i and fields[i+1].partition(":")[0].casefold()==head:
                fields[i+1]=full+fields[i+1][len(head):]
                return " ".join(fields)
    # Preserve an endpoint verbatim. Its presence is not a calendar date.
    if len(words)>=4 and words[-2]=="до" and noun(parser.morph,words[-1],"gent"):
        reading=parser.clause(words[:-2],question)
        if reading and len(reading.lines)==1 and not reading.joint:
            fields=reading.lines[0].split()
            if (fields[1].lstrip("!") in ("p","r") and
                    form(parser.morph,fields[3],"VERB","indc")):
                fields[3]+="/"+"/".join(words[-2:])
                return " ".join(fields)
    return None
