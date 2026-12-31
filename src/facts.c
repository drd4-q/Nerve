#include "facts.h"
/* A past "not yet" denies the event up to the reference point.
   All other qualified denials stay out of the unrestricted index. */
static bool restricted_denial(const Card *c) {
    return c->claim.neg && *c->residual && !same_description(c->residual,"ещё")
           && !same_description(c->residual,"еще");
}
static unsigned bucket(const Atom *a) {
    unsigned h=a->kind;
    const char *parts[]={a->subject,a->action,a->value};
    for(int i=0;i<3;i++)
        for(const unsigned char *p=(const unsigned char *)parts[i];*p;p++)
            h=h*16777619u ^ *p;
    return h%BUCKETS;
}
Id facts_first(const Facts *f,const Atom *a) { return f->head[bucket(a)]; }
void facts_build(Facts *f,const Memory *m) {
    facts_build_with_properties(f,m,NULL);
}
void facts_build_with_properties(Facts *f,const Memory *m,const Properties *properties) {
    *f=(Facts){.revision=m->revision,.latest=-1};
    if(properties) {
        f->clock=properties->clock;
        f->numbers=properties->numbers;
        f->compositions=properties->compositions;
    }
    for(Id i=1;i<=m->count;i++) {
        const Card *c=memory_get(m,i);
        if(c->missing) { f->incomplete=true; continue; }
        /* A qualified denial cannot disprove the unqualified predicate. */
        if(c->source==AND_PART || restricted_denial(c)) continue;
        if(c->source==RUMOR || c->source==REPORT) {
            unsigned b=bucket(&c->claim);
            f->next[i]=f->ignored[b];
            f->ignored[b]=i;
            continue;
        }
        if(c->claim.kind==SUBSET || c->claim.kind==EXCLUDES || c->source==CONDITION) {
            f->rules[f->nrules++]=i;
            continue;
        }
        unsigned b=bucket(&c->claim);
        if(c->claim.kind==RELATION)
            f->relation[i]=relation_flags(properties,c->claim.action);
        if(c->claim.kind==PROPERTY && *c->place.relation) {
            char key[2*WORD];
            snprintf(key,sizeof key,"%s:%s",c->claim.value,c->place.relation);
            f->relation[i]=relation_flags(properties,key)&(TRANSITIVE|ASYMMETRIC);
        }
        if(c->time>f->latest) f->latest=c->time;
        if(c->time>=0) f->stable[i]=state_stable(properties,&c->claim);
        f->next[i]=f->head[b];
        f->head[b]=i;
    }
}
Id facts_ignored(const Facts *f,const Memory *m,const Card *q) {
    const Atom *a=&q->claim;
    for(Id i=f->ignored[bucket(a)];i;i=f->next[i])
        if(same_context(q,memory_get(m,i)) && same_key(*a,memory_get(m,i)->claim)) return i;
    return 0;
}
bool facts_in_scope(const Facts *f,const Memory *m,Id id,FactScope scope) {
    const Card *c=memory_get(m,id);
    return c && same_place(&c->place,scope.place) &&
           same_participant(&c->participant,scope.participant) &&
           same_moment(c->claim.when,scope.when) && (!scope.explicit_time || c->time>=0) &&
           facts_active(f,m,id,scope.time);
}
bool facts_active(const Facts *f,const Memory *m,Id id,int time) {
    const Card *c=memory_get(m,id);
    if(!c || c->missing || restricted_denial(c) || c->source!=FACT || c->time>time) return false;
    if(c->time<0 || c->time==time) return true;
    if(!f->stable[id]) return false;
    /* A later assignment replaces the old value even when its hash differs.
       Numeric assignments share a slot only within one quantity and unit. */
    if(c->claim.kind==RELATION) {
        const NumberProperty *number=number_find(&f->numbers,c->claim.action);
        if((f->relation[id]&FUNCTIONAL) || number) {
            for(Id j=1;j<=m->count;j++) {
                const Card *d=memory_get(m,j);
                if(!same_moment(c->claim.when,d->claim.when) || !same_context(c,d) || d->time<=c->time || d->time>time || d->missing || d->source!=FACT ||
                   d->claim.kind!=RELATION || d->claim.neg ||
                   strcmp(c->claim.subject,d->claim.subject)) continue;
                if(!number) {
                    if(!strcmp(c->claim.action,d->claim.action)) return false;
                } else {
                    const NumberProperty *next=number_find(&f->numbers,d->claim.action);
                    if(next && next->op==NUM_EQ && !strcmp(number->quantity,next->quantity)
                       && number_valid(d->claim.value)) return false;
                }
            }
        }
    }
    for(Id j=facts_first(f,&c->claim);j;j=f->next[j]) {
        const Card *d=memory_get(m,j);
        if(!same_context(c,d)) continue;
        if(c->claim.kind==SAID && !same_atom(c->premise,d->premise)) continue;
        if(same_key(c->claim,d->claim) && d->time<=time && d->time>c->time) return false;
    }
    return true;
}
