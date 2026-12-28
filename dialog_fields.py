"""Decode extra pointers using only input tokens, the model outputs and morphology."""
from datetime import timedelta
import dialog_time as timing
import dialog_open
from dialog_guard import IncompleteCard, PRONOUN
from dialog_modifiers import modifier

PREP = {"во":"в","ко":"к","со":"с"}
ADVERBS = frozenset("опять снова тоже потом затем позже вскоре сразу наконец аккуратно осторожно быстро медленно долго немного".split())


def require(condition):
    if not condition:
        raise IncompleteCard("Уточните роли слов и обстоятельства события.")


def noun(morph,word,case):
    if PRONOUN.fullmatch(word):
        return word.lower()
    parses=[p for p in morph.parse(word.lower()) if p.is_known and p.tag.POS=="NOUN"
            and p.tag.case==case and "Abbr" not in p.tag]
    require(parses)
    best=max(parses,key=lambda p:("Name" in p.tag and word.istitle(), "Name" not in p.tag,
                                  "Fixd" not in p.tag, p.tag.animacy=="inan",p.score))
    return best.normal_form


def decode(words,output,morph):
    from extended import CASES, POINTERS
    require(len(output)==len(POINTERS)+1)
    pos=dict(zip(POINTERS,output[:-1]))
    case=CASES[output[-1]]
    selected=[i for i in pos.values() if i]
    require(len(set(selected))==len(selected) and all(words.index("<turn>")<i<len(words)
            and words[i].isalpha() for i in selected))
    def get(key):
        return words[pos[key]].lower() if pos[key] else ""
    def prep(key):
        return PREP.get(get(key),get(key))
    extra={}
    require(bool(pos["arg"])==bool(case))
    require(bool(pos["arg_prep"])==(case in ("acc","gent","prep_datv","with")))
    if case:
        pre=prep("arg_prep")
        tag={"acc":"accs","prep_datv":"datv","with":"ablt"}.get(case,case)
        role=case
        if pre:
            require(pos["arg_prep"]+1==pos["arg"])
            role=pre if case=="with" else pre+"/"+case.removeprefix("prep_")
            require(role in ("с","к/datv","из/gent","с/gent","от/gent",
                             "на/acc","в/acc","за/acc","под/acc"))
        extra["participant"]=(role,noun(morph,words[pos["arg"]],tag))
    require(bool(pos["site"])==bool(pos["site_prep"]))
    if pos["site"]:
        pre=prep("site_prep")
        require(pre in dialog_open.CASES and pos["site_prep"]+1==pos["site"])
        extra["place"]=(pre,noun(morph,words[pos["site"]],dialog_open.CASES[pre]))
    if pos["governed"]:
        require(prep("governed") in ("к","на","в","под","за","из","от","с"))
        extra["governed"]=prep("governed")
    if pos["relative"]:
        word=get("relative")
        require(word in timing.DAYS or word in timing.PARTS)
        extra["relative"]=word
    if pos["query"]:
        q=get("query")
        require(q in dialog_open.PREFIX or q in ("кому","чем"))
        extra["query"]={"кому":"^datv:кому","чем":"^ablt:чем"}.get(q,q)
    if pos["adv"]:
        require(get("adv") in ADVERBS)
    if pos["adj"]:
        i=pos["adj"]
        require(i+1<len(words) and any(modifier(a,n) for a in morph.parse(words[i])
                                       for n in morph.parse(words[i+1])))
    extra["rest"]=tuple(sorted(i for i in (pos["adv"],pos["adj"]) if i))
    return extra


def attach(tokens,claim,ext):
    """Append qualifiers in the C dialog grammar, before the atom."""
    word=ext.get("relative")
    if word:
        date=part="-"
        if word in timing.DAYS:
            date=(timing.TODAY+timedelta(days=timing.DAYS[word])).isoformat()
        else:
            part=timing.PARTS[word]
        clock="-"
        if tokens[-1].startswith("@"):
            fixed=timing.from_token(tokens.pop())
            require(part in ("-",fixed.part))
            clock,part=fixed.clock,fixed.part
        tokens.append(timing.Moment(date,part,clock).token())
    if "query" in ext:
        require(tokens[0]=="?")
        tokens.append(ext["query"])
    for key,prefix in (("place","%"),("participant","^")):
        if key in ext:
            tokens.append(prefix+":".join(ext[key]))
    if "governed" in ext:
        require(claim["kind"]=="RELATION" and claim["action"])
        claim["action"]+="/"+ext["governed"]


def check_text(text,indices,descriptions):
    """Remove only the exact already validated description spans for coverage."""
    from model import TOKEN
    spans=list(TOKEN.finditer(text))
    used=set()
    for positions,words in zip(indices,descriptions,strict=True):
        require(tuple(spans[i-2][0].lower() for i in positions)==words)
        require(not used.intersection(positions))
        used.update(positions)
    for i in sorted(used,reverse=True):
        token=spans[i-2]
        text=text[:token.start()]+" "+text[token.end():]
    return " ".join(text.split())
