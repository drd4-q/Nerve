"""Closed nominal constructions. No access to records, answers or neural scores."""
import re

from morph_actions import item_noun
from dialog_time import IncompleteCard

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
    # The genitive complement belongs to the object key, never to the place.
    front=re.fullmatch(rf"у ({WORD}) (?:(есть|нет) )?({WORD})(?: от ({WORD}))?",body)
    back=re.fullmatch(rf"({WORD})(?: от ({WORD}))? у ({WORD})(?: (есть|нет))?",body)
    if front:
        owner,verb,head,dependent=front.groups()
    elif back:
        head,dependent,owner,verb=back.groups()
    else:
        return None
    if owner=="кого":
        if not ask:
            raise IncompleteCard("Укажите владельца.")
        subject="кто"
    else:
        if not dependent and verb:
            return None  # ordinary possession, including coordinated objects
        people=parser.noun_list([owner],"gent")
        if not people or not any(p.is_known and p.tag.case=="gent" and
                                 (p.tag.animacy=="anim" or p.tag.POS=="NPRO")
                                 for p in parser.morph.parse(owner)):
            return None
        subject=people[0]
    negative=verb=="нет"
    items=parser.noun_list([head],"gent" if negative else "nomn",held=True)
    if not items:
        return None
    value=items[0]
    if dependent:
        if not item_noun(parser.morph.parse(dependent),"gent"):
            raise IncompleteCard("Уточните предмет после «от».")
        noun,sep,gender=value.partition(":")
        value=noun+"/от/"+dependent+sep+gender
    return " ".join(["?" if ask else "+","!h" if negative else "h",subject,value])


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
