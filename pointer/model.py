"""One encoder with three ordered card slots. Lexical fields are source pointers."""
import torch, re, json, random, math, time, sys
from torch import nn
import torch.nn.functional as F
from pathlib import Path
from difflib import SequenceMatcher
from functools import lru_cache
from collections import Counter
from corpus import atom,card
K=['PAD','PROPERTY','MEMBER','HAS','RELATION','SAID','SUBSET','EXCLUDES']
S=['FACT','RUMOR','REPORT','CONDITION']
L=48
D=256
names=['subject','action','value']
FIELDS=7
TOKEN=re.compile(r'[а-яёА-ЯЁa-zA-Z]+|\d+:\d+|\d+|[^\s]')
def toks(r):
    tok=TOKEN.findall
    t=['<null>']+tok(r['previous'])+['<turn>']+tok(r['text'])
    if len(t)>L:raise ValueError(t)
    return t
def charnum(s):
    return [1+ord(c)%255 for c in s]+[0]*(24-len(s))
def features(t):
    chars=[];feats=[]
    for s in t:
        w=s.lower()
        chars.append(charnum(w[:24]))
        feats.append([float(s.istitle()),float(':' in w and w[0].isdigit()),float(w.isdigit()),float(s.isalpha()),float(s=='<null>'),float(s=='<turn>'),float(w=='не'),float(w=='нет')])
    return chars,feats
@lru_cache(None)
def sim(s,v):
    if s==v:return 2
    return SequenceMatcher(None,s.replace('ё','е'),v.replace('ё','е')).ratio()+.12*(s[:1]==v[:1])
def align(t,v):
    if not v:return 0
    idx=max(range(1,len(t)),key=lambda i:sim(t[i].lower(),v))
    return idx if sim(t[idx].lower(),v)>=.55 else -1
def edit(w,v):
    n=0
    while n<min(len(w),len(v)) and w[n]==v[n]:n+=1
    if not n or len(v)-n>3 or len(w)-n>4:return None
    return (len(w)-n,v[n:])
def lex(c):
    return [a[k] for a in [c['claim'],c['premise']] for k in names]+[c['speaker']]
def positions(r,j,t):
    if '_ptr' in r:return r['_ptr'][j]
    return [align(t,v) for v in lex(r['cards'][j])]

def rules(train):
    counts=Counter()
    for r in train:
        t=toks(r)
        for j,c in enumerate(r['cards']):
            for i,v in zip(positions(r,j,t),lex(c)):
                if i>0: counts[edit(t[i].lower(),v)]+=1
    return [(0,'')]+[k for k,n in counts.most_common() if k and k!=(0,'') and (n>=2 or "_ptr" in train[0]) and not (k[0]==0 and len(k[1])>2)]
def vector(r,ops):
    t=toks(r);chars,feats=features(t)
    chars+=[[0]*24]*(L-len(t));feats+=[[0]*8]*(L-len(t))
    labels=[];pointers=[];edits=[]
    for j in range(3):
        if j>=len(r['cards']):
            labels.append([0]+[-100]*7);pointers.append([-100]*FIELDS);edits.append([-100]*FIELDS);continue
        c=r['cards'][j];a=c['claim'];b=c['premise']
        labels.append([K.index(a['kind']),K.index(b['kind']),int(a['neg']),int(b['neg']),S.index(c['source']),int(c['missing']),c['ref'],int(c['time']>=0)])
        pp=[];ee=[]
        for i,v in zip(positions(r,j,t),lex(c)):
            op=edit(t[i].lower(),v) if i>0 else None
            pp.append(i if i>=0 else -100)
            ee.append(ops.index(op) if op in ops else -100)
        tm=c['time']
        match=next((i for i,w in enumerate(t) if re.fullmatch(r'\d+:\d+',w) and int(w.split(':')[0])*60+int(w.split(':')[1])==tm),-100)
        pointers.append(pp+[match if tm>=0 else 0]);edits.append(ee)
    return chars,feats,len(t),labels,[v if len(v)==8 else v+[-100] for v in pointers],edits,int(r['mode']=='question')
def tensors(rows,ops,dev):
    samples=[vector(r,ops) for r in rows]
    return tuple(torch.tensor(x,device=dev) for x in zip(*samples))

class Form(nn.Module):
    """Independent morphology. Inputs: characters of the chosen token and field role."""
    def __init__(self,nops):
        super().__init__()
        self.ch=nn.Embedding(256,32,padding_idx=0)
        self.role=nn.Embedding(7,16)
        self.conv=nn.Conv1d(32,128,4,padding=3)
        self.out=nn.Sequential(nn.Linear(144,128),nn.GELU(),nn.Linear(128,nops))

    def forward(self,ch,idx):
        batch=torch.arange(len(ch),device=ch.device)
        selected=ch[batch[:,None,None],idx[:,:,:7]]
        x=self.ch(selected.flatten(0,2)).transpose(1,2)
        h=self.conv(x).amax(-1).reshape(*selected.shape[:3],128)
        role=self.role.weight.expand(*h.shape[:2],-1,-1)
        return self.out(torch.cat((h,role),-1))

