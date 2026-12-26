#ifndef CARD_H
#define CARD_H
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define WORD 96
#define LIMIT 256
typedef uint32_t Id;
typedef enum { PROPERTY, MEMBER, HAS, RELATION, SAID, SUBSET, EXCLUDES, IF } Kind;
typedef enum { FACT, RUMOR, REPORT, CONDITION } Source;
enum { MISSING_SUBJECT=1, MISSING_VALUE=2, UNKNOWN_TIME=4 };
typedef struct {
    Kind kind;
    char subject[WORD], action[WORD], value[WORD];
    bool neg;
} Atom;
typedef struct {
    Atom claim, premise;
    Source source;
    char speaker[WORD];
    int time; /* -1 timeless or relative order, otherwise minutes */
    Id ref;
    unsigned missing;
} Card;
static inline bool same_key(Atom a, Atom b) {
    return a.kind==b.kind && !strcmp(a.subject,b.subject) &&
        !strcmp(a.action,b.action) && !strcmp(a.value,b.value);
}
static inline bool same_atom(Atom a, Atom b) {
    return same_key(a,b) && a.neg==b.neg;
}
#endif
