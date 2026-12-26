#ifndef ENGINE_H
#define ENGINE_H
#include "cache.h"
#include "encoder.h"
#include <stdio.h>
typedef struct { Memory mem; Facts index; Cache cache; Profile profile; Properties properties; } Engine;
Result engine_ask(Engine *e,const char *question);
const char *label(int answer);
void explain(FILE *out,const Memory *m,Result r);
#endif
