"""Closed nominal constructions. No access to records, answers or neural scores."""
import re

from dialog_time import IncompleteCard
from dialog_items import parse as parse_item

WORD = r"[а-яё]+"
DASH = r"(?:\s*[—–]\s*|\s+-\s+)"
CLASS = re.compile(rf"(каждый|каждая|каждое) ({WORD}){DASH}(?:это )?({WORD})")
MEMBER = re.compile(rf"({WORD})(?:{DASH}(?:это )?| это )(не )?({WORD})")
POLAR = re.compile(rf"({WORD}) (не )?({WORD})")


def singular(morph,word):
    """Do not reinterpret a finite predicate as a homonymous noun."""
    parses=morph.parse(word)
    if parses[0].tag.POS!="NOUN":
        return None
    return next((p for p in parses if p.is_known and p.tag.POS=="NOUN"
                 and p.tag.case=="nomn" and p.tag.number=="sing" and "Abbr" not in p.tag),None)


def possession(parser,body,ask):
    """Keep both noun groups intact. Only accept a unique owner/item split."""
    words=body.split()
    if words.count("у")!=1 or len(words)<3:
        return None
    m=parser.morph
    def split():
        i=words.index("у")
        if i:
            end=len(words)-int(words[-1] in ("есть","нет"))
            yield words[i+1:end],words[:i],words[end] if end<len(words) else ""
        else:
            for j in range(2,len(words)):
                verb=words[j] if words[j] in ("есть","нет") else ""
                yield words[1:j],words[j+bool(verb):],verb

    choices=set()
    for owner,phrase,verb in split():
        if not owner or not phrase:
            continue
        if owner==["кого"]:
            if not ask:
                raise IncompleteCard("Укажите владельца.")
            subject="кто"
        elif len(owner)==1:
            if len(phrase)==1 and verb:
                continue  # ordinary possession, including coordinated objects
            people=parser.noun_list(owner,"gent")
            if not people or not any(p.is_known and p.tag.case=="gent" and
                    (p.tag.animacy=="anim" or p.tag.POS=="NPRO") for p in m.parse(owner[0])):
                continue
            subject=people[0]
        else:
            person=parse_item(m," ".join(owner),"gent",animate=True)
            if not person or person.tail or person.head.tag.number!="sing":
                continue
            subject=person.token()
        case="gent" if verb=="нет" else "nomn"
        if len(phrase)==1:
            items=parser.noun_list(phrase,case,held=True)
            if not items:
                continue
            value=items[0]
        else:
            item=parse_item(m," ".join(phrase),case)
            if not item or (item.tail and item.tail[0] not in ("от","из","для")):
                continue
            value=item.token()
        choices.add(" ".join(["?" if ask else "+","!h" if verb=="нет" else "h",subject,value]))
    if len(choices)>1:
        raise IncompleteCard("Уточните владельца и предмет.")
    return next(iter(choices),None)


def named(morph,text):
    """A present, affirmative naming statement introduces a class member."""
    match = re.fullmatch(rf"({WORD}) называется (?:«({WORD})»|({WORD}))",
                         " ".join(text.rstrip(".!").casefold().split()))
    if not match:
        return None
    role,quoted,plain = match.groups()
    label = quoted or plain
    if (not singular(morph,role) or not singular(morph,label)
            or role==label or not (quoted or text.rstrip(".!").split()[-1].istitle())):
        return None
    return label,role


def parse(parser,text):
    ask=text.endswith("?")
    body=" ".join(text.rstrip(".!?").casefold().split())
    if "у" in body.split():
        return possession(parser,body,ask)
    naming = named(parser.morph,text)
    if naming:
        label,role = naming
        return f"+ m {parser.noun(label)} {role}"
    rule=CLASS.fullmatch(body)
    if rule:
        quantifier,sub,sup=rule.groups()
        noun=singular(parser.morph,sub)
        if (ask or not noun or not singular(parser.morph,sup) or
                not any(p.tag.case=="nomn" and p.tag.gender==noun.tag.gender
                        for p in parser.morph.parse(quantifier))):
            raise IncompleteCard("Уточните названия двух классов.")
        return f"+ b {sub} {sup}"
    link=MEMBER.fullmatch(body) or (ask and POLAR.fullmatch(body))
    if not link:
        return None
    sub,neg,role=link.groups()
    if not singular(parser.morph,role):
        return None
    if sub=="кто" and ask:
        subject="кто"
    elif singular(parser.morph,sub):
        subject=parser.noun(sub)
    else:
        return None
    return " ".join(["?" if ask else "+","!m" if neg else "m",subject,role])
