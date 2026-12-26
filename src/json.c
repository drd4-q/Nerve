#include "json.h"
#include <string.h>
#include <stdlib.h>
static char *skip(char *s) { return s+strspn(s," \t\r\n"); }
static int hex4(char **s) {
    if(strspn(*s,"0123456789abcdefABCDEF")<4) return -1;
    char buf[5]={0};
    memcpy(buf,*s,4); *s+=4;
    return (int)strtol(buf,NULL,16);
}
static char *string(char **cursor) {
    char *s=skip(*cursor);
    if(*s!='"') return NULL;
    char *start=++s,*d=s;
    while(*s!='"') {
        if((unsigned char)*s<32) return NULL;
        if(*s!='\\') { *d++=*s++; continue; }
        if(!*++s) return NULL;
        if(*s!='u') {
            const char *esc="\"\\/bfnrt";
            const char *p=strchr(esc,*s++);
            if(!p) return NULL;
            *d++="\"\\/\b\f\n\r\t"[p-esc];
            continue;
        }
        s++;
        int u=hex4(&s);
        if(u<=0) return NULL;
        if(u>=0xd800 && u<0xdc00) {
            if(strncmp(s,"\\u",2)) return NULL;
            s+=2;
            int lo=hex4(&s);
            if(lo<0xdc00 || lo>0xdfff) return NULL;
            u=65536+1024*(u-0xd800)+lo-0xdc00;
        } else if(u>=0xdc00 && u<=0xdfff) return NULL;
        if(u<128) *d++=(char)u;
        else {
            if(u<2048) *d++=(char)(192|(u>>6));
            else {
                if(u<65536) *d++=(char)(224|(u>>12));
                else {
                    *d++=(char)(240|(u>>18));
                    *d++=(char)(128|((u>>12)&63));
                }
                *d++=(char)(128|((u>>6)&63));
            }
            *d++=(char)(128|(u&63));
        }
    }
    *d=0; *cursor=s+1;
    return start;
}
bool json_row(char *line,Row *r) {
    *r=(Row){0};
    char *s=skip(line);
    if(*s++!='{') return false;
    for(;;) {
        char *k=string(&s);
        if(!k) return false;
        s=skip(s);
        if(*s++!=':') return false;
        s=skip(s);
        char *v;
        if(!strcmp(k,"id") && *s>='0' && *s<='9') {
            /* Move digits into already consumed space to keep the delimiter. */
            size_t n=strspn(s,"0123456789");
            if(n>1 && *s=='0') return false;
            v=memmove(s-1,s,n);
            v[n]=0;
            s+=n;
        } else v=string(&s);
        if(!v) return false;
        char **slot=!strcmp(k,"id")?&r->id:!strcmp(k,"context")?&r->context:
            !strcmp(k,"question")?&r->question:!strcmp(k,"answer")?&r->answer:NULL;
        if(!slot || *slot) return false;
        *slot=v;
        s=skip(s);
        if(*s=='}') return !*skip(s+1) && r->id && *r->id && r->context && r->question && r->answer;
        if(*s++!=',') return false;
    }
}
