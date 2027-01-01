#include "engine.h"

/* Fold ASCII and Russian letters without locale-dependent libc settings.
   Other UTF-8 bytes are compared verbatim. Preserve original evidence. */
static unsigned description_letter(const unsigned char **p) {
    unsigned c=*(*p)++;
    if(c>='A' && c<='Z')return c+'a'-'A';
    if((c==0xd0 || c==0xd1) && (**p & 0xc0)==0x80) {
        c=((c&31)<<6) | (*(*p)++ & 63);
        if(c==0x401)return 0x451; /* Ё */
        if(c>=0x410 && c<=0x42f)return c+32;
    }
    return c;
}

bool same_description(const char *a,const char *b) {
    const unsigned char *x=(const unsigned char *)a,*y=(const unsigned char *)b;
    while(*x && *y)
        if(description_letter(&x)!=description_letter(&y))return false;
    return *x==*y;
}

/* A more detailed positive answer can contain other qualifiers. Match
   whole, role-labelled tokens only, never substrings of a noun phrase. */
bool covers_description(const char *fact,const char *query) {
    if(!*query || same_description(fact,query))return true;
    /* Legacy clients supplied a single adjective with no slot.
       Only match a lone qualifier, never guess between multiple roles. */
    const char *eq=strchr(fact,'=');
    if(eq && !strchr(fact,',') && !strchr(query,'='))
        return same_description(eq+1,query);
    char want[3*WORD],have[3*WORD];
    strcpy(want,query);
    strcpy(have,fact);
    for(char *s=have;*s;s++)if(*s==',')*s=0;
    const char *end=have+strlen(fact);
    for(char *w=want;w;) {
        char *next=strchr(w,',');
        if(next)*next++=0;
        const char *h=have;
        while(h<end && !same_description(w,h))h+=strlen(h)+1;
        if(h>=end)return false;
        w=next;
    }
    return true;
}

