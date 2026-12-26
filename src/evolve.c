#include "evolve.h"
/* Only compare complete, independently proven paths for the same signed goal. */
void evolve_keep(Path *best,Path candidate) {
    if(candidate.n && (!best->n || candidate.n<best->n)) *best=candidate;
}
static unsigned *weight(Profile *p,const Card *rule) {
    if(rule->source==CONDITION) return &p->condition;
    return rule->claim.kind==SUBSET ? &p->subset : &p->exclusion;
}
unsigned evolve_priority(Profile p,const Card *rule) {
    return *weight(&p,rule);
}
void evolve_learn(Profile *p,const Memory *m,Path proof) {
    for(unsigned i=1;i<proof.n;i++) {
        const Card *step=memory_get(m,proof.ids[i]);
        if(step->source!=CONDITION && step->claim.kind!=SUBSET && step->claim.kind!=EXCLUDES)
            continue;
        unsigned *w=weight(p,step);
        if(*w<999999999u) ++*w;
    }
}
