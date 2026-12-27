#ifndef NUMBERS_H
#define NUMBERS_H
#include "reasoner.h"

/* True if the action belongs to the numerical registry, even if undecided. */
bool number_proof(const Memory *m,const Facts *f,const Atom *goal,FactScope scope,Path *out);
#endif