Result engine_ask(Engine *e,const char *question) {
    Card q;
    if(!encode_question_with_properties(question,&q,&e->properties)) return (Result){.limited=true};
    return engine_ask_card(e,q);
}
Result engine_ask_card(Engine *e,Card q) {
    /* An unqualified positive observation can follow from a more specific
       one. The converse needs an exact witness for the description. */
    if(*q.residual) {
        /* Exact descriptions may prove either sign. A denial with a
           modifier is never in the index of unrestricted facts. */
        if(q.source!=FACT || q.missing)return (Result){0};
        Id yes=0,no=0;
        for(Id i=1;i<=e->mem.count;i++) {
            const Card *c=memory_get(&e->mem,i);
            if(c->source!=FACT || c->missing || c->time!=q.time ||
               !same_key(c->claim,q.claim) || !same_context(c,&q) ||
               !(c->claim.neg ? same_description(q.residual,c->residual)
                              : covers_description(c->residual,q.residual)))continue;
            if(c->claim.neg)no=i;
            else yes=i;
        }
        if((!yes && !no) || (yes && no))return (Result){0};
        if(yes) {
            Card base=q;
            *base.residual=0;
            base.claim.neg=false;
            Result check=engine_ask_card(e,base);
            if(check.answer!=1 || check.limited)return (Result){.limited=check.limited};
        }
        return (Result){.answer=(q.claim.neg ? no : yes)?1:-1,
                        .proof={.n=1,.ids={yes?yes:no},.span={1}}};
    }
    Result r={0};
    if(cache_get(&e->cache,e->mem.revision,q,&r)) return r;
    if(e->index.revision!=e->mem.revision)
        facts_build_with_properties(&e->index,&e->mem,&e->properties);
    bool limited=false;
    Path yes=reason(&e->mem,&e->index,q,e->profile,&limited);
    r=critic_check(&e->mem,&e->index,q,e->profile,yes);
    r.limited|=limited || e->index.incomplete;
    if(!r.proof.n) r.ignored=facts_ignored(&e->index,&e->mem,&q);
    cache_put(&e->cache,e->mem.revision,q,r);
    return r;
}
const char *label(int a) { return a>0?"да":a<0?"нет":"неизвестно"; }
static void show_time(FILE *out,Moment t) {
    if(!dated(t))return;
    char key[64];
    moment_write(key,t);
    fprintf(out,"@%s ",key);
}
static void show(FILE *out,Atom a) {
    show_time(out,a.when);
    const char *verbs[]={"","это","имеет","","","⊆","несовместим с",""};
    const char *verb=*a.action?a.action:verbs[a.kind];
    fprintf(out,"%s %s%s%s%s",a.subject,a.neg?"не ":"",verb,*verb?" ":"",a.value);
}
static void show_card(FILE *out,const Memory *m,Id id) {
    const Card *c=memory_get(m,id);
    fprintf(out,"#%u ",id);
    if(c->time>=0)fprintf(out,"%02d:%02d ",c->time/60,c->time%60);
    if(c->source==CONDITION) {
        show(out,c->premise);
        for(const Card *x=memory_get(m,c->ref);x && x->source==AND_PART;x=memory_get(m,x->ref)) {
            fputs(" и ",out);
            show(out,x->claim);
        }
        fputs(" ⇒ ",out);
    }
    show(out,c->claim);
    if(*c->place.relation)fprintf(out," %s %s",c->place.relation,c->place.object);
    if(*c->participant.role)fprintf(out," ^%s:%s",c->participant.role,c->participant.object);
    if(c->claim.kind==SAID) {
        fprintf(out,"[#%u ",c->ref);
        show(out,c->premise);
        fputs("]",out);
    }
}
static bool uses_rule(const Memory *m,Path p,bool joint_only) {
    for(unsigned i=0;i<p.n;i++) {
        const Card *c=memory_get(m,p.ids[i]);
        if(c->source==CONDITION && (!joint_only || c->ref))return true;
    }
    return false;
}
/* Recover child ranges from the stored proof, without repeating the search.
   Several facts may form one leaf (a numeric interval or relation path). */
static void tree(FILE *out,const Memory *m,const Path *p,unsigned end,int indent) {
    unsigned root=end-1;
    unsigned start=end-p->span[root];
    const Card *c=memory_get(m,p->ids[root]);
    fprintf(out,"%*s",indent,"");
    if(c->source==FACT && c->claim.kind!=SUBSET && c->claim.kind!=EXCLUDES) {
        for(unsigned i=start;i<end;i++) {
            if(i!=start)fputs(" → ",out);
            show_card(out,m,p->ids[i]);
        }
        fputc('\n',out);
        return;
    }
    show_card(out,m,p->ids[root]);
    fputc('\n',out);
    unsigned ends[DEPTH],n=0;
    for(unsigned i=root;i>start && p->span[i-1];i-=p->span[i-1])ends[n++]=i;
    while(n)tree(out,m,p,ends[--n],indent+2);
}
static void trace(FILE *out,const Memory *m,Path p) {
    if(uses_rule(m,p,true)) {
        tree(out,m,&p,p.n,0);
        return;
    }
    for(unsigned i=0;i<p.n;i++) {
        if(i)fputs(" → ",out);
        show_card(out,m,p.ids[i]);
    }
    fputc('\n',out);
}
void explain(FILE *out,const Memory *m,Result r) {
    fprintf(out,"%s\n",label(r.answer));
    if(r.proof.n) trace(out,m,r.proof);
    else if(!r.proof.too_long) fputs("Нет доказательства ни одной стороны.\n",out);
    if(r.proof.too_long) fputs("Достигнут предел поиска доказательства.\n",out);
    if(r.counter.n) { fputs("Противоречие: ",out); trace(out,m,r.counter); }
    if(r.ignored && !r.proof.n) {
        const Card *c=memory_get(m,r.ignored);
        fprintf(out,"#%u (%s) исключён из доказательства.\n",r.ignored,
                c->source==RUMOR?"слух":"отчёт");
    }
    if(r.limited) fputs("Разбор неполон или достигнут предел поиска.\n",out);
}

