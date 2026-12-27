#include "dialog.h"
#include <stdlib.h>

enum { SUBJECT, VALUE, SLOTS_PER_CARD };
#define WORDS 64
typedef struct { int gender; char group[WORD]; } Tag;
typedef struct {
    Card card;
    Tag tags[SLOTS_PER_CARD];
    bool ask, hole[SLOTS_PER_CARD];
} Turn;
typedef struct {
    Engine *e;
    FILE *out;
    bool trace, waiting, has_last;
    unsigned slot;
    Id last_id;
    Turn pending, last;
    Tag tags[LIMIT][SLOTS_PER_CARD];
} Dialog;
typedef struct {
    const char *names[2*LIMIT];
    unsigned n;
    bool confirm;
} Candidates;

static char *slot(Turn *t,unsigned k) {
    return k==SUBJECT?t->card.claim.subject:t->card.claim.value;
}
static int gender(const char *s) {
    const char *codes[]={"м","ж","ср","мн"};
    for(int i=0;i<4;i++) if(!strcmp(s,codes[i])) return 1<<i;
    return 0;
}
static int pronoun(const char *s) {
    if(!strcmp(s,"его") || !strcmp(s,"ему") || !strcmp(s,"него") ||
       !strcmp(s,"нему") || !strcmp(s,"нём") ||
       !strcmp(s,"нем"))return gender("м")|gender("ср");
    if(!strcmp(s,"им") || !strcmp(s,"ним"))return gender("м")|gender("ср")|gender("мн");
    const char *forms[][12]={
        {"он","Он",NULL},
        {"она","Она","её","ее","ей","неё","нее","ней","ею","нею",NULL},
        {"оно","Оно",NULL},
        {"они","Они","их","ними","них",NULL}};
    for(int i=0;i<4;i++)
        for(int j=0;forms[i][j];j++) if(!strcmp(s,forms[i][j])) return 1<<i;
    return 0;
}
static bool word(char *dest,const char *src) {
    if(!*src || strlen(src)>=WORD) return false;
    strcpy(dest,src);
    return true;
}
/* name[:gender][:group], or a typed hole. No guessing gender from spelling. */
static bool field(Turn *t,unsigned k,char *s) {
    Tag *tag=&t->tags[k];
    char *suffix=strchr(s,':');
    if(suffix) *suffix++=0;
    int g=pronoun(s);
    *tag=(Tag){.gender=g};
    if(suffix) {
        char *group=strchr(suffix,':');
        if(group) *group++=0;
        int explicit_gender=gender(suffix);
        if(explicit_gender) {
            if(g && !(g & explicit_gender)) return false;
            tag->gender=explicit_gender;
        } else {
            if(group) return false;
            group=suffix;
        }
        if(group && (strchr(group,':') || !word(tag->group,group))) return false;
    }
    t->hole[k]=g || !strcmp(s,"_");
    if(t->hole[k]) { *slot(t,k)=0; return true; }
    return word(slot(t,k),s);
}
static bool number(const char *s,long lo,long hi,long *v) {
    char *end;
    *v=strtol(s,&end,10);
    return end!=s && !*end && *v>=lo && *v<=hi;
}
static bool parse_turn(Turn *t,char **w,int n) {
    *t=(Turn){.ask=!strcmp(*w,"?"),.card.time=-1};
    Card *c=&t->card;
    Atom *a=&c->claim;
    int i=1;
    if(i<n && w[i][0]=='@') {
        long time;
        if(!number(w[i++]+1,0,1439,&time))return false;
        c->time=(int)time;
    }
    if(!t->ask && i<n) {
        if(!strcmp(w[i],"U")) { c->source=RUMOR; i++; }
        else if(!strncmp(w[i],"R:",2)) {
            c->source=REPORT;
            if(!word(c->speaker,w[i++]+2)) return false;
        }
    }
    if(i>=n)return false;
    const char *kind=w[i++];
    if(*kind=='!') { a->neg=true; kind++; }
    if(!strcmp(kind,"p"))a->kind=PROPERTY;
    else if(!strcmp(kind,"m"))a->kind=MEMBER;
    else if(!strcmp(kind,"h"))a->kind=HAS;
    else if(!strcmp(kind,"r"))a->kind=RELATION;
    else if(!strcmp(kind,"b"))a->kind=SUBSET;
    else if(!strcmp(kind,"x"))a->kind=EXCLUDES;
    else return false;
    if((a->kind==EXCLUDES || a->kind==SUBSET) && (a->neg || t->ask))return false;
    if(n-i!=(a->kind==RELATION?3:2))return false;
    if(!field(t,SUBJECT,w[i++]))return false;
    if(a->kind==RELATION && (!strcmp(w[i],"_") || !word(a->action,w[i++])))return false;
    return field(t,VALUE,w[i]);
}

