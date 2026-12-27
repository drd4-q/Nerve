#ifndef FACTS_H
#define FACTS_H
#include "memory.h"
#include "properties.h"
#define BUCKETS 521
typedef struct {
    ClockOrder clock;
    Numbers numbers;
    Compositions compositions;
    bool incomplete;
    bool stable[LIMIT+1];
    unsigned relation[LIMIT+1];
    int latest;
    Id ignored[BUCKETS], head[BUCKETS], next[LIMIT+1], rules[LIMIT];
    unsigned nrules;
    uint64_t revision;
} Facts;
void facts_build_with_properties(Facts *f,const Memory *m,const Properties *properties);
void facts_build(Facts *f,const Memory *m);
Id facts_first(const Facts *f,const Atom *a);
Id facts_ignored(const Facts *f,const Memory *m,const Card *q);
typedef struct { int time; const Place *place; Moment when; bool explicit_time; const Participant *participant; } FactScope;
bool facts_in_scope(const Facts *f,const Memory *m,Id id,FactScope scope);
bool facts_active(const Facts *f,const Memory *m,Id id,int time);
#endif
