#ifndef ENCODER_H
#define ENCODER_H
#include "memory.h"
#include "properties.h"
bool encode_context_with_properties(Memory *m,const char *text,const Properties *props);
bool encode_question_with_properties(const char *text,Card *q,const Properties *props);
bool encode_context(Memory *m, const char *text);
bool encode_question(const char *text, Card *q);
#endif
