#include "memory.h"
static Id capacity(const Memory *m) {
    return m->document ? CARD_CAPACITY : LIMIT;
}
void memory_clear(Memory *m) {
    m->count=0;
    m->document=false;
    ++m->revision;
}
/* Store the first premise inline, then walk the other premises in input order.
   Reserve the full chain before changing memory. */
Id memory_add_rule(Memory *m,const Atom *parts,unsigned count,Atom claim) {
    if(!parts || !count || count>CONDITIONS || count>capacity(m)-m->count)return 0;
    Id next=0;
    for(unsigned k=count-1;k>0;k--)
        next=memory_add(m,(Card){.claim=parts[k],.source=AND_PART,.time=-1,.ref=next});
    return memory_add(m,(Card){.claim=claim,.premise=parts[0],.source=CONDITION,
                               .time=-1,.ref=next});
}
Id memory_add(Memory *m, Card c) {
    if(m->count>=capacity(m) || c.ref>m->count) return 0;
    if((c.source==AND_PART || c.source==CONDITION) && c.ref &&
       m->cards[c.ref-1].source!=AND_PART)return 0;
    m->cards[m->count++]=c;
    ++m->revision;
    return m->count;
}
bool memory_replace(Memory *m, Id id, Card c) {
    if(!id || id>m->count || c.ref>=id) return false;
    if(m->cards[id-1].source==AND_PART || c.source==AND_PART ||
       (c.source==CONDITION && c.ref && m->cards[c.ref-1].source!=AND_PART))return false;
    m->cards[id-1]=c;
    ++m->revision;
    return true;
}
const Card *memory_get(const Memory *m, Id id) {
    return id && id<=m->count ? &m->cards[id-1] : NULL;
}