class ContextForm(Form):
    """Refine the suffix decision using a frozen representation at the chosen offset."""
    def __init__(self,nops):
        super().__init__(nops)
        self.context=nn.Sequential(nn.Linear(D,128),nn.GELU(),nn.Linear(128,nops))
        nn.init.zeros_(self.context[-1].weight)
        nn.init.zeros_(self.context[-1].bias)
    def forward(self,ch,idx,words):
        h=words[torch.arange(len(ch),device=ch.device)[:,None,None],idx[:,:,:7]]
        return super().forward(ch,idx)+self.context(h.detach())

class Net(nn.Module):
    def __init__(self,nops,separate=False):
        super().__init__()
        self.char=nn.Embedding(256,48,padding_idx=0)
        self.conv=nn.ModuleList(nn.Conv1d(48,72,k,padding=k//2) for k in [2,3,4])
        self.token=nn.Linear(224,D)
        self.slot=nn.Parameter(torch.randn(1,3,D)*.2)
        self.pos=nn.Parameter(torch.randn(1,L+3,D)*.045)
        self.enc=nn.TransformerEncoder(nn.TransformerEncoderLayer(D,8,768,.12,'gelu',batch_first=True,norm_first=True),5,nn.LayerNorm(D),enable_nested_tensor=False)
        self.sizes=[len(K),len(K),2,2,len(S),4,4,2]
        self.meta=nn.Linear(D,sum(self.sizes))
        self.query=nn.Linear(D,8*64)
        self.key=nn.Linear(D,8*64)
        self.change=ContextForm(nops) if separate=="context" else Form(nops) if separate else nn.Sequential(nn.Linear(D*2,128),nn.GELU(),nn.Linear(128,nops))
        self.mode=nn.Linear(D,2)
    def forward(self,ch,fea,lens,y=None,p=None,e=None,m=None,forced=None,return_words=False):
        B,T,_=ch.shape
        emb=self.char(ch).flatten(0,1).transpose(1,2)
        h=torch.cat([conv(emb).amax(-1) for conv in self.conv],-1).reshape(B,T,-1)
        x=self.token(torch.cat([h,fea],-1))
        x=torch.cat([self.slot.expand(B,-1,-1),x],1)+self.pos[:,:T+3]
        mask=torch.arange(T+3,device=x.device)[None]>=lens[:,None]+3
        z=self.enc(x,src_key_padding_mask=mask)
        return self.heads(z,mask,ch,y,p,e,m,forced,return_words)

    def heads(self,z,mask,ch,y,p,e,m,forced,return_words,confidence=False):
        B,T,_=ch.shape
        slots,words=z[:,:3],z[:,3:]
        if return_words:return words
        logits=self.meta(slots).split(self.sizes,-1)
        scores=torch.einsum('bshd,bthd->bsht',self.query(slots).view(B,3,8,64),self.key(words).view(B,T,8,64))/8
        scores=scores.masked_fill(mask[:,None,None,3:],-1e4)
        idx=scores.argmax(-1) if y is None else p.clamp_min(0)
        form_idx=idx if forced is None else forced.clamp_min(0)
        if isinstance(self.change,ContextForm):
            edits=self.change(ch,form_idx,words)
        elif isinstance(self.change,Form):
            edits=self.change(ch,form_idx)
        else:
            w=words[torch.arange(B,device=x.device)[:,None,None],form_idx[:,:,:7]]
            edits=self.change(torch.cat([slots[:,:,None].expand_as(w),w],-1))
        mode=self.mode(slots[:,0])
        if y is None:
            output=[torch.stack([a.argmax(-1) for a in logits],-1),idx,edits.argmax(-1),mode.argmax(-1)]
            if confidence:
                output.append(scores.softmax(-1).gather(-1,idx.unsqueeze(-1)).squeeze(-1))
            return output
        def ce(o,v):return F.cross_entropy(o.flatten(0,-2),v.reshape(-1),reduction='sum')/(v!=-100).sum().clamp_min(1)
        return sum(ce(a,y[:,:,i]) for i,a in enumerate(logits))+5*ce(scores,p)+ce(edits,e)+ce(mode,m)
def normalize(s,op):
    n,tail=op
    return s[:-n]+tail if 0<n<len(s) else s+tail if s and not n else s

def decode(r,ops,outputs):
    t=toks(r)
    meta,idx,ed,mode=outputs
    cards=[]
    for j,(ki,pi,ng,png,src,missing,ref,has_time) in enumerate(meta):
        if ki==0:break
        words=[]
        for i,k in zip(idx[j],ed[j]):
            s=t[i].lower() if i else ''
            words.append(normalize(s,ops[k]))
        u,a,v,x,b,y,speaker=words
        stamp=t[idx[j][-1]]
        tm=-1
        if has_time and re.fullmatch(r'\d+:\d+',stamp):
            hh,mm=map(int,stamp.split(':'))
            if hh<24 and mm<60:tm=hh*60+mm
        c=card(atom(K[ki],u,v,bool(ng),a),S[src],tm,speaker,atom(K[pi],x,y,bool(png),b),ref)
        c['missing']=missing
        cards.append(c)
    return {'cards':cards,'mode':['statement','question'][mode]}
def metrics(rows,preds):
    score=Counter();total=positive_time=0
    for row,pred in zip(rows,preds):
        answer=pred['cards'];gold=row['cards']
        total+=max(len(answer),len(gold))
        score['pair']+=answer==gold and pred['mode']==row['mode']
        score['mode']+=pred['mode']==row['mode']
        positive_time+=sum(c['time']>=0 for c in gold)
        for g,p in zip(gold,answer):
            score['exact']+=g==p
            def proj(c,k):return [c[a][k] for a in ['claim','premise']]
            for key in ['kind','neg','action']:
                score[key]+=proj(g,key)==proj(p,key)
            score['source']+=g['source']==p['source']
            score['participants']+=all(proj(g,k)==proj(p,k) for k in ['subject','value']) and g['speaker']==p['speaker']
            score['time']+=g['time']==p['time']
            score['explicit_time']+=g['time']>=0 and g['time']==p['time']
    return {k:[score[k],len(rows) if k in ('mode','pair') else positive_time if k=='explicit_time' else total] for k in 'exact kind neg source participants action time explicit_time mode pair'.split()}
def predict(net,rows,ops,dev):
    net.eval()
    with torch.no_grad():
        # No targets in the inference inputs
        xx=tensors([dict(r,cards=[],mode='statement') for r in rows],ops,dev)[:3]
        outputs=[a.tolist() for a in net(*xx)]
    return [decode(r,ops,out) for r,out in zip(rows,zip(*outputs))]
def train(n,epochs=35,legacy=False):
    dev='cuda'
    torch.manual_seed(103)
    torch.set_float32_matmul_precision('high')
    data=[json.loads(l) for l in Path('train.jsonl').read_text().splitlines()]
    if not legacy:
        from markers import annotate
        annotate(data)
    folder=Path('out' if legacy else 'diagnostics')
    folder.mkdir(exist_ok=True)
    random.Random(103).shuffle(data)
    data=data[:n]
    assert len(data)==n
    valid=[json.loads(l) for l in Path('val.jsonl').read_text().splitlines()]
    ops=rules(data);net=Net(len(ops),separate=not legacy).to(dev)
    count=sum(p.numel() for p in net.parameters())
    print(torch.cuda.get_device_name(),torch.__version__,n,count,ops,flush=True)
    assert 3000000<=count<=5000000
    inputs=tensors(data,ops,dev)
    optim=torch.optim.AdamW(net.parameters(),lr=.0006,weight_decay=.02,fused=True)
    bs=48
    sched=torch.optim.lr_scheduler.OneCycleLR(optim,.0006,epochs=epochs,steps_per_epoch=math.ceil(n/bs),pct_start=.1)
    start=time.time();hist=[]
    for epoch in range(1,epochs+1):
        net.train();losses=[]
        for ids in torch.randperm(n,device=dev).split(bs):
            optim.zero_grad(set_to_none=True)
            loss=net(*(x.index_select(0,ids) for x in inputs))
            loss.backward();nn.utils.clip_grad_norm_(net.parameters(),1)
            optim.step();sched.step();losses.append(loss.detach())
        if epoch==1 or epoch%5==0 or epoch==epochs:
            preds=predict(net,valid,ops,dev)
            h=dict(epoch=epoch,loss=torch.stack(losses).mean().item(),val=metrics(valid,preds))
            hist.append(h);print(h,flush=True)
    torch.save(dict(model=net.state_dict(),ops=ops,separate=not legacy),folder/f'model{n}.pt')
    (folder/f'results{n}.json').write_text(json.dumps(dict(n=n,params=count,seconds=time.time()-start,epochs=hist),indent=2))
    (folder/f'predictions{n}.jsonl' if not legacy else folder/f'val{n}.jsonl').write_text(''.join(json.dumps(dict(id=r['id'],**p),ensure_ascii=False)+'\n' for r,p in zip(valid,preds)))
if __name__=='__main__':
    for size in sys.argv[1:]:
        if size!='--legacy':train(int(size),legacy='--legacy' in sys.argv)
