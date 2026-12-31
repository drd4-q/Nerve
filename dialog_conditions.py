"""Build one implication from independent, checked clause readings."""
import re
from dialog_time import AmbiguousHour, extract, stamp
from dialog_guard import CardGuard, IncompleteCard, PRONOUN


def split_condition(text):
    body = text.strip().rstrip("?!.").strip()
    matches = list(re.finditer(r"\bесли\b",body,re.I))
    if not matches:
        return None
    if len(matches)==1:
        marker = matches[0]
        prefix,rest = body[:marker.start()].strip(),body[marker.end():].strip()
        if not prefix and "," in rest:
            pieces = re.split(r",\s*то\b",rest,maxsplit=1,flags=re.I)
            a,b = pieces if len(pieces)==2 else rest.split(",",1)
        elif prefix.endswith(","):
            a,b = rest,prefix[:-1]
        else:
            raise IncompleteCard("Разделите условие A и следствие B запятой.")
        if not a.strip():
            raise IncompleteCard("Условие A отсутствует. Что должно произойти?")
        if not b.strip():
            raise IncompleteCard("Следствие B отсутствует. Что из этого следует?")
        return a.strip(),b.strip()
    raise IncompleteCard("Не вижу границу условия A и следствия B. Укажите обе части через запятую.")


def expanded_clause(encoder, text):
    """Preserve adjuncts that cannot live in a rule's separate place/time fields."""
    morph = encoder.morph
    if not re.fullmatch(r"[а-яёА-ЯЁ\s]+",text):
        return None
    words = text.lower().split()
    def reading(w,pos):
        return next((p for p in morph.parse(w) if p.is_known and p.tag.POS==pos),None)
    verbs = [(i,reading(w,"VERB")) for i,w in enumerate(words)]
    verbs = [(i,v) for i,v in verbs if v and "indc" in v.tag]
    if len(verbs)!=1:
        return None
    i,verb = verbs[0]
    neg = i>0 and words[i-1]=="не"
    left,right = words[:i-int(neg)],words[i+1:]
    prefix = "+ "+("!" if neg else "")
    action = words[i]

    # An unstressed object pronoun can precede the predicate.
    if len(left)==2 and not right and PRONOUN.fullmatch(left[-1]):
        normal = left[:1]+words[i-int(neg):]+left[1:]
        return encoder.relation_lists(" ".join(normal))

    if verb.normal_form=="быть":
        if len(left)==2 and left[0]=="у" and len(right)==1:
            owner = encoder.noun_list(left[1:],"gent")
            obj = encoder.noun_list(right,"gent" if neg else "nomn")
            if owner and obj:
                return [f"{prefix}r {owner[0]} {action}/у {obj[0]}"]
        if not left and len(right)==1 and reading(right[0],"ADVB"):
            return [f"{prefix}p ~ {action}/{right[0]}"]
        if not left and len(right)==2:
            adj = reading(right[0],"ADJF")
            subject = encoder.noun_list(right[1:],"nomn")
            if adj and adj.tag.case=="nomn" and subject:
                return [f"{prefix}p {subject[0]} {action}/{right[0]}"]

    subjects = encoder.noun_list(left,"nomn")
    if len(subjects)==1 and len(right)==1 and reading(right[0],"INFN"):
        return [f"{prefix}p {subjects[0]} {action}/{right[0]}"]

    # Keep a modifier on the predicate. A dated premise must never be
    # discharged by the corresponding bare event.
    for j in (0,len(words)-1):
        w = words[j]
        if not reading(w,"ADVB") or w in ("не","ни","нет"):
            continue
        base = encoder.relation_lists(" ".join(words[:j]+words[j+1:]))
        if base and not base.joint and len(base.lines)==1:
            parts = base.lines[0].split()
            if parts[1].lstrip("!") in ("p","r") and parts[3]==action:
                parts[3] += "/"+w
                return [" ".join(parts)]
    return None


def read_part(encoder, text):
    # Prefer the ordinary structured parser. Resort to the frozen network
    # only on this clause, never on the unsplit conditional.
    draft = encoder.relation_lists(text,split=True)
    if not draft:
        draft = expanded_clause(encoder,text)
    if not draft and hasattr(encoder,"pair"):
        draft = encoder.draft(text+".","")
    if isinstance(draft,list):
        return draft
    if draft and not draft.joint:
        return draft.lines
    return []


def bare(line):
    return re.sub(r"^\+ @\S+ ","+ ",line)


def check_part(guard, part, lines):
    if not lines or not any(w.isalpha() for w in part):
        raise IncompleteCard("Нет полной карточки.")
    for line in lines:
        words = bare(line).split()
        if len(words)<4 or words[0]!="+" or words[1].lstrip("!") not in ("p","m","r","h") or (
                len(words)!=(5 if words[1].lstrip("!")=="r" else 4) or
                any(w.split(":")[0] in ("_","<?>","<turn>") or len(w.encode())>=96 for w in words[2:])):
            raise IncompleteCard("Нужна простая карточка без пустых полей.")
    guard.check(part,lines)
    # Lemma coverage alone cannot certify the tense of a learned reading.
    predicates = [line.split()[3].split("/")[0].lower() for line in map(bare,lines)
                  if line.split()[1].lstrip("!") in ("p","r")]
    for w in re.findall(r"[а-яё]+",part.lower()):
        verb = guard.morph.parse(w)[0]
        if verb.tag.POS=="VERB" and verb.tag.tense=="futr" and w not in predicates:
            raise IncompleteCard(f"Не сохранено будущее время «{w}».")
    if set(PRONOUN.findall(part.lower())) - set(PRONOUN.findall(" ".join(lines).lower())):
        raise IncompleteCard("Потеряно местоимение.")


