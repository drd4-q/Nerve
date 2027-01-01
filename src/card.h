#ifndef CARD_H
#define CARD_H
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define WORD 96
#define LIMIT 256
typedef uint32_t Id;
typedef enum { PROPERTY, MEMBER, HAS, RELATION, SAID, SUBSET, EXCLUDES, IF } Kind;
/* AND_PART is an extra premise of a rule, never a fact by itself.
   A CONDITION card links to the first one by ref, each links to the next. */
typedef enum { FACT, RUMOR, REPORT, CONDITION, AND_PART } Source;
enum { MISSING_SUBJECT=1, MISSING_VALUE=2, UNKNOWN_TIME=4 };
/* Zero means unspecified in each dimension. Minutes are biased by one
   so midnight is distinct from an absent clock. Each rule atom has its
   own moment, including additional premises stored as AND_PART. */
typedef struct { int date; unsigned short minute; unsigned char part, hour12; } Moment;
static inline bool same_moment(Moment a,Moment b) {
    return a.date==b.date && a.minute==b.minute && a.part==b.part && a.hour12==b.hour12;
}
static inline bool dated(Moment a) { return a.date || a.minute || a.part || a.hour12; }
/* A bare hour is a pair of instants, never a minute on the 24-hour clock. */
static inline bool clock_matches(Moment want,Moment at) {
    if(!want.hour12)return !want.minute || want.minute==at.minute;
    if(at.hour12)return at.hour12==want.hour12;
    return at.minute && (at.minute-1)%720==(want.hour12%12)*60;
}
bool moment_read(const char *text,Moment *out);
void moment_write(char key[64],Moment t);
typedef struct {
    Kind kind;
    char subject[WORD], action[WORD], value[WORD];
    bool neg;
    /* Number belongs to this mention, including inside conditions.
       Keep canonical item identity independent of surface inflection. */
    unsigned char plural_subject, plural_value;
    Moment when;
} Atom;
typedef struct { char role[WORD], object[WORD]; } Participant;
static inline bool same_participant(const Participant *a,const Participant *b) {
    return !strcmp(a->role,b->role) && !strcmp(a->object,b->object);
}
typedef struct { char relation[WORD], object[WORD]; } Place;
static inline bool same_place(const Place *a,const Place *b) {
    return !strcmp(a->relation,b->relation) && !strcmp(a->object,b->object);
}
typedef struct {
    Atom claim, premise;
    Place place; /* Both empty if unspecified. No implicit wildcard. */
    Source source;
    char speaker[WORD];
    int time; /* -1 timeless or relative order, otherwise minutes */
    Id ref;
    unsigned missing;
    Participant participant;
    char residual[3*WORD]; /* Descriptive words, not independent predicates. */
} Card;
bool covers_description(const char *fact,const char *query);
bool same_description(const char *a,const char *b);
static inline bool same_context(const Card *a,const Card *b) {
    return same_place(&a->place,&b->place) && same_participant(&a->participant,&b->participant);
}
static inline bool same_key(Atom a, Atom b) {
    return a.kind==b.kind && same_moment(a.when,b.when) && !strcmp(a.subject,b.subject) &&
        !strcmp(a.action,b.action) && !strcmp(a.value,b.value);
}
static inline bool same_atom(Atom a, Atom b) {
    return same_key(a,b) && a.neg==b.neg;
}
#endif
