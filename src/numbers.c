#include "numbers.h"

/* Compare decimal strings exactly, including beyond the precision of double. */
typedef struct {
    const char *whole,*fraction;
    size_t nwhole,nfraction;
    int sign;
} Decimal;

static bool decimal(const char *text,Decimal *d) {
    const char *s=text;
    int sign=*s=='-' ? -1 : 1;
    if(*s=='-' || *s=='+') s++;
    const char *digits="0123456789";
    size_t n=strspn(s,digits);
    if(!n) return false;
    const char *end=s+n;
    while(s<end && *s=='0') s++;
    *d=(Decimal){.whole=s,.nwhole=(size_t)(end-s),.fraction=end};
    if(*end=='.' || *end==',') {
        d->fraction=++end;
        n=strspn(end,digits);
        if(!n) return false;
        end+=n;
        while(n && d->fraction[n-1]=='0') n--;
        d->nfraction=n;
    }
    if(*end) return false;
    if(d->nwhole || d->nfraction) d->sign=sign;
    return true;
}

bool number_valid(const char *value) {
    Decimal d;
    return decimal(value,&d);
}

static int compare(Decimal a,Decimal b) {
    if(a.sign!=b.sign) return a.sign-b.sign;
    if(a.nwhole!=b.nwhole) return (a.nwhole>b.nwhole ? 1 : -1)*a.sign;
    int cmp=memcmp(a.whole,b.whole,a.nwhole);
    if(!cmp) {
        size_t n=a.nfraction<b.nfraction ? a.nfraction : b.nfraction;
        cmp=memcmp(a.fraction,b.fraction,n);
        if(!cmp) cmp=(a.nfraction>b.nfraction)-(a.nfraction<b.nfraction);
    }
    return cmp*a.sign;
}

typedef struct { Decimal value; Id id; bool strict; } Bound;
typedef struct {
    Bound lower,upper,excluded[CARD_CAPACITY+1];
    unsigned count;
} Interval;

static Comparison complement(Comparison op) {
    static const Comparison neg[]={NUM_NE,NUM_GE,NUM_GT,NUM_LE,NUM_LT,NUM_EQ};
    return neg[op];
}

static void tighten(Bound *current,Bound next,int direction) {
    if(!current->value.whole) { *current=next; return; }
    int cmp=compare(next.value,current->value)*direction;
    if(cmp>0 || (!cmp && next.strict && !current->strict)) *current=next;
}

static void restrict_to(Interval *range,Decimal value,Comparison op,Id id) {
    Bound b={value,id,op==NUM_LT || op==NUM_GT};
    if(op==NUM_NE) range->excluded[range->count++]=b;
    if(op==NUM_EQ || op==NUM_GE || op==NUM_GT) tighten(&range->lower,b,1);
    if(op==NUM_EQ || op==NUM_LE || op==NUM_LT) tighten(&range->upper,b,-1);
}

static void evidence(Path *p,Id id) {
    if(!id) return;
    for(unsigned i=0;i<p->n;i++) if(p->ids[i]==id) return;
    p->ids[p->n++]=id;
}

/* Over a dense domain finitely many exclusions can only empty a singleton. */
static bool empty(const Interval *range,Path *proof) {
    Bound a=range->lower,b=range->upper;
    if(!a.value.whole || !b.value.whole) return false;
    int cmp=compare(a.value,b.value);
    if(cmp<0) return false;
    if(!cmp && !a.strict && !b.strict) {
        unsigned i=0;
        while(i<range->count && compare(a.value,range->excluded[i].value)) i++;
        if(i==range->count) return false;
        evidence(proof,range->excluded[i].id);
    }
    evidence(proof,a.id);
    evidence(proof,b.id);
    return true;
}

bool number_proof(const Memory *m,const Facts *f,const Atom *goal,FactScope scope,Path *out) {
    if(goal->kind!=RELATION) return false;
    const NumberProperty *q=number_find(&f->numbers,goal->action);
    if(!q) return false;
    Decimal target;
    if(!decimal(goal->value,&target)) return true;
    Interval range={0};
    for(Id i=1;i<=m->count;i++) {
        const Atom *a=&memory_get(m,i)->claim;
        if(a->kind!=RELATION || strcmp(goal->subject,a->subject) ||
           !facts_in_scope(f,m,i,scope)) continue;
        const NumberProperty *p=number_find(&f->numbers,a->action);
        Decimal v;
        if(!p || strcmp(p->quantity,q->quantity) || !decimal(a->value,&v)) continue;
        restrict_to(&range,v,a->neg ? complement(p->op) : p->op,i);
    }
    /* Reject contradictory input before trying to refute the opposite goal.
       ID zero denotes the hypothetical constraint and never enters a proof. */
    Path conflict={0};
    if(empty(&range,&conflict)) return true;
    restrict_to(&range,target,goal->neg ? q->op : complement(q->op),0);
    empty(&range,out);
    return true;
}