def label(side,part,error):
    name = "Условие A" if side==0 else "Следствие B"
    return IncompleteCard(f"{name} «{part}». {error}")


def compile_rule(encoder, text):
    parts = split_condition(text)
    if not parts:
        return None
    guard = CardGuard(encoder.morph)
    sides = []
    for side,part in enumerate(parts):
        try:
            lines = []
            segments = re.split(r",?\s+и\s+",part,flags=re.I) if not side else [part]
            # Keep coordinated lists intact if the ordinary parser can
            # distribute them. Otherwise check each complete premise.
            shared = encoder.relation_lists(part) if len(segments)>1 else None
            if shared and not shared.joint:
                check_part(guard,part,shared.lines)
                lines = shared.lines
            else:
                for segment in segments:
                    # A rule trigger must not silently fire at both 07:00 and 19:00.
                    plain,when = extract(segment,encoder.morph,require_exact=not side)
                    cards = stamp(read_part(encoder,plain),when)
                    check_part(guard,segment,cards)
                    lines.extend(cards)
            if len(lines)>(1 if side else 6):
                raise IncompleteCard("Допустимы до шести посылок и одно следствие.")
            sides.append(" & ".join(line[2:] for line in lines))
        except AmbiguousHour:
            raise
        except (ValueError,IndexError,AssertionError,RuntimeError) as exc:
            reason = str(exc) if isinstance(exc,IncompleteCard) else "Не удалось разобрать."
            raise label(side,part,reason) from exc
    return ("?" if text.endswith("?") else "+")+" if "+" > ".join(sides)


def participants(atom):
    i = int(atom[0].startswith("@"))
    return [i+1,i+3] if atom[i].lstrip("!") in ("r","h") else [i+1]


def bind_rule(text, lines, guard):
    """Bind third-person references only within this rule after coverage checks."""
    parts = split_condition(text)
    if not parts:
        return lines, []
    sign = "?" if text.endswith("?") else "+"
    if len(lines)!=1 or not lines[0].startswith(sign+" if ") or lines[0].count(" > ")!=1:
        raise IncompleteCard("Нужно целое правило с условием A и следствием B.")
    left,right = lines[0][5:].split(" > ")
    premises = left.split(" & ")
    for i,atoms in enumerate((premises,[right])):
        try:
            check_part(guard,parts[i],["+ "+x for x in atoms])
        except IncompleteCard as exc:
            raise label(i,parts[i],exc) from exc

    candidates = {}
    def reference(w):
        forms = {"он":"м","она":"ж","оно":"ср","они":"мн"}
        return {forms[p.normal_form] for p in guard.morph.parse(w)
                if p.tag.POS=="NPRO" and p.normal_form in forms}

    for premise in premises:
        atom = premise.split()
        for j in participants(atom):
            name,_,tag = atom[j].partition(":")
            if reference(name):
                raise label(0,parts[0],"Назовите участника вместо «"+name+"».")
            if name=="~" or PRONOUN.fullmatch(name):
                continue
            gender = tag.split(":")[0]
            if gender.endswith("+мн"):
                gender = "мн"
            if gender not in ("м","ж","ср","мн"):
                gender = None
            noun = next((p for p in guard.morph.parse(name) if p.tag.POS=="NOUN"),None)
            if not gender and noun and "Name" not in noun.tag:
                gender = {"femn":"ж","masc":"м","neut":"ср"}.get(noun.tag.gender)
            candidates[name] = (gender,noun.tag.animacy if noun else None)

    links = []
    atom = right.split()
    for j in participants(atom):
        w = atom[j].split(":")[0]
        genders = reference(w)
        if not genders:
            continue
        choices = [n for n,(g,a) in candidates.items() if not g or g in genders]
        # In a subject continuation prefer the sole animate referent over
        # an inanimate direct object. Never decide between two people.
        if j==participants(atom)[0] and len(choices)>1 and any(candidates[n][1]=="anim" for n in choices):
            choices = [n for n in choices if candidates[n][1]!="inan"]
        if len(choices)!=1:
            reason = " или ".join(choices)+"?" if choices else "Нет подходящего участника в A."
            raise label(1,parts[1],f"Кого означает «{w}»? {reason}")
        atom[j] = choices[0]
        links.append(f"{w} → {atom[j]}")
    if links:
        try:
            guard.check("",["+ "+" ".join(atom)])
        except IncompleteCard as exc:
            raise label(1,parts[1],exc) from exc
    return [sign+" if "+left+" > "+" ".join(atom)], links
