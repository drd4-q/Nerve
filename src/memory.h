#ifndef MEMORY_H
#define MEMORY_H
#include "card.h"
/* Keep the original per-context budget outside document sessions. */
#define CARD_CAPACITY 2048
typedef struct { Card cards[CARD_CAPACITY]; Id count; uint64_t revision; bool document; } Memory;
#define CONDITIONS 6
Id memory_add_rule(Memory *m,const Atom *parts,unsigned count,Atom claim);
void memory_clear(Memory *m);
Id memory_add(Memory *m, Card c);
bool memory_replace(Memory *m, Id id, Card c);
const Card *memory_get(const Memory *m, Id id);
#endif
