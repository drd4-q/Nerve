#ifndef EVOLVE_H
#define EVOLVE_H
#include "reasoner.h"
void evolve_keep(Path *best,Path candidate);
void evolve_learn(Profile *p,const Memory *m,Path proof);
unsigned evolve_priority(Profile p,const Card *rule);
#endif
