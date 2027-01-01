"""Semantic checks for the validated wire commands of one dialog turn."""
from dataclasses import dataclass
from functools import lru_cache
import re
from dialog_time import IncompleteCard, verify_time
from dialog_nominals import named
from dialog_assembly import naming
from morph_actions import comparative, person_name, item_noun

PRONOUN = re.compile(r"(?<!\w)(я|ты|мы|вы|меня|мне|мной|мною|тебя|тебе|тобой|тобою|нас|нам|нами|вас|вам|вами|он[аои]?|его|него|е[её]|не[её]|ему|нему|ей|ней|ею|нею|н[её]м|ним|им|ими|ними|их|них)(?!\w)", re.I)
TOKEN = re.compile(r"\d{1,2}:\d{2}|[+-]?\d+(?:[.,]\d+)?|[^\W\d_]+|[<>≤≥]=?")
# These prepositions carry order, bounds or position even without a noun.
RELATORS = frozenset(("до","после","перед","между","за","под","над","через",
                      "около","возле","внутри","вне","среди","вдоль","вокруг","от","из",
                      "когда","пока","спустя","уже","ещё","еще"))
NEGATION = {"не","нет","без"}


@dataclass(frozen=True)
class Atom:
    kind: str
    neg: bool
    subject: str
    action: str
    value: str
    place: tuple = ()
    participant: tuple = ()
    plural: bool = False


def fields(lines):
    """Read only semantic slots, never gender labels or control characters.
    The backend has already checked arity and syntax, including embedded atoms.
    """
    atoms, times, speakers = [], set(), []
    for line in lines:
        place = participant = ()
        words = iter(line.split()[1:])
        for item in words:
            if item.startswith("@"):
                if item[1:].isdigit():
                    times.add(int(item[1:]))
            elif item.startswith(("%","^")):
                pair = tuple(item[1:].split(":")[:2])
                if item.startswith("^") or pair[0]=="datv" or pair[0].endswith("/acc"):
                    participant = pair
                else:
                    place = pair
            elif item.startswith("R:"):
                speakers.append(item[2:])
            elif item not in ("if","U","&",">","где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём"):
                kind = item.lstrip("!")
                subject,_,tag = next(words).partition(":")
                action = next(words) if kind in ("r","s") else ""
                value = "" if kind=="s" else next(words).partition(":")[0]
                atoms.append(Atom(kind,item.startswith("!"),subject,action,value,place,participant,
                                  tag.split(":")[0].split("+")[-1]=="мн"))
    return atoms,times,speakers


