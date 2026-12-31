from model import TOKEN,lex,toks,align
from corpus import parse,load,Path,collections
def locate(v,r):
    if not v:return 0
    prev=r['previous']
    text=prev if v.previous else r['text']
    assert text[v.offset:v.offset+len(v.surface)].lower()==v.surface.lower(),(text,v,v.offset)
    base=1 if v.previous else 2+len(TOKEN.findall(prev))
    return next(base+i for i,m in enumerate(TOKEN.finditer(text)) if m.start()==v.offset)

def annotate(rows,report=False):
    counts=collections.Counter()
    errors=['id\tcard\tfield\ttarget\tmarked_index\tmarked_word\told_index\told_word\tmarker']
    labels=['claim.subject','claim.action','claim.value','premise.subject','premise.action','premise.value','speaker']
    raw=[line for f in sorted(Path('batches').glob('*.txt')) for line in f.read_text().splitlines() if line.strip()]
    assert len(raw)==len(rows)-160==1840
    for r in rows[:160]:
        ts=[w.lower() for w in toks(r)]
        r['_ptr']=[[0 if not v else ts.index(v) if ts.count(v)==1 else -100 for v in lex(c)] for c in r['cards']]
        counts['unmarked_masked']+=sum(i<0 for pp in r['_ptr'] for i in pp)
    for r,line in zip(rows[160:],raw):
        q=parse(line,r['id'],locate=True)
        assert q==r, (q,r)
        ts=toks(r)
        ptr=[]
        issues=False
        for j,c in enumerate(q['cards']):
            pp=[]
            for label,v in zip(labels,lex(c)):
                pos=locate(v,r)
                pp.append(pos)
                if not v:continue
                counts['total']+=1
                counts['implicit' if v.implicit else 'explicit']+=1
                if not report:continue
                old=align(ts,v)
                if pos==old:continue
                issues=True
                counts['miss' if old<0 else 'same_surface' if ts[old].lower()==ts[pos].lower() else 'different']+=1
                counts['implicit_wrong' if v.implicit else 'explicit_wrong']+=1
                counts[label]+=1
                errors.append('\t'.join(map(str,[r['id'],j+1,label,v,pos,ts[pos],old,ts[old] if old>0 else '', 'implicit' if v.implicit else 'explicit'])))
            ptr.append(pp)
        counts['rows_with_errors']+=issues
        r['_ptr']=ptr
    if report:
        Path('diagnostics/alignment.tsv').write_text('\n'.join(errors)+'\n')
        print(counts)
    return counts
if __name__=='__main__':annotate(load('train.jsonl'),True)
