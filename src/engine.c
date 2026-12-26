#include "engine.h"
Result engine_ask(Engine *e,const char *question) {
    Card q;
    Result r={0};
    if(!encode_question_with_properties(question,&q,&e->properties)) return (Result){.limited=true};
    if(cache_get(&e->cache,e->mem.revision,q,&r)) return r;
    if(e->index.revision!=e->mem.revision)
        facts_build_with_properties(&e->index,&e->mem,&e->properties);
    bool limited=false;
    Path yes=reason(&e->mem,&e->index,q,e->profile,&limited);
    r=critic_check(&e->mem,&e->index,q,e->profile,yes);
    r.limited|=limited || e->index.incomplete;
    if(!r.proof.n) r.ignored=facts_ignored(&e->index,&e->mem,&q.claim);
    cache_put(&e->cache,e->mem.revision,q,r);
    return r;
}
const char *label(int a) { return a>0?"да":a<0?"нет":"неизвестно"; }
static void show(FILE *out,Atom a) {
    const char *verbs[]={"","это","имеет","","","⊆","несовместим с",""};
    const char *verb=*a.action?a.action:verbs[a.kind];
    fprintf(out,"%s %s%s%s%s",a.subject,a.neg?"не ":"",verb,*verb?" ":"",a.value);
}
static void trace(FILE *out,const Memory *m,Path p) {
    for(unsigned i=0;i<p.n;i++) {
        const Card *c=memory_get(m,p.ids[i]);
        fprintf(out,"%s#%u ",i?" → ":"",p.ids[i]);
        if(c->time>=0) fprintf(out,"%02d:%02d ",c->time/60,c->time%60);
        if(c->source==CONDITION) { show(out,c->premise); fputs(" ⇒ ",out); }
        show(out,c->claim);
        if(c->claim.kind==SAID) { fprintf(out,"[#%u ",c->ref); show(out,c->premise); fputs("]",out); }
    }
    fputc('\n',out);
}
void explain(FILE *out,const Memory *m,Result r) {
    fprintf(out,"%s\n",label(r.answer));
    if(r.proof.n) trace(out,m,r.proof);
    else if(!r.proof.too_long) fputs("Нет доказательства ни одной стороны.\n",out);
    if(r.proof.too_long) fputs("Цепочка отношения превышает предел доказательства.\n",out);
    if(r.counter.n) { fputs("Противоречие: ",out); trace(out,m,r.counter); }
    if(r.ignored && !r.proof.n) {
        const Card *c=memory_get(m,r.ignored);
        fprintf(out,"#%u (%s) исключён из доказательства.\n",r.ignored,
                c->source==RUMOR?"слух":"отчёт");
    }
    if(r.limited) fputs("Разбор неполон или достигнут предел поиска.\n",out);
}
