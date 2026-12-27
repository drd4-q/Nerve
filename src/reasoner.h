#ifndef REASONER_H
#define REASONER_H
#include "facts.h"
#define DEPTH 32
/* Postorder. span[i] counts the nodes in the subtree ending at ids[i]. */
typedef struct { unsigned n; Id ids[DEPTH]; bool too_long; uint8_t span[DEPTH]; } Path;
typedef struct { int answer; Path proof, counter; bool limited; Id ignored; } Result;
typedef struct { unsigned subset, exclusion, condition; } Profile;
bool directed_role(const Place *place);
bool passive_match(const Atom *goal,const Atom *active);
Atom premise_goal(Atom premise);
bool timed_rule(const Memory *m,const Card *rule);
Path reason(const Memory *m,const Facts *f,Card query,Profile p,bool *limited);
#endif
