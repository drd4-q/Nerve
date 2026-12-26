#include "memory.h"
void memory_clear(Memory *m) {
    m->count=0;
    ++m->revision;
}
Id memory_add(Memory *m, Card c) {
    if(m->count==LIMIT || c.ref>m->count) return 0;
    m->cards[m->count++]=c;
    ++m->revision;
    return m->count;
}
const Card *memory_get(const Memory *m, Id id) {
    return id && id<=m->count ? &m->cards[id-1] : NULL;
}
