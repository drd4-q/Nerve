#ifndef REASONER_H
#define REASONER_H
#include "facts.h"
#define DEPTH 32
typedef struct { unsigned n; Id ids[DEPTH]; bool too_long; } Path;
typedef struct { int answer; Path proof, counter; bool limited; Id ignored; } Result;
typedef struct { unsigned subset, exclusion, condition; } Profile;
Path reason(const Memory *m,const Facts *f,Card query,Profile p,bool *limited);
#endif
