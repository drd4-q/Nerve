"""Seven-way classifier. Only the two linear layers are trainable."""
from pathlib import Path
import re

LABELS=("other","greeting","wellbeing","identity","skills","thanks","farewell")
MAX_WORDS=12
MAX_PIECES=40


def normalize(text):
    # Keep all words, including a trailing clause, or decline the entire input.
    return " ".join(re.findall("[а-яёa-z]+|[0-9]+",text.casefold().replace("ё","е")))


def eligible(text):
    return (0<len(text)<=240 and text[0] not in "/+?!=" and
            not re.search(r'[\d«»"<>:=/\n\t]',text) and
            0<len(normalize(text).split())<=MAX_WORDS)


def make_head(width):
    from torch import nn
    return nn.Sequential(nn.Dropout(.2),nn.Linear(width,80),nn.GELU(),
                         nn.Dropout(.25),nn.Linear(80,len(LABELS)))


class Features:
    def __init__(self,encoder):
        from tiny import tokenizer
        self.net=encoder.pair[0].eval().requires_grad_(False)
        self.tok=tokenizer()

    def __call__(self,texts):
        import torch
        # The Card encoder prepends three slots and a turn separator.
        # Keep its attention mask, discard special tokens before pooling.
        with torch.no_grad():
            net=self.net
            words=[[self.tok.sep_token,*normalize(t).split()] for t in texts]
            x=self.tok(words,is_split_into_words=True,padding=True,return_tensors="pt")
            ids=x.input_ids
            ok=x.attention_mask.sum(1)<=MAX_PIECES
            emb=net.bert.get_input_embeddings()(ids)
            z=torch.cat([net.slots.expand(len(texts),-1,-1),emb],dim=1)
            mask=torch.nn.functional.pad(x.attention_mask,(3,0),value=1)
            states=net.bert(inputs_embeds=z,attention_mask=mask,output_hidden_states=True).hidden_states
            last=states[-1][:,5:-1]
            keep=(mask[:,6:]>0).unsqueeze(-1)
            def mean(v):
                return (v*keep).sum(1)/keep.sum(1).clamp_min(1)
            features=torch.cat([mean(last),last.masked_fill(~keep,-100).amax(1),
                                mean(states[1][:,5:-1]),states[-1][:,3]],dim=1)
            return features,ok


def vocabulary(tok,rows):
    # No sentences or response templates are stored. Learn the support of
    # individual subword IDs for each class from the training split only.
    known=[set() for _ in LABELS]
    for text,y,_ in rows:
        if y:
            known[y].update(tok.encode(normalize(text),add_special_tokens=False))
    return [sorted(ids) for ids in known]


def supported(tok,texts,ids,known):
    import torch
    pieces=tok([normalize(t) for t in texts],add_special_tokens=False).input_ids
    return torch.tensor([all(p in known[k] for p in row)
                         for row,k in zip(pieces,ids.tolist())])


def decide(logits,valid,threshold):
    import torch
    prob=(logits.double()/2).softmax(-1)
    score,index=prob.max(1)
    return torch.where(valid & (score>=threshold),index,0),score


class Intent:
    def __init__(self,encoder,path):
        import torch
        ck=torch.load(Path(path),map_location="cpu",weights_only=True)
        if tuple(ck["labels"])!=LABELS or ck["version"]!=1:
            raise ValueError("Неподдерживаемая версия намерений")
        import hashlib
        if not hasattr(encoder,"intent_digest"):
            with encoder.checkpoint.open("rb") as stream:
                encoder.intent_digest=hashlib.file_digest(stream,"sha256").hexdigest()
        if encoder.intent_digest!=ck["encoder"]:
            raise ValueError("Голова рассчитана на другие веса энкодера")
        self.features=Features(encoder)
        self.known=list(map(set,ck["known"]))
        self.mu,self.scale,self.threshold=ck["mu"],ck["scale"],ck["threshold"]
        self.head=make_head(len(self.mu)).eval()
        self.head.load_state_dict(ck["head"])

    def predict(self,texts):
        import torch
        output=["other"]*len(texts)
        turns=[i for i,t in enumerate(texts) if eligible(t)]
        if not turns:
            return output
        with torch.no_grad():
            x,valid=self.features([texts[i] for i in turns])
            logits=self.head((x-self.mu)/self.scale)
            valid &= supported(self.features.tok,[texts[i] for i in turns],logits.argmax(1),self.known)
            ids,_=decide(logits,valid,self.threshold)
        for pos,j in zip(turns,ids.tolist()):
            output[pos]=LABELS[j]
        return output
