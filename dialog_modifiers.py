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


def separate(text,morph):
    """One positive clause. Preserve original spelling and order, including ё."""
    matches = list(WORDS.finditer(text))
    words = [m[0].casefold() for m in matches]
    if not words:
        return text,()
    forms = [morph.parse(w) for w in words]
    sensitive = {"не","ни","нет","без","если","почти","чуть","едва","лишь","только",
                 "или","либо","кроме","самый","самая","самое","самые"}
    if sensitive.intersection(words) or "," in text or ";" in text:
        return text,()
    if any(p.tag.POS=="INFN" or p.normal_form in ("хотеть","пообещать","обещать")
           for row in forms for p in row if p.is_known):
        return text,()
    verbs = [i for i,row in enumerate(forms) if
             not (i and forms[i-1][0].tag.POS=="PREP") and
             any(p.is_known and p.tag.POS=="VERB" and "indc" in p.tag for p in row)]
    remove = set()
    for i,w in enumerate(words):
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
        if i in verbs or not any(p.tag.POS=="ADJF" and p.score>=forms[i][0].score for p in forms[i]):
            continue
        j = i+1
        while j<len(words) and forms[j][0].tag.POS=="ADJF":
            j += 1
        if j<len(words) and any(modifier(a,n) for a in forms[i] for n in forms[j]):
            remove.add(i)
    if not remove:
        return text,()
    # Only blanks may separate a modifier from its head.
    if any(i+1<len(words) and text[matches[i].end():matches[i+1].start()].strip()
           for i in remove):
        return text,()
    rest = tuple(matches[i][0] for i in sorted(remove))
    if len(",".join(rest).encode())>=288:
        raise IncompleteCard("Слишком длинное описание. Разделите фразу.")
    clean = text
    for i in sorted(remove,reverse=True):
        m=matches[i]
        clean=clean[:m.start()]+" "+clean[m.end():]
    return " ".join(clean.split()),rest