class CardGuard:
    def __init__(self, morph):
        self.morph = morph

    @lru_cache(maxsize=4096)
    def form(self, word):
        if not word.isalpha():
            return word.replace(",","."),None
        parses = self.morph.parse(word.lower())
        # Prefer declarative forms to homonymous imperatives in statements.
        best = next((p for p in parses if "impr" not in p.tag),parses[0])
        # Capitalization disambiguates a person's name from an inflected
        # common noun, including when checking the proposed nominative.
        if len(word)>1 and word.istitle() and best.tag.POS=="NOUN":
            best = person_name(parses) or best
        pos = best.tag.POS
        word = word.lower()
        if comparative(self.morph,word):
            pos = "COMP"
        # A comparative does not assert the positive degree.
        lemma = word if pos=="COMP" or word in RELATORS else best.normal_form
        if pos=="PRTS":
            lemma = "pass/"+lemma
        return lemma.replace("ё","е"), pos

    @lru_cache(maxsize=4096)
    def noun_lemmas(self, word):
        # Equally likely noun parses can differ in lemma (e.g. в парке).
        parses = self.morph.parse(word.lower())
        if word.istitle() and self.form(word)!=self.form(word.lower()):
            return {self.form(word)[0]}
        return {p.normal_form.replace("ё","е") for p in parses
                if p.tag.POS=="NOUN" and (p.score==parses[0].score or "Pltm" in p.tag)}

    def keys(self, field):
        # Input words can be oblique. Only card fields are already in
        # canonical form, even when another name has that inflected spelling.
        return [w.lower().replace("ё","е") if w.istitle() and any(
                    "Name" in p.tag and p.tag.case=="nomn" and p.normal_form==w.lower()
                    for p in self.morph.parse(w)) else self.form(w)[0]
                for w in TOKEN.findall(field)]

    @lru_cache(maxsize=4096)
    def noun_numbers(self,word,case):
        return frozenset((p.normal_form.replace("ё","е"),p.tag.number)
                         for p in self.morph.parse(word.lower())
                         if p.is_known and p.tag.POS=="NOUN" and "Abbr" not in p.tag
                         and p.tag.case==case)

    def lost_plural(self,atom,words):
        # Compare nominative mentions of this noun only. A singular member
        # of a coordinated subject need not agree with the plural verb.
        if atom.plural or not atom.subject.isalpha() or atom.kind not in ("r","p","m"):
            return False
        forms=self.noun_numbers(atom.subject,"nomn")
        if not forms or any(n=="plur" for _,n in forms):
            return False
        lemmas={k for k,_ in forms}
        # Existential negation and counted objects govern the genitive.
        genitive=(atom.kind=="p" and atom.neg and atom.value=="есть") or atom.action=="количество"
        case="gent" if genitive else "nomn"
        # A prepositional complement can look like a plural nominative.
        mentions={n for i,w in enumerate(words)
                  if not i or self.form(words[i-1])[1]!="PREP"
                  for k,n in self.noun_numbers(w,case) if k in lemmas}
        return mentions=={"plur"}

    def check(self, text, lines, *, edited=False, replacements=()):
        text = verify_time(text,lines,self.morph)
        atoms,times,speakers = fields(lines)
        if text and len(atoms)==1 and atoms[0].kind=="m" and "называется" in text.lower():
            a=atoms[0]
            if (not a.neg and lines[0].startswith("+ m ") and
                    named(self.morph,text)==(a.subject.casefold(),a.value.casefold())):
                # The copula is represented by membership with reversed roles.
                text = a.subject+" — "+a.value
        if text and len(atoms)==1 and atoms[0].kind=="m" and "зовут" in text.lower():
            a = atoms[0]
            if (not a.neg and naming(self.morph,text)==(a.subject,a.value)
                    and text.endswith("?")==lines[0].startswith("? ")):
                text = a.subject+" — "+a.value
        original = TOKEN.findall(text)
        tokens = [w.lower() for w in original]
        source = [self.form(w)[0] for w in original]
        covered = set()
        for line in lines:
            words = line.split()
            start = 1+int(words[1].startswith("@"))
            if words[0]=="?" and words[start] in ("где","когда","сколько","во-сколько","куда","откуда","на-ком","на-чём"):
                covered.update(words[start].split("-"))
                if words[start]=="во-сколько":
                    if not re.search(r"\bво\s+сколько\b",text,re.I):
                        raise IncompleteCard("Проверьте вопрос о часе.")
                    covered.discard("во")
        if lines[0].startswith("? ") and "если" not in tokens:
            required = set(tokens) & {"где","когда","сколько","куда","откуда","кто"}
            if "на" in tokens:
                if any(a=="на" and b in ("ком","чем","чём") for a,b in zip(tokens,tokens[1:])):
                    required.update(("на","ком" if "ком" in tokens else "чём"))
            if "кто-то" in text.lower() and "кто" not in text.lower().replace("кто-то",""):
                required.discard("кто")
            if tokens[:2]==["у","кого"] and any(a.kind=="h" and a.subject=="кто" for a in atoms):
                required.add("кто")
            targets = covered | ({"кто"} if any(a.subject=="кто" for a in atoms) else set())
            # pymorphy also tags instrumental «чем» as a conjunction.
            # Only a comparative predicate licenses the conjunction here.
            comparison = any(comparative(self.morph,a.action.split("/")[0])
                             or a.action.split("/")[0] in ("более","менее")
                             for a in atoms if a.action)
            for role,marker in (("ablt","чем"),("datv","кому"),("с","кем")):
                if marker in tokens and not (marker=="чем" and
                        (comparison or "чём" in required)):
                    required.add(marker)
                if any(a.participant==(role,marker) for a in atoms):
                    targets.add(marker)
            if required!=targets and text:
                raise IncompleteCard("Проверьте поле вопроса «"+"», «".join(sorted(required ^ targets))+"».")
        if "чём" in covered:
            covered.update(("чем",self.form("чём")[0]))
        if "ком" in covered:
            covered.add(self.form("ком")[0])
        argument_positions = set()
        predicates = set()
        problems = []
        if "почти" in tokens or any(x=="чуть" and y=="не" for x,y in zip(tokens,tokens[1:])):
            raise IncompleteCard("Не могу утверждать, что действие произошло или не произошло.")
        if re.search(r"\bчтобы\b",text,re.I):
            raise IncompleteCard("Желаемое событие нельзя записать как факт.")
        reported = re.search(r",\s*что\s+",text,re.I) or any(
            word=="что" and i and source[i-1] in ("сказать","говорить","сообщить","рассказать")
            for i,word in enumerate(tokens))
        if reported and any(not re.match(r"^[+?] (?:@\S+ )?(?:R:\S+ |!?s )",line)
                            for line in lines):
            raise IncompleteCard("Нельзя записать содержание сообщения как факт.")
        # An intention and its infinitive complement are not separate events.
        if ({"хотеть","обещать","пообещать"} & set(source) and
                any(self.form(w)[1]=="INFN" for w in original)):
            for atom in atoms:
                if atom.kind in ("p","r") and self.form((atom.action or atom.value).split("/")[0])[0] not in (
                        "хотеть","обещать","пообещать"):
                    raise IncompleteCard("Нельзя записать намерение или обещание как выполненное действие.")
        if "уметь" in source and any(self.form(w)[1]=="INFN" for w in original):
            if not any(a.kind in ("p","r") and "/" in (a.action or a.value)
                       and self.form((a.action or a.value).split("/")[0])[0]=="уметь"
                       for a in atoms):
                raise IncompleteCard("Умение и действие должны остаться одним сказуемым.")
        for field in speakers:
            covered.update(self.keys(field))
        for a in atoms:
            if self.lost_plural(a,original):
                problems.append(f"У субъекта «{a.subject}» потеряно множественное число.")
            subject = self.keys(a.subject)
            value = self.keys(a.value)
            action = self.keys(a.action)
            same = subject and subject==value
            if not same and a.subject.isalpha() and a.value.isalpha():
                same = self.noun_lemmas(a.subject) & self.noun_lemmas(a.value)
            if same:
                # A copied pointer is not evidence for a second argument.
                repeated = len(subject)==1 and source.count(subject[0])>=2
                if not (a.kind=="r" and repeated):
                    problems.append(f"Совпали субъект и значение «{a.subject}» и «{a.value}».")
            covered.update(subject+action+value)
            # A word like «старого» has a noun homonym. Accept the
            # adjective only if the entire governed group yields this key.
            groups=[]
            if a.kind=="h":
                groups.append((a.subject,True))
            if a.kind in ("h","r"):
                groups.append((a.value,False))
            for name,animate in groups:
                if "/" not in name:
                    continue
                from dialog_items import parse
                size=len(name.split("/"))
                for j in range(len(tokens)-size+1):
                    if animate and (not j or tokens[j-1]!="у"):
                        continue
                    group=parse(self.morph," ".join(tokens[j:j+size]),"gent",animate=animate)
                    if group and group.token().split(":")[0]==name:
                        argument_positions.update(range(j,j+size))
            # Object case can disambiguate an oblique name or a noun whose
            # most likely isolated reading is an abbreviation or a verb.
            if a.subject.istitle() and a.kind in ("p","r","s"):
                for i,word in enumerate(original):
                    if word==a.subject and any("Name" in p.tag and p.tag.case=="nomn"
                            for p in self.morph.parse(word)):
                        argument_positions.add(i)
                        break
            if a.kind=="r" and a.value.isalpha():
                case={"в":"accs","на":"accs","к":"datv","с":"gent",
                      "от":"gent","из":"gent"}.get(a.action.split("/")[-1],"accs")
                for i,word in enumerate(tokens):
                    if any(p.is_known and p.tag.POS=="NOUN" and p.tag.case==case and
                           "Abbr" not in p.tag and p.normal_form.replace("ё","е")==a.value.lower().replace("ё","е")
                           for p in self.morph.parse(word)):
                        argument_positions.add(i)
                        break
            if a.place:
                relation,location = a.place
                cases = {"вдоль":("gent",),"на":("loct","loc2"),"в":("loct","loc2"),
                         "за":("ablt",),"под":("ablt",),"над":("ablt",),"перед":("ablt",),
                         "у":("gent",),"около":("gent",),"возле":("gent",)}.get(relation)
                # Check the lemma and the case on the SAME parse. In "на поляне"
                # the nominative of a different noun may have a higher score.
                matches = [i+1 for i,w in enumerate(tokens[:-1]) if self.form(w)[0]==relation
                           and any(p.is_known and p.tag.POS=="NOUN" and "Abbr" not in p.tag and
                                   (not cases or p.tag.case in cases) and
                                   p.normal_form.replace("ё","е")==location.lower().replace("ё","е")
                                   for p in self.morph.parse(tokens[i+1]))]
                if relation=="наречие":
                    matches=[i for i,w in enumerate(tokens) if w==location and
                             any(p.is_known and p.tag.POS=="ADVB" for p in self.morph.parse(w))]
                if text and not matches:
                    problems.append(f"Не совпадает место «{relation} {location}».")
                for index in matches:
                    covered.add(source[index])
                for part in a.place:
                    covered.update(self.keys(part))
            if a.participant:
                role,other = a.participant
                prep = role.partition("/")[0] if role.endswith(("/acc","/gent","/datv")) or role=="с" else ""
                case = ("accs" if role.endswith("/acc") else "gent" if role.endswith("/gent")
                        else "datv" if role=="к/datv" else "ablt" if role=="с" else role)
                target = other.lower().replace("ё","е")
                matches = False
                for i,w in enumerate(tokens):
                    before = tokens[i-1] if i else ""
                    if prep and before!=prep and not (prep in ("к","с") and before==prep+"о"):
                        continue
                    if not prep and before in ("с","со","к","ко","по","за","под","перед","над"):
                        continue
                    if any(p.tag.POS in ("NOUN","NPRO") and p.tag.case==case
                           and (w==other.lower() or p.normal_form.replace("ё","е")==target)
                           for p in self.morph.parse(w)):
                        matches = True
                        # In context the case check above resolves nominal
                        # homonyms, including a word also parsed as a verb.
                        argument_positions.add(i)
                        break
                if text and not matches:
                    problems.append(f"Не совпадает участник «{role} {other}».")
                covered.update(self.keys(other))
                if prep:
                    covered.add(prep)
            predicates.update(action)
            if a.kind=="p":
                predicates.update(value)
        if not text:
            if problems:
                raise IncompleteCard(" ".join(problems))
            return
        # Explicit lexical corrections change the target word in this draft.
        for old,new in replacements:
            if self.form(new)[0] in covered:
                covered.add(self.form(old)[0])
        lost = self.missing_words(lines,atoms,times,original,covered,predicates,edited,argument_positions)
        if lost:
            problems.insert(0,"Потеряно " + ", ".join("«"+s+"»" for s in dict.fromkeys(lost))+".")
        if not edited and any(a.neg for a in atoms) and not (set(tokens) & (NEGATION | {"ни"})):
            problems.append("В карточке появилось лишнее отрицание.")
        if problems:
            raise IncompleteCard(" ".join(dict.fromkeys(problems)))

    def held_words(self, tokens, atoms):
        """Resolve only object slots governed by possession, including lists."""
        values = {(a.neg,a.value.lower().replace("ё","е")) for a in atoms if a.kind=="h"}
        if not values:
            return set()
        matched = set()
        for i,op in enumerate(tokens):
            if op not in ("есть","нет"):
                continue
            neg = op=="нет"
            j = i+1
            while j<len(tokens):
                noun = item_noun(self.morph.parse(tokens[j]),"gent" if neg else "nomn")
                if not noun or (neg,noun.normal_form.replace("ё","е")) not in values:
                    break
                matched.add(j)
                j += 1
                if j<len(tokens) and tokens[j]=="и":
                    j += 1
        return matched

    def missing_words(self, lines, atoms, times, original, covered, predicates, edited, argument_positions):
        tokens = [w.lower() for w in original]
        forms = [self.form(w) for w in original]
        negative = sum(a.neg for a in atoms)
        negative_predicates = set()
        for a in atoms:
            words = self.keys(a.action or a.value)
            if a.neg:
                negative_predicates.update(words)
            elif "не" in words:
                # A named numeric bound may encode its own polarity.
                negative += 1
                negative_predicates.update(words)
        held = self.held_words(tokens,atoms)
        has = any(a.kind=="h" for a in atoms)
        group = any("+" in a.subject for a in atoms)
        lost = []
        for i,(word,(key,pos)) in enumerate(zip(tokens,forms)):
            if i in held:
                continue
            if ":" in word:
                hours,minutes = map(int,word.split(":"))
                if hours>=24 or minutes>=60 or hours*60+minutes not in times:
                    lost.append(word)
                continue
            if word in NEGATION:
                if not negative:
                    lost.append(word)
                    continue
                negative -= 1
                if word=="не" and i+1<len(forms):
                    predicate,role = forms[i+1]
                    if role in ("VERB","ADJS","ADJF","PRTS","COMP") and predicate not in negative_predicates:
                        lost.append(word+" "+tokens[i+1])
                continue
            if word=="ни":
                if not any(a.neg for a in atoms):
                    lost.append(word)
                continue
            if word in ("каждый","каждая","каждое") and i==0 and len(atoms)==1 and atoms[0].kind=="b":
                continue
            if (word=="это" and i>0 and len(atoms)==1 and atoms[0].kind in ("b","m")
                    and i+1<len(tokens) and tokens[i-1]==atoms[0].subject.lower()):
                continue
            if word=="есть" and has and "у" in tokens:
                continue
            if word=="вместе" and group:
                continue
            if word in ("каждый","каждая","поодиночке") and len(atoms)>1 and not group:
                continue
            if word in ("сам","сама","один","одна") and lines[0].startswith("?") and not group:
                if i==len(tokens)-1 or (i and i+1<len(tokens) and forms[i+1][1]=="VERB"):
                    continue
            if word in ("или","либо") or (word=="если" and not any(
                    line.startswith(("+ if ","? if ")) for line in lines)):
                lost.append(word)
                continue
            if i in argument_positions:
                continue
            # A destination is not a direct object. Check the governing
            # preposition against the actual noun, not just the bag of words.
            prep = {"во":"в","ко":"к","со":"с"}.get(word,word)
            cases = {"в":"accs","на":"accs","к":"datv","с":"gent","из":"gent","от":"gent"}
            if prep in cases and i+1<len(tokens):
                forms_here = {p.normal_form.replace("ё","е") for p in self.morph.parse(tokens[i+1])
                              if p.is_known and p.tag.POS=="NOUN" and p.tag.case==cases[prep]}
                for atom in atoms:
                    if (atom.kind=="r" and atom.value.lower().replace("ё","е") in forms_here
                            and not atom.action.endswith("/"+prep)
                            and not atom.place and not atom.participant
                            and ":на:" not in atom.action):
                        lost.append(word)
                        break
            # A capital letter after a noun can distinguish two entities.
            label = i and len(word)==1 and original[i].isupper() and forms[i-1][1]=="NOUN"
            if label:
                # A letter is an identifier, not an abbreviation to lemmatize.
                if not any(a.subject.endswith("/"+original[i]) and
                           self.form(a.subject.split("/")[0])[0]==forms[i-1][0] for a in atoms):
                    lost.append(original[i])
                continue
            if word not in RELATORS and (pos in ("PREP","CONJ","INTJ")
                    or (pos=="PRCL" and word in ("ли","же","ведь","вот"))):
                continue
            if edited and PRONOUN.fullmatch(word):
                # Explicit user resolution is archived separately by Draft.save.
                continue
            # A verb accidentally copied as a class or participant is still lost.
            if pos=="NOUN" and covered.intersection(self.noun_lemmas(original[i])):
                continue
            if key not in covered or (pos in ("VERB","PRTS","COMP") and key not in predicates):
                lost.append(word)
        return lost
