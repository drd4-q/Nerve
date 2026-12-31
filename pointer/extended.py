"""Opt-in additional word pointers for Tiny. Legacy checkpoints keep their own API."""
from tiny import M, Tiny, torch, nn, encode as base_encode
from torch.nn import functional as F

VERSION = "dialog-fields-1"
POINTERS = ("arg", "arg_prep", "site", "site_prep", "governed", "relative", "query", "adv", "adj")
CASES = ("", "datv", "ablt", "acc", "gent", "prep_datv", "with")


def fields(row):
    """One supervised extension per card. Unannotated legacy slots are ignored."""
    labels = [[-100]*(len(POINTERS)+1) for _ in range(3)]
    if "annotations" not in row:
        return labels
    ann, pos = row["annotations"], row["positions"]
    if isinstance(ann,dict):
        ann, pos = [ann], [pos]
    if len(ann)!=len(row["cards"]) or len(ann)>3:
        raise ValueError("each card needs its own annotations")
    words = M.toks(row)
    for i,(ext,loc) in enumerate(zip(ann,pos,strict=True)):
        if set(ext)-{"participant","place","governed","relative","query","clock","residual"}:
            raise ValueError("unknown annotation")
        role = ext.get("participant",{}).get("role","")
        case = role
        if "/" in role:
            case = role.split("/")[1]
            if case=="datv": case="prep_datv"
        if case=="с": case="with"
        slot = dict(loc)
        for key,group in (("arg_prep","participant"),("site_prep","place"),("governed","governed")):
            if group in ext and (key!="arg_prep" or "/" in role or role=="с"):
                if key not in slot: slot[key]=loc["prep"]
        if "relative" in ext: slot["relative"]=loc["time"]
        ptr = [slot.get(k,0) for k in POINTERS]
        if any(j and not words.index("<turn>")<j<len(words) for j in ptr):
            raise ValueError("pointer outside current phrase")
        labels[i] = ptr+[CASES.index(case)]
    return labels


def encode(rows,ops,dev,training=False):
    tensors = base_encode(rows,ops,dev,training)
    if not training:return tensors
    return (*tensors,torch.tensor([fields(r) for r in rows],device=dev))


class DialogTiny(Tiny):
    def __init__(self,nops,init=True):
        super().__init__(nops,init)
        self.field_query = nn.Linear(M.D,len(POINTERS)*64)
        self.field_key = nn.Linear(M.D,64)
        self.field_case = nn.Linear(M.D,len(CASES))

    def forward(self,ch,ids,pool,lens,y=None,p=None,e=None,m=None,extra=None,*,confidence=False):
        if (extra is None)!=(y is None):
            raise ValueError("incomplete target tensors")
        # Tiny.forward calls self.heads on the shared contextual representation.
        target = None if y is None else (y,extra)
        return super().forward(ch,ids,pool,lens,target,p,e,m,confidence=confidence)

    def heads(self,z,mask,ch,y,p,e,m,forced,return_words,confidence):
        base,extra = (None,None) if y is None else y
        output = super().heads(z,mask,ch,base,p,e,m,forced,return_words,confidence)
        slots = z[:,:3]
        queries = self.field_query(slots).reshape(len(z),3,len(POINTERS),64)
        logits = torch.einsum("bshd,btd->bsht",queries,self.field_key(z[:,3:]))/8
        logits = logits.masked_fill(mask[:,None,None,3:],-1e4)
        roles = self.field_case(slots)
        if extra is None:
            pointers = torch.cat([logits.argmax(-1),roles.argmax(-1,keepdim=True)],-1)
            # Keep both type rankings until the lexical pointers have been
            # decoded. Softmax is monotone, so the logit order is sufficient.
            kinds = self.meta(slots)[..., :2*len(M.K)].reshape(len(z),3,2,len(M.K))
            return (*output,pointers,kinds.argsort(dim=-1,descending=True,stable=True))
        def loss(pred,target):
            return F.cross_entropy(pred.flatten(0,-2),target.reshape(-1),reduction="sum") / target.ne(-100).sum().clamp_min(1)
        return output+loss(logits,extra[:,:,:-1])+loss(roles,extra[:,:,-1])


def extend_checkpoint(ck):
    """Import the shared weights only, for future training. Never used by dialog."""
    model = DialogTiny(len(ck["ops"]),False)
    missing,unexpected = model.load_state_dict(ck["model"],strict=False)
    if unexpected or not missing or any(not k.startswith("field_") for k in missing):
        raise ValueError("incompatible base weights")
    return model


