"""Optional morphology for an already decoded Card. No slot or pointer changes."""
from functools import lru_cache
from safeguards import morph
import model as M

@lru_cache(maxsize=32768)
def parses(s):
    return tuple(morph().parse(s))

def key(s):
    return s.lower().replace("ё","е")

def choose(word, prior, role, kind, left=''):
    """Prefer named entities for capitalized participants. Tie-break by contextual edit."""
    s=word.lower()
    if not s.isalpha() or not prior:
        return prior
    if role=='action' or (role=='value' and kind=='PROPERTY'):
        return s
    variants=parses(s)
    if not variants[0].is_known:
        return prior
    proper=role=='speaker' or word.istitle() and (role=='subject' or kind=='RELATION')
    governed=left.lower() in {'у','от','для','без','из','после','словам','про','к','с','о','об'}
    if variants[0].tag.POS in ('NPRO','INFN','VERB','PRTS','PRED','ADVB','COMP'):
        if not proper or not any('Name' in p.tag for p in variants):return s
    # An edit predicted for the ending must not singularize a noun which
    # only exists in the plural. Respect the case of the actual mention.
    cases={'к':{'datv'},'ко':{'datv'},'у':{'gent'},'от':{'gent'},
           'из':{'gent'},'до':{'gent'},'возле':{'gent'},'около':{'gent'},
           'в':{'accs','loct'},'на':{'accs','loct'},'за':{'accs','ablt'},
           'перед':{'ablt'},'под':{'accs','ablt'},'с':{'gent','ablt'}}
    allowed=cases.get(left.lower())
    if not allowed and role=='subject':
        allowed={'nomn'}
    elif not allowed and role=='value' and kind=='RELATION':
        allowed={'accs'}
    if allowed:
        nouns=[p for p in variants if p.is_known and p.tag.POS=='NOUN'
               and p.tag.case in allowed and 'Abbr' not in p.tag]
        # Preserve an explicitly copied, unambiguously plural subject.
        # Mapping it to the dictionary singular changes the assertion.
        if role=='subject' and allowed=={'nomn'} and key(prior)==key(s) and (
                nouns and all(p.tag.number=='plur' for p in nouns)):
            return s
        if nouns and 'Pltm' in nouns[0].tag and not (
                proper and any('Name' in p.tag and p.tag.number=='sing' for p in nouns)):
            return nouns[0].normal_form
    scores={}
    for p in variants:
        if p.tag.POS not in ('NOUN','ADJF','PRTF') or not p.is_known:continue
        if p.tag.POS!='NOUN':
            if kind not in ('MEMBER','EXCLUDES','SUBSET'):continue
            base=p.inflect({'sing','masc','nomn'})
            if not base:continue
            form=base.word
        else:
            form=p.normal_form
        # Alternative case parses for the same lemma must not multiply its bonus.
        score=p.score
        if proper and 'Name' in p.tag and 'sing' in p.tag:score+=.8
        if p.tag.POS=='NOUN':score+=.2
        if 'nomn' in p.tag and 'sing' in p.tag and not governed:score+=.3
        if governed and 'nomn' not in p.tag:score+=.25
        if key(form)==key(prior):score+=.55
        scores[form]=max(scores.get(form,0.),score)
    if not scores:return s
    if proper and not governed and prior==s and not any('nomn' in p.tag for p in variants):
        if role=='subject' and kind in ('RELATION','MEMBER','SAID'):return s
    best=max(scores,key=scores.get)
    if key(best)==key(s):return s
    return best

def decode(row,ops,output):
    result=M.decode(row,ops,output)
    words=M.toks(row)
    for c,idx in zip(result['cards'],output[1]):
        for j,position in enumerate(idx[:7]):
            if not position:continue
            a=c if j==6 else c['claim' if j<3 else 'premise']
            field='speaker' if j==6 else M.names[j%3]
            a[field]=choose(words[position],a[field],field,a.get('kind'),words[position-1])
    return result

if __name__=='__main__':
    import sys,json,torch
    from diagnose7000 import model
    from nerve_infer import process
    torch.set_num_threads(2)
    pair=model()
    for line in sys.stdin:
        print(json.dumps(process(pair,json.loads(line),decoder=decode),ensure_ascii=False),flush=True)
