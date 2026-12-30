#ifndef ENGINE_H
#define ENGINE_H
#include "cache.h"
#include "encoder.h"
#include <stdio.h>
typedef struct { Memory mem; Facts index; Cache cache; Profile profile; Properties properties; } Engine;
Result engine_ask_card(Engine *e,Card q);
Result engine_ask(Engine *e,const char *question);
const char *label(int answer);
void explain_rules(FILE *out,Engine *e,Card q,Result r,bool verbose);
bool same_description(const char *a,const char *b);
void explain(FILE *out,const Memory *m,Result r);
#endif
