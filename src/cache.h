#ifndef CACHE_H
#define CACHE_H
#include "critic.h"
#define SLOTS 32
typedef struct { Card query; Result result; } Entry;
typedef struct { uint64_t revision; unsigned used,cursor; Entry items[SLOTS]; } Cache;
bool cache_get(Cache *c,uint64_t revision,Card query,Result *out);
void cache_put(Cache *c,uint64_t revision,Card query,Result result);
#endif