static bool compatible(Tag a,Tag b) {
    return (!a.gender || !b.gender || a.gender==b.gender)
        && (!*a.group || !*b.group || !strcmp(a.group,b.group));
}
/* A property or class label can fill a value gap but is never a participant. */
static bool participant(const Atom *a,unsigned k) {
    if(a->kind==SUBSET || a->kind==EXCLUDES)return false;
    if(k==SUBJECT)return true;
    return (a->kind==HAS || a->kind==RELATION) && !number_valid(a->value);
}
static bool known(const Dialog *d,const Turn *t,Id skip) {
    const Memory *m=&d->e->mem;
    for(unsigned k=0;k<2;k++) {
        const char *name=k?t->card.claim.value:t->card.claim.subject;
        if(!*name || !participant(&t->card.claim,k))continue;
        for(Id i=1;i<=m->count;i++) {
            if(i==skip)continue;
            const Atom *a=&memory_get(m,i)->claim;
            for(unsigned j=0;j<2;j++)
                if(participant(a,j) && !strcmp(name,j?a->value:a->subject) &&
                   !compatible(t->tags[k],d->tags[i-1][j]))return false;
        }
    }
    return !participant(&t->card.claim,VALUE) || strcmp(t->card.claim.subject,t->card.claim.value)
        || compatible(t->tags[0],t->tags[1]);
}
/* Combine consistent annotations from different mentions of the same entity. */
static Tag describe(const Dialog *d,const char *name) {
    Tag found={0};
    const Memory *m=&d->e->mem;
    for(Id i=1;i<=m->count;i++) {
        const Atom *a=&memory_get(m,i)->claim;
        for(unsigned j=0;j<2;j++)if(participant(a,j) && !strcmp(name,j?a->value:a->subject)) {
            Tag tag=d->tags[i-1][j];
            if(tag.gender)found.gender=tag.gender;
            if(*tag.group)word(found.group,tag.group);
        }
    }
    return found;
}
/* Candidate selection never asks the reasoner which answer would be provable. */
static Candidates find(const Dialog *d,unsigned k) {
    Candidates result={0};
    const Memory *m=&d->e->mem;
    const Atom *q=&d->pending.card.claim;
    Tag wanted=d->pending.tags[k];
    for(Id i=1;i<=m->count;i++) {
        /* Names mentioned only inside a rule are not participants. */
        Source source=memory_get(m,i)->source;
        if(source==CONDITION || source==AND_PART) continue;
        const Atom *a=&memory_get(m,i)->claim;
        for(unsigned j=0;j<2;j++) {
            const char *name=j?a->value:a->subject;
            if(!wanted.gender && !*wanted.group) {
                if(k!=j)continue;
                if(k==VALUE && (a->kind!=q->kind || strcmp(a->action,q->action)))continue;
                if(k==SUBJECT && (a->kind==SUBSET || a->kind==EXCLUDES))continue;
            } else {
                if(!participant(a,j))continue;
                Tag tag=describe(d,name);
                if(*wanted.group && strcmp(wanted.group,tag.group))continue;
                if(wanted.gender && !(tag.gender & wanted.gender)) {
                    /* Missing gender is possible, never certain. Without an
                       explicit group, keep the role of an unmarked mention. */
                    if(tag.gender || !(wanted.gender & (gender("м")|gender("ж"))))continue;
                    if(k!=j && !*wanted.group)continue;
                    result.confirm=true;
                }
            }
            unsigned u=0;
            while(u<result.n && strcmp(result.names[u],name))u++;
            if(u==result.n)result.names[result.n++]=name;
        }
    }
    return result;
}
static void prompt(Dialog *d,Candidates c) {
    fprintf(d->out,"%s: ",d->slot==SUBJECT?"Кто":"Что");
    for(unsigned i=0;i<c.n;i++)
        fprintf(d->out,"%s%s",i==0?"":i+1==c.n?" или ":", ",c.names[i]);
    fputs("?\n",d->out);
}
static void bind_slot(Dialog *d,unsigned k,const char *name) {
    d->pending.tags[k]=describe(d,name);
    word(slot(&d->pending,k),name);
    d->pending.hole[k]=false;
    if(d->trace)fprintf(d->out,"= %s %s\n",k?"value":"subject",name);
}
static void finish(Dialog *d,Turn t,Id edit) {
    Memory *m=&d->e->mem;
    if(!known(d,&t,edit)) { fputs("Ошибка: несовместимые метки\n",d->out);return; }
    if(t.ask) {
        Result r=engine_ask_card(d->e,t.card);
        fprintf(d->out,"%s\n",label(r.answer));
        explain_rules(d->out,d->e,t.card,r,d->trace);
    } else {
        Id id=edit;
        if(id) {
            if(!memory_replace(m,id,t.card)) {
                fputs("Ошибка: неверная ссылка\n",d->out);
                return;
            }
        } else id=memory_add(m,t.card);
        if(!id) { fputs("Память заполнена\n",d->out);return; }
        memcpy(d->tags[id-1],t.tags,sizeof t.tags);
        fprintf(d->out,"#%u\n",id);
    }
    d->last=t;
    d->last_id=t.ask?0:(edit?edit:m->count);
    d->has_last=true;
}
static void resolve(Dialog *d) {
    Turn *t=&d->pending;
    Candidates choices[2]={0};
    d->waiting=false;
    for(unsigned k=0;k<2;k++)if(t->hole[k]) {
        choices[k]=find(d,k);
        if(!choices[k].n) {
            d->has_last=false;
            fputs("неизвестно\n",d->out);
            return;
        }
    }
    for(unsigned k=0;k<2;k++)if(t->hole[k]) {
        if(choices[k].n>1 || choices[k].confirm) {
            d->waiting=true;
            d->slot=k;
            prompt(d,choices[k]);
            return;
        }
        bind_slot(d,k,choices[k].names[0]);
    }
    finish(d,*t,0);
}

