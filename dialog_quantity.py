"""A count belongs to one proven object of one event, never to the noun alone."""
import re
from dataclasses import dataclass
from dialog_events import form
from dialog_time import IncompleteCard, extract, stamp
from morph_actions import item_noun, person_name


@dataclass(frozen=True)
class Quantity:
    line: str
    numeral: str
    surface: str
    core: str


def quantity(morph,text):
    if not re.fullmatch(r"[а-яёА-ЯЁ0-9 :./-]+[.?!]?",text) or len(text.split())<4:
        return None
    clause,when=extract(text,morph)
    words=clause.rstrip(".?!").split()
    if len(words)!=4:
        return None
    question=text.endswith("?")
    for i,num in enumerate(words[:-1]):
        value=num.lower()
        ask=value=="сколько"
        if ask and not question:
            continue
        digit=value.isdecimal() and len(value)<=6 and int(value)>0
        forms=morph.parse(value)
        cardinal=next((p for p in forms if p.is_known and
                       (p.tag.POS=="NUMR" or p.normal_form=="один") and
                       p.tag.case in ("nomn","accs") and "Coll" not in p.tag),None)
        if not (ask or digit or cardinal):
            continue
        if not ask and cardinal and cardinal.normal_form in ("несколько","сколько","много","мало","столько"):
            continue
        unit=words[i+1].lower()
        number=int(value) if digit else None
        final=number%10 if digit and number%100 not in range(11,15) else 0
        one=final==1 or (cardinal and cardinal.normal_form=="один")
        few=final in (2,3,4) or (cardinal and cardinal.normal_form in ("два","три","четыре"))
        case="accs" if one else "gent"
        size="sing" if one or few else "plur"
        noun=item_noun([p for p in morph.parse(unit) if p.tag.number==size and
                        p.tag.animacy=="inan"],case)
        if not noun or (cardinal and cardinal.tag.gender and
                        cardinal.tag.gender!=noun.tag.gender and not
                        (cardinal.normal_form=="два" and noun.tag.gender=="neut")):
            continue
        rest=words[:i]+words[i+2:]
        options=[]
        for actor,word in (rest,rest[::-1]):
            verb=form(morph,word,"VERB","indc","tran")
            if not verb:
                continue
            subjects=[n for n in morph.parse(actor) if n.is_known and n.tag.POS=="NOUN"
                      and n.tag.case=="nomn" and n.tag.number==verb.tag.number
                      and (not verb.tag.gender or n.tag.gender==verb.tag.gender)]
            if not subjects:
                continue
            a=person_name(subjects) or subjects[0]
            who=a.normal_form.capitalize() if "Name" in a.tag else a.normal_form
            if a.tag.number=="plur":
                who=actor.lower()+":мн"
            else:
                gender={"masc":"м","femn":"ж","neut":"ср"}.get(a.tag.gender)
                if gender:
                    who+=":"+gender
            gender={"masc":"м","femn":"ж","neut":"ср"}.get(noun.tag.gender)
            if not gender:
                continue
            obj=noun.normal_form+":"+gender+("" if one else "+мн")
            mark="? сколько" if ask else "?" if question else "+"
            line=f"{mark} r {who} {word.lower()} {obj}"
            # The guard also checks the ordinary semantic core. Preserve
            # both pieces of the governed count on the original witness.
            line=stamp([line],when)[0]
            # Keep the original date and clock for independent verification.
            core,n=re.subn(r"\b"+re.escape(num)+r"\s+(?="+re.escape(unit)+r"\b)","",text,flags=re.I)
            if n!=1:
                continue
            options.append(Quantity(line,"" if ask else value,unit,core))
        if len(options)>1:
            raise IncompleteCard("Уточните, кто выполнил действие.")
        if options:
            return options[0]