def select_kind(atom, order, *, speech=False, governed=False, repeated=False):
    """Choose a legal class for the observed fields, without moving words."""
    u, a, v = (atom[k] for k in M.names)
    if a and (a==v or a==u):
        return False
    for index in order:
        kind=M.K[index]
        if kind=='PAD' or (kind=='SAID')!=speech:
            continue
        if governed and kind!='RELATION':
            continue
        if bool(a)!=(kind in ('RELATION','SAID')) or bool(v)==speech:
            continue
        if u and u==v and not (kind=='RELATION' and repeated):
            continue
        if kind in ('SUBSET','EXCLUDES') and atom['neg']:
            continue
        atom['kind']=kind
        return True
    return False


def constrain(pred, rankings, indices, meta):
    """Validate a whole turn. A bad premise must not leave a bare conclusion."""
    cards=pred['cards']
    if not cards:
        return False
    for i,c in enumerate(cards):
        extra = dict(zip((*POINTERS,"case"),pred["fields"][i],strict=True))
        # One mention cannot be both a direct object and e.g. an
        # instrument. Distinct mentions of the same word remain possible.
        selected = [extra[key] for key in POINTERS if extra[key]]
        if (len(selected)!=len(set(selected)) or
                set(selected).intersection(indices[i][:3])):
            return False
        case = CASES[extra["case"]]
        if (bool(extra["site"])!=bool(extra["site_prep"]) or
                bool(extra["arg"])!=bool(case) or
                bool(extra["arg_prep"])!=(case in ("acc","gent","prep_datv","with"))):
            return False
        a,p=c['claim'],c['premise']
        condition=c['source']=='CONDITION'
        speech=bool(c['speaker']) and c['source']=='FACT'
        if c['missing']!=int(not a['subject']) or (c['time']>=0)!=bool(meta[i][-1]):
            return False
        if (condition and (c['time']>=0 or c['speaker'])) or (
                c['speaker'] and not speech and c['source']!='REPORT'):
            return False
        if speech and c['speaker']!=a['subject']:
            return False
        if condition or speech:
            if not p['subject'] or not select_kind(p,rankings[i][1],
                    repeated=indices[i][3]!=indices[i][5]):
                return False
        elif p['neg'] or any(p[k] for k in M.names):
            return False
        else:
            # Inactive premise has the canonical empty representation.
            c['premise']=M.atom()
        if not select_kind(a,rankings[i][0],speech=speech,
                governed=bool(extra['governed']),
                repeated=indices[i][0]!=indices[i][2]):
            return False
        if c['ref']:
            if not speech or not 1<=c['ref']<=i:
                return False
            prior=cards[c['ref']-1]
            if (prior['source']!='REPORT' or prior['claim']!=p or
                    prior['speaker']!=c['speaker'] or prior['time']!=c['time']):
                return False
    return True


@torch.inference_mode()
def extract(pair,rows,decoder,*,confidence=False,base_only=False):
    """Select the output schema at the call site, never by inspecting labels.

    Legacy evaluations and the old bridge have no extra fields. Dialog always
    requests a full turn, including all role constraints, even on conflicts.
    """
    net,ops = pair
    outputs = net(*encode(rows,ops,"cpu"),confidence=confidence)
    results = []
    minima = [] if confidence else None
    for row,parts in zip(rows,zip(*(t.tolist() for t in outputs)),strict=True):
        meta,idx,edits,mode = parts[:4]
        fields,order = parts[-2:]
        # Resolve the type before type-dependent morphology. Check once more
        # after normalization (e.g. two different forms may become identical).
        raw = M.decode(row,ops,parts[:4])
        if base_only:
            fields = [[0]*(len(POINTERS)+1) for _ in raw["cards"]]
        raw["fields"] = fields[:len(raw["cards"])]
        valid = constrain(raw,order,idx,meta)
        if valid:
            for m,c in zip(meta,raw["cards"]):
                m[:2] = [M.K.index(c[k]["kind"]) for k in ("claim","premise")]
            pred = decoder(row,ops,(meta,idx,edits,mode))
            pred["fields"] = raw["fields"]
            valid = constrain(pred,order,idx,meta)
        if not valid:
            pred = dict(mode=raw["mode"],cards=[],fields=[],invalid=True)
        if base_only:
            del pred["fields"]
        if confidence:
            from safeguards import lexical
            minima.append([min((p for p,v in zip(ps,lexical(c))
                                if v not in (None,"")),default=0.)
                           for c,ps in zip(pred["cards"],parts[4])])
        results.append(pred)
    return results,minima
