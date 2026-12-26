#ifndef MEMORY_H
#define MEMORY_H
#include "card.h"
typedef struct { Card cards[LIMIT]; Id count; uint64_t revision; } Memory;
void memory_clear(Memory *m);
Id memory_add(Memory *m, Card c);
const Card *memory_get(const Memory *m, Id id);
#endif