static bool contains(Candidates c,const char *name) {
    for(unsigned i=0;i<c.n;i++)if(!strcmp(c.names[i],name))return true;
    return false;
}
static void reply(Dialog *d,const char *old,const char *name) {
    Candidates c=find(d,d->slot);
    if(!contains(c,name) || (old && (!contains(c,old) || !strcmp(old,name)))) {
        prompt(d,c);
        return;
    }
    bind_slot(d,d->slot,name);
    resolve(d);
}
/* An edit targets one occurrence. A corrected question is asked again. */
static bool correct(Dialog *d,Id id,const char *old,char *replacement) {
    Turn t={0};
    if(id) {
        const Card *c=memory_get(&d->e->mem,id);
        if(!c || c->source==CONDITION || c->source==AND_PART)return false;
        t.card=*c;
        memcpy(t.tags,d->tags[id-1],sizeof t.tags);
    } else {
        if(!d->has_last)return false;
        t=d->last;
        id=d->last_id;
    }
    bool subject=!strcmp(slot(&t,SUBJECT),old);
    bool value=!strcmp(slot(&t,VALUE),old);
    bool action=t.card.claim.kind==RELATION && !strcmp(t.card.claim.action,old);
    if(subject+value+action!=1)return false;
    if(action) {
        if(!strcmp(replacement,"_") || !word(t.card.claim.action,replacement))return false;
    } else {
        unsigned k=subject?SUBJECT:VALUE;
        if(!field(&t,k,replacement) || t.hole[k])return false;
    }
    finish(d,t,id);
    return true;
}
/* + if p A x & p B y > p C z   (all conditions are required) */
static bool add_rule(Dialog *d,char **w,int n) {
    Atom atoms[CONDITIONS+1];
    unsigned count=0,cut=0;
    int start=2;
    for(int i=2;i<=n;i++) {
        if(i<n && strcmp(w[i],"&") && strcmp(w[i],">"))continue;
        int len=i-start;
        if(len<3 || len>4 || count>CONDITIONS)return false;
        char *part[5]={"+"};
        for(int j=0;j<len;j++)part[j+1]=w[start+j];
        Turn t;
        if(!parse_turn(&t,part,len+1) || t.card.source!=FACT || t.card.time!=-1 ||
           t.hole[SUBJECT] || t.hole[VALUE] || t.card.claim.kind>RELATION)return false;
        atoms[count++]=t.card.claim;
        if(i<n && !strcmp(w[i],">")) {
            if(cut)return false;
            cut=count;
        }
        start=i+1;
    }
    if(!cut || cut!=count-1)return false;
    Memory *m=&d->e->mem;
    Id id=memory_add_rule(m,atoms,cut,atoms[cut]);
    if(!id) { fputs("Память заполнена\n",d->out);return true; }
    memset(d->tags[id-cut],0,cut*sizeof d->tags[0]);
    fprintf(d->out,"#%u\n",id);
    d->has_last=false;
    return true;
}
static void trim_end(char *s,char mark) {
    size_t n=strlen(s);
    if(n && s[n-1]==mark)s[n-1]=0;
}
static bool command(Dialog *d,char **w,int n) {
    if(n==1 && !strcmp(*w,"/reset")) {
        memory_clear(&d->e->mem);
        d->has_last=d->waiting=false;
        return true;
    }
    if(n==1 && !strcmp(*w,"/cancel")) {
        d->waiting=false;
        return true;
    }
    char *old=NULL,*name=NULL;
    long id=0;
    if(n==5 && (!strcmp(*w,"нет,") || !strcmp(*w,"Нет,")) &&
       !strcmp(w[1],"не") && !strcmp(w[3],"а")) {
        old=w[2];
        name=w[4];
        trim_end(old,',');
        trim_end(name,'.');
    } else if(!strcmp(*w,"!")) {
        if(n==4 && w[1][0]=='#') {
            if(!number(w[1]+1,1,LIMIT,&id) || d->waiting)return false;
        } else if(n!=3)return false;
        old=w[n-2];
        name=w[n-1];
    }
    if(d->waiting) {
        if(!name && n==1)name=*w;
        if(!name && n==2 && !strcmp(*w,"="))name=w[1];
        if(!name)return false;
        reply(d,old,name);
        return true;
    }
    if(old)return correct(d,(Id)id,old,name);
    if(n>2 && !strcmp(*w,"+") && !strcmp(w[1],"if"))return add_rule(d,w,n);
    if(strcmp(*w,"+") && strcmp(*w,"?"))return false;
    Turn t;
    if(!parse_turn(&t,w,n))return false;
    d->pending=t;
    resolve(d);
    return true;
}
int dialog_run(Engine *engine,FILE *in,FILE *out,bool trace) {
    Dialog d={.e=engine,.out=out,.trace=trace};
    memory_clear(&engine->mem);
    char line[2048];
    while(fgets(line,sizeof line,in)) {
        if(!strchr(line,'\n') && !feof(in)) {
            int ch;
            while((ch=fgetc(in))!='\n' && ch!=EOF) {}
            fputs("Ошибка: длинная строка\n",out);
        } else {
            char *w[WORDS];
            int n=0;
            for(char *s=strtok(line," \t\r\n");s && n<WORDS;s=strtok(NULL," \t\r\n"))
                w[n++]=s;
            if(!n)continue;
            if(n==1 && !strcmp(*w,"/quit"))break;
            if(n==WORDS || !command(&d,w,n))fputs("Ошибка: проверьте реплику\n",out);
        }
        if(trace)fputc('\n',out);
        if(fflush(out))return 2;
    }
    return ferror(in)?2:0;
}
