"""RuBERT with the same Card heads, lexical pointers and ContextForm as model.Net."""
import os
os.environ['TOKENIZERS_PARALLELISM']='false'
os.environ['HF_HUB_OFFLINE']='1'
import model as M
from model import torch,nn,Path,json,random,math
from corpus import load
from markers import annotate
from transformers import BertModel,BertConfig,BertTokenizerFast
from functools import lru_cache
import time,hashlib
OUT=Path('tiny')
OUT.mkdir(exist_ok=True)
OLD='diagnostics/context2000.pt'
@lru_cache(None)
def tokenizer():
    return BertTokenizerFast.from_pretrained('rubert',local_files_only=True)

def encode(rows,ops,dev,training=False):
    tok=tokenizer()
    cleaned=rows if training else [dict(text=r['text'],previous=r.get('previous',''),cards=[],mode='statement') for r in rows]
    ch,_,lens,*labels=M.tensors(cleaned,ops,dev)
    # The original null token maps to CLS. The turn boundary maps to SEP.
    texts=[[(tok.sep_token if t=='<turn>' else t) for t in M.toks(r)[1:]] for r in cleaned]
    enc=tok(texts,is_split_into_words=True,padding=True,return_tensors='pt')
    ids=enc.input_ids
    pool=torch.zeros(len(rows),M.L,ids.shape[1])
    for i,words in enumerate(texts):
        pool[i,0,0]=1
        for j,k in enumerate(enc.word_ids(i)):
            if k is not None:pool[i,k+1,j]=1
        assert pool[i,:len(words)+1].sum(-1).min()>0
    pool/=pool.sum(-1,keepdim=True).clamp_min(1)
    return (ch,ids.to(dev),pool.to(dev),lens,*labels) if training else (ch,ids.to(dev),pool.to(dev),lens)

class Tiny(M.Net):
    def __init__(self,nops,init=True):
        super().__init__(nops,'context')
        del self.char,self.conv,self.token,self.pos,self.enc,self.slot
        self.bert=(BertModel.from_pretrained('rubert',local_files_only=True,add_pooling_layer=False)
                   if init else BertModel(BertConfig.from_pretrained('rubert'),add_pooling_layer=False))
        h=self.bert.config.hidden_size
        self.slots=nn.Parameter(torch.randn(1,3,h)*.04)
        self.project=nn.Sequential(nn.Linear(h,M.D),nn.LayerNorm(M.D))
    def forward(self,ch,ids,pool,lens,y=None,p=None,e=None,m=None,return_words=False,confidence=False):
        B=ch.size(0)
        emb=self.bert.get_input_embeddings()(ids)
        emb=torch.cat([self.slots.expand(B,-1,-1),emb],dim=1)
        valid=nn.functional.pad(ids.ne(0),(3,0),value=True)
        z=self.bert(inputs_embeds=emb,attention_mask=valid).last_hidden_state
        words=pool.bmm(z[:,3:])
        features=self.project(torch.cat([z[:,:3],words],dim=1))
        mask=torch.arange(M.L+3,device=ch.device)[None]>=lens[:,None]+3
        return self.heads(features,mask,ch,y,p,e,m,None,return_words,confidence)

def restore(new):
    ck=torch.load(OUT/'model.pt' if new else OLD,map_location='cpu',weights_only=True)
    ops=ck['ops']
    net=Tiny(len(ops),False) if new else M.Net(len(ops),'context')
    net.load_state_dict(ck['model'])
    return net.eval(),ops

def calibrate(net,x):
    net.eval().requires_grad_(False)
    layer=net.change.context.requires_grad_(True)
    features=[];base=[]
    with torch.no_grad():
        for a,b,c,d,_,idx,_,_ in zip(*(v.split(48) for v in x)):
            words=net(a,b,c,d,return_words=True)
            idx=idx.clamp_min(0)
            base.append(M.Form.forward(net.change,a,idx))
            features.append(words[torch.arange(len(a),device='cuda')[:,None,None],idx[:,:,:7]])
    e=x[-2]
    valid=e>=0
    h=torch.cat(features)[valid]
    init=torch.cat(base)[valid]
    y=e[valid]
    optim=torch.optim.AdamW(layer.parameters(),lr=.002)
    for epoch in range(50):
        for ix in torch.randperm(len(y),device='cuda').split(128):
            loss=nn.functional.cross_entropy(layer(h[ix])+init[ix],y[ix])
            optim.zero_grad()
            loss.backward()
            optim.step()

def train():
    assert hashlib.sha256(Path('train.jsonl').read_bytes()).hexdigest()=='eeb33e942accb1699a5cb35ab613c23948c13b1af30b37c68908d650d5d3ca5b'
    torch.manual_seed(103)
    torch.set_float32_matmul_precision('high')
    rows=load('train.jsonl')
    annotate(rows)
    random.Random(103).shuffle(rows)
    ck=torch.load(OLD,map_location='cpu',weights_only=True)
    ops=ck['ops']
    assert M.rules(rows)==ops
    net=Tiny(len(ops))
    # Transfer all learned heads. Refit the contextual correction after encoder training.
    for attr in ('meta','mode','query','key','change'):
        getattr(net,attr).load_state_dict({k.split('.',1)[1]:v for k,v in ck['model'].items() if k.startswith(attr+'.')})
    net.cuda()
    print(torch.cuda.get_device_name(),sum(p.numel() for p in net.parameters()),flush=True)
    x=encode(rows,ops,'cuda',True)
    net.change.requires_grad_(False)
    net.change.context[-1].weight.data.zero_()
    net.change.context[-1].bias.data.zero_()
    rates=[3e-5,6e-4]
    params=[{'params':net.bert.parameters()},{'params':[p for k,p in net.named_parameters() if not k.startswith('bert.') and p.requires_grad]}]
    opt=torch.optim.AdamW(params,weight_decay=.02,fused=True)
    sched=torch.optim.lr_scheduler.OneCycleLR(opt,rates,epochs=35,steps_per_epoch=math.ceil(len(rows)/48),pct_start=.1)
    start=time.time()
    for epoch in range(35):
        net.train()
        losses=[]
        for ix in torch.randperm(len(rows),device='cuda').split(48):
            opt.zero_grad(set_to_none=True)
            loss=net(*(v.index_select(0,ix) for v in x))
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(),1)
            opt.step()
            sched.step()
            losses.append(loss.detach())
        print(epoch+1,torch.stack(losses).mean().item(),time.time()-start,flush=True)
    del opt,sched
    calibrate(net,x)
    torch.save(dict(model=net.state_dict(),ops=ops),OUT/'model.pt')
    print('done',time.time()-start,flush=True)

if __name__=='__main__':train()
