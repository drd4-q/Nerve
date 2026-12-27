#ifndef PROPERTIES_H
#define PROPERTIES_H
#include "card.h"
#include <stdio.h>

typedef struct {
    Kind kind;
    char name[WORD];
    bool stable;
} StateProperty;
enum { TRANSITIVE=1, ASYMMETRIC=2, FUNCTIONAL=4 };
typedef struct {
    char name[WORD];
    unsigned flags;
} RelationProperty;
typedef enum { NUM_EQ, NUM_LT, NUM_LE, NUM_GT, NUM_GE, NUM_NE } Comparison;
typedef struct {
    char action[WORD], quantity[WORD];
    Comparison op;
} NumberProperty;
typedef struct {
    NumberProperty items[LIMIT];
    unsigned count;
} Numbers;

const NumberProperty *number_find(const Numbers *numbers,const char *action);
bool number_valid(const char *value);

typedef struct {
    char first[WORD],second[WORD];
} Composition;
typedef struct {
    Composition items[LIMIT];
    unsigned count;
} Compositions;

bool composes(const Compositions *rules,const char *first,const char *second);
typedef struct { char action[WORD],cancel[WORD]; } ResultUntil;
typedef struct { char before[WORD],after[WORD]; } ClockOrder;
typedef struct {
    ClockOrder clock;
    Compositions compositions;
    Numbers numbers;
    RelationProperty relations[LIMIT];
    unsigned nrelations;
    StateProperty states[LIMIT];
    ResultUntil results[LIMIT];
    unsigned nresults;
    unsigned count;
} Properties;

bool properties_read(Properties *out, FILE *file);
unsigned relation_flags(const Properties *properties,const char *name);
bool relation_known(const Properties *properties,const char *name);
bool state_stable(const Properties *properties, const Atom *atom);
#endif
