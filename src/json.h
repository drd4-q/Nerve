#ifndef JSON_H
#define JSON_H
#include <stdbool.h>
typedef struct { char *id,*context,*question,*answer; } Row;
bool json_row(char *line,Row *r);
#endif