static void condition(FILE *out,Atom a) {
    show_time(out,a.when);
    const char *kind=a.kind==PROPERTY?"p":a.kind==MEMBER?"m":a.kind==HAS?"h":"r";
    fprintf(out,"%s%s %s%s%s %s\n",a.neg?"!":"",kind,a.subject,
            *a.action?" ":"",a.action,a.value);
}
typedef struct {
    FILE *out;
    Engine *e;
    bool verbose,active[CARD_CAPACITY+1],seen[CARD_CAPACITY+1];
} Diagnosis;

/* Trace unproven rules separately. Never add diagnostic goals to memory. */
static void gaps(Diagnosis *d,Card q,unsigned level) {
    const Memory *m=&d->e->mem;
    int indent=4*level;
    FILE *out=d->out;
    if(level>=DEPTH) { fprintf(out,"%*sПредел дерева\n",indent,""); return; }
    for(Id i=1;i<=m->count;i++) {
        const Card *rule=memory_get(m,i);
        if(rule->source!=CONDITION || rule->missing ||
           !same_participant(&q.participant,&rule->participant) ||
           (*rule->place.relation && !same_place(&q.place,&rule->place)))continue;
        bool scoped=!timed_rule(m,rule);
        Atom goal_atom=q.claim;
        if(scoped)goal_atom.when=(Moment){0};
        if(!same_atom(rule->claim,goal_atom))continue;
        if(d->seen[i]) {
            fprintf(out,"%*s%s #%u\n",indent,"",d->active[i]?"Цикл через":"См.",i);
            continue;
        }
        d->active[i]=d->seen[i]=true;
        if(d->verbose) {
            fprintf(out,"%*s",indent,"");
            show_card(out,m,i);
            fputc('\n',out);
        }
        Card sub={.place=q.place,.participant=q.participant,.time=q.time,.claim=rule->premise};
        Id ref=rule->ref;
        for(;;) {
            if(scoped)sub.claim.when=q.claim.when;
            Card goal=sub;
            goal.claim=premise_goal(sub.claim);
            Result r=engine_ask_card(d->e,goal);
            if(d->verbose || r.answer!=1) {
                if(d->verbose)fprintf(out,"%*s",indent+2,"");
                if(r.answer==1)fputs("Доказано: ",out);
                else if(r.answer==-1)fputs("Опровергнуто: ",out);
                else if(d->verbose && r.counter.n)fputs("Противоречие: ",out);
                else fputs("Не доказано: ",out);
                condition(out,sub.claim);
            }
            if(d->verbose) {
                if(r.proof.n)tree(out,m,&r.proof,r.proof.n,indent+4);
                if(r.counter.n)tree(out,m,&r.counter,r.counter.n,indent+4);
                if(!r.proof.n)gaps(d,goal,level+1);
            }
            if(!ref)break;
            const Card *part=memory_get(m,ref);
            if(!part || part->source!=AND_PART || part->missing) {
                fprintf(out,"%*sНеполная посылка #%u\n",indent+2,"",ref);
                break;
            }
            ref=part->ref;
            sub.claim=part->claim;
        }
        d->active[i]=false;
    }
}
void explain_rules(FILE *out,Engine *e,Card q,Result r,bool verbose) {
    const Memory *m=&e->mem;
    if(r.proof.n) {
        if(verbose && (uses_rule(m,r.proof,false) || uses_rule(m,r.counter,false))) {
            tree(out,m,&r.proof,r.proof.n,0);
            if(r.counter.n)tree(out,m,&r.counter,r.counter.n,0);
        }
        return;
    }
    Diagnosis d={.out=out,.e=e,.verbose=verbose};
    gaps(&d,q,0);
    q.claim.neg=!q.claim.neg;
    gaps(&d,q,0);
}
