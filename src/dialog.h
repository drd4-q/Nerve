#ifndef DIALOG_H
#define DIALOG_H
#include "engine.h"
/* A session uses its own Engine. It never invokes the text encoder. */
int dialog_run(Engine *engine,FILE *in,FILE *out,bool trace,bool wire);
#endif
