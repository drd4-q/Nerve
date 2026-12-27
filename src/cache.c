#include "cache.h"
static void sync_revision(Cache *c,uint64_t revision) {
    if(c->revision!=revision) {
        c->revision=revision;
        c->used=c->cursor=0;
    }
}
bool cache_get(Cache *c,uint64_t revision,Card q,Result *out) {
    sync_revision(c,revision);
    for(unsigned i=0;i<c->used;i++) {
        Card k=c->items[i].query;
        if(same_place(&k.place,&q.place) && k.time==q.time && k.missing==q.missing && k.source==q.source &&
           same_atom(k.claim,q.claim) && same_atom(k.premise,q.premise)) {
            *out=c->items[i].result;
            return true;
        }
    }
    return false;
}
void cache_put(Cache *c,uint64_t revision,Card q,Result r) {
    sync_revision(c,revision);
    c->items[c->cursor]=(Entry){q,r};
    c->cursor=(c->cursor+1)%SLOTS;
    if(c->used<SLOTS) c->used++;
}
