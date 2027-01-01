"""Separate descriptive words only when the remaining assertion is entailed."""
import re
from dialog_time import IncompleteCard

WORDS = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
DURATION = {"ещё","еще","долго","немного"}
# Non-intersective or temporal adjectives cannot simply be removed.
UNSAFE = frozenset(("бывший будущий мнимый предполагаемый возможный вероятный прошлый "
                    "предстоящий очередной ожидаемый ложный поддельный искусственный "
                    "ненастоящий потенциальный следующий последний предыдущий вчерашний "
                    "сегодняшний завтрашний предварительный условный воображаемый "
                    "планируемый игрушечный нарисованный вымышленный").split())


def modifier(adj, noun):
    return (adj.is_known and adj.tag.POS=="ADJF" and adj.normal_form not in UNSAFE
            and not {"Apro","Anum","Supr","Poss"}.intersection(adj.tag.grammemes)
            and noun.is_known and noun.tag.POS=="NOUN" and "Abbr" not in noun.tag
            and adj.tag.number==noun.tag.number and adj.tag.case==noun.tag.case
            and (adj.tag.number=="plur" or adj.tag.gender==noun.tag.gender))


def separate(text,morph,removed=None):
    """One positive clause. Preserve original spelling and order, including ё."""
    matches = list(WORDS.finditer(text))
    words = [m[0].casefold() for m in matches]
    if not words:
        return text,()
    forms = [morph.parse(w) for w in words]
    sensitive = {"не","ни","нет","без","если","почти","чуть","едва","лишь","только",
                 "или","либо","кроме","самый","самая","самое","самые"}
    # Only a preverbal "not yet" attached to a past event licenses
    # plain negation. Keep the adverb on the same negative card.
    if (words.count("не")==1 and not (sensitive-{"не"}).intersection(words)
            and re.fullmatch(r"[а-яёА-ЯЁ ]+[.?!]?",text)):
        i=words.index("не")
        if (i>0 and words[i-1] in ("ещё","еще") and i+1<len(words)
                and forms[i+1][0].tag.POS=="VERB" and forms[i+1][0].tag.tense=="past"
                and sum(row[0].tag.POS=="VERB" for row in forms)==1):
            m=matches[i-1]
            return " ".join((text[:m.start()]+text[m.end():]).split()),(m[0],)
    if sensitive.intersection(words) or "," in text or ";" in text:
        return text,()
    if any((p.tag.POS=="INFN" and not (words[i]=="есть" and "у" in words[:i]))
           or p.normal_form in ("хотеть","пообещать","обещать")
           for i,row in enumerate(forms) for p in row if p.is_known):
        return text,()
    verbs = [i for i,row in enumerate(forms) if
             not (i and forms[i-1][0].tag.POS=="PREP") and
             any(p.is_known and p.tag.POS=="VERB" and "indc" in p.tag for p in row)]
    remove = set()
    if len(verbs)==1:
        v=verbs[0]
        # A possessive determiner belongs to an overt subject. Never
        # replace a personal pronoun in object position with an owner.
        if (v==2 and words[0] in ("их","его","её","ее") and
                any(n.is_known and n.tag.POS=="NOUN" and n.tag.case=="nomn"
                    and n.tag.animacy=="anim" for n in forms[1])
                and any(p.tag.POS=="VERB" and "tran" in p.tag for p in forms[v])
                and any(p.tag.POS=="NOUN" and p.tag.case=="accs"
                        for row in forms[v+1:] for p in row)):
            remove.add(0)
        for i,w in enumerate(words):
            if w in ("рано","поздно") and any(p.tag.POS=="ADVB" for p in forms[i]):
                remove.add(i)
            # A particular numbered object entails the unqualified event.
            if i==v+1 and i+1<len(words) and any(
                    a.is_known and a.tag.POS=="ADJF" and "Anum" in a.tag
                    and a.normal_form not in UNSAFE and a.tag.case=="accs"
                    and n.tag.POS=="NOUN" and n.tag.case=="accs" and n.is_known
                    and a.tag.number==n.tag.number and (a.tag.number=="plur" or a.tag.gender==n.tag.gender)
                    for a in forms[i] for n in forms[i+1]):
                remove.add(i)
    if len(verbs)==1 and not text.endswith("?"):
        # Retain discourse order and relative time verbatim. They can
        # qualify a positive assertion without yielding a calendar date.
        if words[0] in ("затем","позже","потом"):
            remove.add(0)
        if len(words)>2 and words[0] in ("перед","после"):
            case = "ablt" if words[0]=="перед" else "gent"
            # After + genitive is temporal. Before + instrumental
            # can also denote position, so require a time of day there.
            if any(p.tag.POS=="NOUN" and p.tag.case==case and (words[0]=="после" or
                   p.normal_form in {"рассвет","закат","восход","полдень","полночь",
                                    "утро","вечер","ночь","день"}) for p in forms[1]):
                remove.update((0,1))
    for i,w in enumerate(words):
        # Ordinals modify a location just like other agreeing adjectives.
        if (i and i+1<len(words) and forms[i-1][0].tag.POS=="PREP" and any(
                a.is_known and a.tag.POS=="ADJF" and "Anum" in a.tag
                and a.normal_form not in UNSAFE and n.is_known and n.tag.POS=="NOUN"
                and a.tag.case==n.tag.case and a.tag.number==n.tag.number
                and (a.tag.number=="plur" or a.tag.gender==n.tag.gender)
                for a in forms[i] for n in forms[i+1])):
            remove.add(i)
            continue
        # A common animate title in apposition to an explicit name.
        # Both must be singular nominatives. Do not infer a class fact.
        if (i+1<len(words) and len(verbs)==1 and matches[i+1][0].istitle()
                and (not i or i-1 in verbs)
                and any(p.is_known and p.tag.POS=="NOUN" and p.tag.animacy=="anim"
                        and p.tag.case=="nomn" and p.tag.number=="sing"
                        and not p.tag.grammemes.intersection({"Name","Surn","Patr"})
                        for p in forms[i])
                and any(p.is_known and "Name" in p.tag and p.tag.case=="nomn" for p in forms[i+1])
                and not any("Name" in p.tag for p in forms[i])):
            remove.add(i)
            continue
        if w in DURATION:
            # Quantifiers in noun phrases (ещё один, немного молока) matter.
            start = i
            while start and words[start-1] in DURATION:
                start -= 1
            j = i+1
            while j<len(words) and words[j] in DURATION:
                j += 1
            if len(verbs)==1 and (j in verbs or (start-1 in verbs and j==len(words))):
                remove.add(i)
            continue
        if i in verbs or not any(p.tag.POS=="ADJF" and
                (p.score>=forms[i][0].score or (i and forms[i-1][0].tag.POS=="PREP"
                 and "Qual" in p.tag))
                for p in forms[i]):
            continue
        j = i+1
        while j<len(words) and forms[j][0].tag.POS=="ADJF":
            j += 1
        if j<len(words) and any(modifier(a,n) for a in forms[i] for n in forms[j]):
            remove.add(i)
    from dialog_items import location
    if site:=location(morph,text):
        remove=set(site[1])
    if not remove:
        return text,()
    # Only blanks may separate a modifier from its head.
    if any(i+1<len(words) and text[matches[i].end():matches[i+1].start()].strip()
           for i in remove):
        return text,()
    if removed is not None:
        removed.extend(sorted(remove))
    rest = tuple(matches[i][0] for i in sorted(remove))
    if len(",".join(rest).encode())>=288:
        raise IncompleteCard("Слишком длинное описание. Разделите фразу.")
    clean = text
    for i in sorted(remove,reverse=True):
        m=matches[i]
        clean=clean[:m.start()]+" "+clean[m.end():]
    return " ".join(clean.split()),rest


def attach(text,line,rest,removed,morph):
    """Bind each agreeing modifier to the slot containing its head noun.
    Verbal adverbs and unattached descriptions remain event-level qualifiers.
    """
    from dialog_guard import fields
    if not removed:
        return rest
    atom=fields([line])[0][0]
    words=WORDS.findall(text)
    roles={"subject":atom.subject}
    if atom.kind in ("h","r"):
        roles["value"]=atom.value
    if atom.place:
        roles["place"]=atom.place[1]
    if atom.participant:
        roles["participant"]=atom.participant[1]
    result=[]
    for i,word in zip(removed,rest,strict=True):
        j=i+1
        while j in removed:
            j+=1
        if j==len(words) or not any(p.tag.POS=="ADJF" for p in morph.parse(word)):
            result.append(word)
            continue
        nouns={p.normal_form for p in morph.parse(words[j]) if p.tag.POS=="NOUN" and p.is_known}
        possible=[role for role,key in roles.items() if key.casefold() in nouns|{words[j].casefold()}]
        if len(possible)!=1:
            raise IncompleteCard("Уточните, к чему относится «"+word+"».")
        result.append(possible[0]+"="+word)
    return tuple(result)
