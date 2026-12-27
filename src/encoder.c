#include "encoder.h"
#include <stdio.h>
#include <stdlib.h>
#define EQ(a,b) (!strcmp((a),(b)))
typedef char Token[WORD];
static void copy(char *dst,const char *s) { strcpy(dst,s); }
static bool one(const char *s,const char *list) {
    size_t n=strlen(s);
    while(*list) {
        size_t k=strcspn(list," ");
        if(k==n && !memcmp(s,list,n)) return true;
        list+=k+(list[k]!=0);
    }
    return false;
}
static bool digit(char c) { return c>='0' && c<='9'; }

/* Lowercase ASCII and Russian without a locale or a Unicode dependency. */
static bool tokenize(const char *s,Token *w,int *count) {
    int n=0;
    while(*s) {
        if(strchr(" \t\r\n,?\"()",*s)) { s++; continue; }
        if(!strncmp(s,"«",2)||!strncmp(s,"»",2)) { s+=2; continue; }
        if(n==48) return false;
        int k=0;
        while(*s && (!strchr(" \t\r\n,?\"()",*s) ||
                     (*s==',' && k && digit(s[-1]) && digit(s[1]))) &&
              strncmp(s,"«",2) && strncmp(s,"»",2)) {
            if(k>=WORD-2) return false;
            unsigned char a=*s++,b=*s;
            if(a==208 && b>=144 && b<=175) {
                s++;
                w[n][k++]=(char)(b<160?208:209);
                a=b<160?b+32:b-32;
            } else if(a==208 && b==129) {
                s++;
                w[n][k++]=(char)209;
                a=145;
            } else if(a>='A' && a<='Z') a+=32;
            w[n][k++]=(char)a;
        }
        if(k && strchr(":!.",w[n][k-1])) k--;
        w[n][k]=0;
        if(k) n++;
    }
    *count=n;
    return true;
}
static void noun(char *dst,const char *s,bool plural) {
    copy(dst,s);
    size_t n=strlen(s);
    if(n>4 && plural && one(s+n-2,"ы и")) dst[n-2]=0;
    if(n>6 && !plural && EQ(s+n-4,"ом")) dst[n-4]=0;
}
static const char *state(const char *s,bool *neg) {
    static const char *pairs[][3]={
        {"открыт","открыт открыта открыто открыты открыли","закрыт закрыта закрыто закрыты закрыли"},
        {"включён","включен включён включена включено включены включили","выключен выключён выключена выключено выключены выключили"},
        {"заперт","заперт заперта заперто заперли","отперт отперта отперто отперли"},
        {"работает","работает работал работала запустили","остановлен остановили"},
        {"горит","горит горел горела зажгли","погас погасла погасили"},
        {"активен","активен активна активно","неактивен неактивна неактивно"}
    };
    for(unsigned i=0;i<sizeof pairs/sizeof pairs[0];i++) {
        if(one(s,pairs[i][1])) return pairs[i][0];
        if(one(s,pairs[i][2])) { *neg=!*neg; return pairs[i][0]; }
    }
    return s;
}
static bool atom(const Properties *props,Token *w,int n,Atom *a) {
    const char *v[6];
    int k=0;
    *a=(Atom){0};
    for(int i=0;i<n;i++) {
        if(one(w[i],"был была было были есть сейчас")) continue;
        if(EQ(w[i],"не")) { if(!k || a->neg || i+1==n) return false; a->neg=!a->neg; continue; }
        if(one(w[i],"или если возможно вероятно каждый все никто только некоторые и либо ни что ли то якобы наверное говорят слух отчёт отчет")) return false;
        if(k==6) return false;
        v[k++]=w[i];
    }
    if(k==3 && EQ(v[0],"у")) {
        if(EQ(v[2],"нет")) return false;
        a->kind=HAS; copy(a->subject,v[1]); copy(a->value,v[2]); return true;
    }
    if(k==4 && EQ(v[0],"у") && EQ(v[2],"нет")) {
        a->kind=HAS; copy(a->subject,v[1]); copy(a->value,v[3]); a->neg=!a->neg;
        return true;
    }
    if(k==3 && one(v[1],"является это — -")) {
        a->kind=MEMBER; copy(a->subject,v[0]);
        if(EQ(v[1],"является")) noun(a->value,v[2],false);
        else copy(a->value,v[2]);
        return true;
    }
    if(k==3 && props && number_find(&props->numbers,v[1])) {
        if(!number_valid(v[2])) return false;
        a->kind=RELATION;
        copy(a->subject,v[0]); copy(a->action,v[1]); copy(a->value,v[2]);
        return true;
    }
    if(k==3 && (one(v[1],"любит знает видит содержит поддерживает") ||
                relation_known(props,v[1]))) {
        a->kind=RELATION; copy(a->subject,v[0]); copy(a->action,v[1]); copy(a->value,v[2]);
        return true;
    }
    if(k!=2 || one(v[0],"у по в на нет") || EQ(v[1],"нет")) return false;
    a->kind=PROPERTY;
    const char *changes="включили выключили открыли закрыли заперли отперли зажгли погасили остановили запустили";
    bool reverse=one(v[0],changes);
    if(a->neg && (reverse || one(v[1],changes)))
        return false; /* Failure to change state does not prove the opposite state. */
    copy(a->subject,v[reverse]);
    copy(a->value,state(v[!reverse],&a->neg));
    return true;
}
static bool parse(const Properties *props,Memory *m,Token *w,int n,Card *c,Atom *parts,unsigned *count) {
    *c=(Card){.time=-1};
    if(n>=2 && EQ(w[0],"в")) {
        int h=0,min=0; char tail;
        if(strlen(w[1])>5 || (sscanf(w[1],"%d:%d%c",&h,&min,&tail)!=2 &&
            sscanf(w[1],"%d%c",&h,&tail)!=1) || h<0 || h>23 || min<0 || min>59) return false;
        c->time=h*60+min;
        w+=2; n-=2;
        if(n && one(*w,"час часа часов")) { w++; n--; }
    }
    /* "Горит ли свет", "видит ли X Y", "есть ли у X Y". */
    if(n>=3 && EQ(w[1],"ли")) {
        if(m) return false;
        if(!one(*w,"есть был была было были")) {
            Token predicate;
            copy(predicate,w[0]);
            copy(w[0],w[2]);
            copy(w[2],predicate);
        }
        memmove(w+1,w+2,(size_t)(n-2)*sizeof(Token));
        n--;
    }
    if(n>=3 && EQ(*w,"если")) {
        for(int j=2;j<n;j++) if(EQ(w[j],"то")) {
            if(!m || c->time>=0 || !atom(props,w+j+1,n-j-1,&c->claim))return false;
            *count=0;
            int start=1;
            for(int i=1;i<=j;i++)if(i==j || EQ(w[i],"и")) {
                if(*count==CONDITIONS || !atom(props,w+start,i-start,&parts[*count]))return false;
                (*count)++;
                start=i+1;
            }
            c->source=CONDITION;
            c->premise=parts[0];
            return true;
        }
        return false;
    }
    if(n>=4 && (one(*w,"каждый каждая каждое все") ||
       (EQ(*w,"ни") && one(w[1],"один одна одно")))) {
        bool dis=EQ(*w,"ни"),pl=EQ(*w,"все");
        int i=1+dis;
        Atom *a=&c->claim;
        a->kind=dis?EXCLUDES:SUBSET;
        noun(a->subject,w[i++],pl);
        if(dis) { if(i>=n || !EQ(w[i],"не")) return false; i++; }
        if(i+2!=n || !one(w[i],"является являются это — -") || c->time>=0) return false;
        if(pl && EQ(w[i],"являются")) {
            copy(a->value,w[i+1]);
            size_t z=strlen(a->value);
            if(z>6 && EQ(a->value+z-6,"ами")) a->value[z-6]=0;
        } else if(EQ(w[i],"является") || pl) noun(a->value,w[i+1],pl);
        else copy(a->value,w[i+1]);
        return true;
    }
    if(n>=2 && EQ(*w,"по") && one(w[1],"слухам отчёту отчету данным словам")) {
        c->source=EQ(w[1],"слухам")?RUMOR:REPORT;
        int i=EQ(w[1],"словам")?3:2;
        if(n<=i) return false;
        if(i==3) copy(c->speaker,w[2]);
        return atom(props,w+i,n-i,&c->claim);
    }
    if(n>=2 && one(*w,"слух отчёт отчет говорят")) {
        c->source=one(*w,"говорят слух")?RUMOR:REPORT;
        int i=1+EQ(w[1],"что");
        return atom(props,w+i,n-i,&c->claim);
    }
    int j=1+(n>1 && EQ(w[1],"не"));
    if(n>j && one(w[j],"сказал сказала заявил заявила сообщил сообщила утверждает написал написала")) {
        c->source=REPORT;
        copy(c->speaker,*w);
        int i=j+1;
        if(i<n && EQ(w[i],"что")) i++;
        if(!atom(props,w+i,n-i,&c->claim)) return false;
        if(m) {
            c->ref=memory_add(m,*c);
            if(!c->ref) return false;
        }
        /* A speech act and its content have distinct truth values. */
        c->premise=c->claim;
        c->claim=(Atom){.kind=SAID,.neg=j==2};
        copy(c->claim.subject,*w);
        copy(c->claim.action,w[j]);
        c->source=FACT;
        return true;
    }
    return atom(props,w,n,&c->claim);
}
bool encode_context(Memory *m,const char *text) {
    return encode_context_with_properties(m,text,NULL);
}
bool encode_context_with_properties(Memory *m,const char *text,const Properties *props) {
    while(*text) {
        /* Keep quoted speech together even across sentence boundaries. */
        size_t len=0;
        bool quoted=false, compound=false;
        while(text[len]) {
            if(text[len]=='"' || !strncmp(text+len,"«",2) || !strncmp(text+len,"»",2))
                quoted=!quoted;
            if(text[len]=='.' && len && digit(text[len-1]) && digit(text[len+1])) {
                len++;
                continue;
            }
            if(strchr(".;!?\n",text[len])) {
                if(!quoted) break;
                if(text[len]=='?' || (text[len+1]!='"' && strncmp(text+len+1,"»",2)))
                    compound=true;
            }
            len++;
        }
        if(len>=4096) return false;
        char buf[4096];
        memcpy(buf,text,len); buf[len]=0;
        Token w[48]; int n;
        if(!tokenize(buf,w,&n)) return false;
        if(n) {
            Card c;
            Atom parts[CONDITIONS];
            unsigned count=0;
            if(quoted || compound || text[len]=='?' || strchr(buf,'?') ||
               !parse(props,m,w,n,&c,parts,&count)) {
                c=(Card){.time=-1,.missing=MISSING_VALUE|MISSING_SUBJECT};
                if(n==1) {
                    copy(c.claim.subject,*w);
                    c.missing=MISSING_VALUE;
                }
            }
            if(c.source==CONDITION) {
                if(!memory_add_rule(m,parts,count,c.claim))return false;
            } else if(!memory_add(m,c))return false;
        }
        text+=len;
        if(*text) text++;
    }
    return true;
}
bool encode_question(const char *text,Card *q) {
    return encode_question_with_properties(text,q,NULL);
}
bool encode_question_with_properties(const char *text,Card *q,const Properties *props) {
    Token w[48]; int n;
    const char *mark=strchr(text,'?');
    if(mark && mark[1+strspn(mark+1," \t\r\n")]) return false;
    return tokenize(text,w,&n) && parse(props,NULL,w,n,q,NULL,NULL) && q->source==FACT &&
           q->claim.kind!=SUBSET && q->claim.kind!=EXCLUDES;
}
