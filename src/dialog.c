#include "dialog.h"
#include <stdlib.h>

typedef enum { POLAR, WHO, WHERE, WHEN, CLOCK, COUNT, WHAT, ROLE, TO, FROM, ON_PERSON, ON_THING } Target;
enum { SUBJECT, VALUE, OTHER, SLOTS_PER_CARD };
#define WORDS 64
typedef struct { int gender; bool plural; char group[WORD]; } Tag;
typedef struct {
    Card card;
    Tag tags[SLOTS_PER_CARD];
    Target target;
    int asof;
    Id occurrence;
    bool ask, hole[SLOTS_PER_CARD];
} Turn;
typedef struct {
    Engine *e;
    FILE *out;
    bool trace, wire, waiting, has_last;
    unsigned slot;
    Id last_id;
    Turn pending, last;
    Tag tags[CARD_CAPACITY][SLOTS_PER_CARD];
} Dialog;
typedef struct {
    const char *names[SLOTS_PER_CARD*CARD_CAPACITY];
    unsigned n;
    bool confirm;
} Candidates;

static char *slot(Turn *t,unsigned k) {
    if(k==OTHER)return t->card.participant.object;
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
        /* A plural mention of an item retains its canonical singular key. */
        char *plural=strstr(suffix,"+мн");
        if(plural && !strcmp(plural,"+мн")) {
            *plural=0;
            if(g || !gender(suffix) || gender(suffix)==gender("мн"))return false;
            tag->plural=true;
        }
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
static void keep_number(Turn *t) {
    Tag s=t->tags[SUBJECT],v=t->tags[VALUE];
    t->card.claim.plural_subject=s.plural || s.gender==gender("мн");
    t->card.claim.plural_value=v.plural || v.gender==gender("мн");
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
    if(i<n && *w[i]=='~') {
        const char *rest=w[i++]+1;
        if(!*rest || strlen(rest)>=sizeof c->residual)return false;
        strcpy(c->residual,rest);
    }
    if(t->ask && i<n && !strncmp(w[i],"asof/",5)) {
        Moment today;
        if(!moment_read(w[i++]+5,&today) || !today.date || today.part || today.hour12)return false;
        t->asof=today.date;
    }
    if(i<n && w[i][0]=='@') {
        if(!moment_read(w[i++]+1,&a->when))return false;
    }
    if(t->ask && i<n) {
        if(!strcmp(w[i],"где")) { t->target=WHERE; i++; }
        else if(!strcmp(w[i],"во-сколько")) { t->target=CLOCK; i++; }
        else if(!strcmp(w[i],"сколько")) { t->target=COUNT; i++; }
        else if(!strcmp(w[i],"когда")) { t->target=WHEN; i++; }
        else if(!strcmp(w[i],"куда")) { t->target=TO; i++; }
        else if(!strcmp(w[i],"откуда")) { t->target=FROM; i++; }
        else if(!strcmp(w[i],"на-ком")) { t->target=ON_PERSON; i++; }
        else if(!strcmp(w[i],"на-чём")) { t->target=ON_THING; i++; }
    }
    /* Old %datv and %.../acc drafts are read as participants, never as
       locations. New drafts use separate %place and ^role tokens. */
    while(i<n && (w[i][0]=='%' || w[i][0]=='^')) {
        bool role=w[i][0]=='^';
        char *key=w[i++]+1,*object=strchr(key,':');
        if(!object)return false;
        *object++=0;
        if(!strcmp(key,"_") || !strcmp(object,"_"))return false;
        bool direction=!strcmp(key,"на/acc") || !strcmp(key,"в/acc") ||
                       !strcmp(key,"за/acc") || !strcmp(key,"под/acc") ||
                       !strcmp(key,"к/datv") || !strcmp(key,"из/gent") || !strcmp(key,"от/gent") || !strcmp(key,"с/gent");
        if(!role && !direction && strcmp(key,"datv")) {
            if(*c->place.relation || strchr(object,':') ||
               !word(c->place.relation,key) || !word(c->place.object,object))return false;
            continue;
        }
        if(!direction && strcmp(key,"datv") && strcmp(key,"с") && strcmp(key,"ablt"))return false;
        if(*c->participant.role || !word(c->participant.role,key) || *object=='_')return false;
        if(!strcmp(object,"что") || !strcmp(object,"кого") || !strcmp(object,"кому") ||
           !strcmp(object,"кем") || !strcmp(object,"чем")) {
            if(!t->ask || t->target ||
               !((!strcmp(key,"на/acc") && (!strcmp(object,"что") || !strcmp(object,"кого"))) ||
                 (!strcmp(key,"datv") && !strcmp(object,"кому")) ||
                 (!strcmp(key,"с") && !strcmp(object,"кем")) ||
                 (!strcmp(key,"ablt") && !strcmp(object,"чем"))))return false;
            t->target=ROLE;
            if(!strcmp(object,"кого"))strcpy(c->participant.object,object);
        } else if(!field(t,OTHER,object))return false;
    }
    if((t->target==WHERE || t->target==ON_PERSON || t->target==ON_THING) && *c->place.relation)return false;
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
    if(*c->residual && (c->source!=FACT ||
       (strcmp(kind,"p") && strcmp(kind,"r") && strcmp(kind,"h"))))return false;
    if(*c->participant.role && strcmp(kind,"p") && strcmp(kind,"r"))return false;
    if(!strcmp(kind,"p"))a->kind=PROPERTY;
    else if(!strcmp(kind,"m"))a->kind=MEMBER;
    else if(!strcmp(kind,"h"))a->kind=HAS;
    else if(!strcmp(kind,"r"))a->kind=RELATION;
    else if(!strcmp(kind,"s")) {
        /* s speaker verb > embedded atom. The report itself is a separate card. */
        if(t->target || c->source!=FACT || n-i<6 || n-i>7 || strcmp(w[i+2],">"))return false;
        a->kind=SAID;
        if(!field(t,SUBJECT,w[i]) || t->hole[SUBJECT] ||
           !word(a->action,w[i+1]) || !word(c->speaker,a->subject))return false;
        Turn content;
        w[i+2]="+";
        if(!parse_turn(&content,w+i+2,n-i-2) || content.card.source!=FACT ||
           *content.card.place.relation || *content.card.participant.role || dated(content.card.claim.when) || content.card.time!=-1 || content.card.claim.kind>RELATION ||
           content.hole[SUBJECT] || content.hole[VALUE])return false;
        c->premise=content.card.claim;
        return true;
    }
    else if(!strcmp(kind,"b"))a->kind=SUBSET;
    else if(!strcmp(kind,"x"))a->kind=EXCLUDES;
    else return false;
    if((a->kind==EXCLUDES || a->kind==SUBSET) && (a->neg || t->ask))return false;
    if(n-i!=(a->kind==RELATION?3:2))return false;
    if(!field(t,SUBJECT,w[i++]))return false;
    if(!strcmp(a->subject,"кто") || (t->ask && !strcmp(a->subject,"что"))) {
        if(!t->ask || t->target)return false;
        t->target=WHO;
    }
    if(a->kind==RELATION && (!strcmp(w[i],"_") || !word(a->action,w[i++])))return false;
    if(!field(t,VALUE,w[i]))return false;
    keep_number(t);
    /* The object is asked for. Only events and possession have one. */
    if(t->ask && (!strcmp(a->value,"что") || !strcmp(a->value,"кого") ||
                  (a->kind==RELATION && !strncmp(a->action,"cmp/",4) && !strcmp(a->value,"кто")))) {
        if(t->target || (a->kind!=RELATION && a->kind!=HAS))return false;
        t->target=WHAT;
    }
    return true;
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
/* A recipient or a destination can be mentioned again, unlike a
   preposition, a predicate or an ordinary location label. */
static const char *mention(const Card *c,unsigned k) {
    if(k==OTHER)return c->participant.object;
    if(!participant(&c->claim,k))return "";
    return k==SUBJECT?c->claim.subject:c->claim.value;
}
static bool known(const Dialog *d,const Turn *t,Id skip) {
    const Memory *m=&d->e->mem;
    for(unsigned k=0;k<SLOTS_PER_CARD;k++) {
        const char *name=mention(&t->card,k);
        if(!*name)continue;
        for(unsigned j=0;j<k;j++)
            if(!strcmp(name,mention(&t->card,j)) && !compatible(t->tags[k],t->tags[j]))return false;
        for(Id i=1;i<=m->count;i++) {
            if(i==skip)continue;
            const Card *c=memory_get(m,i);
            for(unsigned j=0;j<SLOTS_PER_CARD;j++)
                if(!strcmp(name,mention(c,j)) &&
                   !compatible(t->tags[k],d->tags[i-1][j]))return false;
        }
    }
    return true;
}
/* Combine consistent annotations from different mentions of the same entity. */
static Tag describe(const Dialog *d,const char *name) {
    Tag found={0};
    const Memory *m=&d->e->mem;
    for(Id i=1;i<=m->count;i++) {
        const Card *c=memory_get(m,i);
        for(unsigned j=0;j<SLOTS_PER_CARD;j++)if(!strcmp(name,mention(c,j))) {
            Tag tag=d->tags[i-1][j];
            if(tag.gender)found.gender=tag.gender;
            found.plural|=tag.plural;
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
        const Card *c=memory_get(m,i);
        const Atom *a=&c->claim;
        for(unsigned j=0;j<SLOTS_PER_CARD;j++) {
            /* Untyped gaps can repeat a property value, unlike pronouns. */
            const char *name=(!wanted.gender && !*wanted.group && j==VALUE)
                             ?a->value:mention(c,j);
            if(!*name || !strcmp(name,"~"))continue;
            if(k==OTHER && (!strcmp(name,q->subject) || !strcmp(name,q->value)))continue;
            /* A personal object pronoun is not reflexive. Re-check after
               binding the subject; do not constrain arbitrary value gaps. */
            if(wanted.gender && q->kind==RELATION) {
                const char *other=d->pending.card.participant.object;
                if(k==VALUE && (!strcmp(name,q->subject) || !strcmp(name,other)))continue;
                if(k==SUBJECT && (!strcmp(name,q->value) || !strcmp(name,other)))continue;
            }
            if(wanted.gender && (!strcmp(name,"я") || !strcmp(name,"ты") ||
               !strcmp(name,"мы") || !strcmp(name,"вы")))continue;
            /* A marked possession is not its own owner. */
            if(q->kind==HAS && !strcmp(name,k==SUBJECT?q->value:q->subject))continue;
            if(!wanted.gender && !*wanted.group) {
                if(k!=j)continue;
                if(k==VALUE && (a->kind!=q->kind || strcmp(a->action,q->action)))continue;
                if(k==SUBJECT && (a->kind==SUBSET || a->kind==EXCLUDES))continue;
            } else {
                Tag tag=describe(d,name);
                if(*wanted.group && strcmp(wanted.group,tag.group))continue;
                int forms=tag.gender | (tag.plural?gender("мн"):0);
                if(wanted.gender && !(forms & wanted.gender)) {
                    /* Missing gender is possible, never certain. Without an
                       explicit group, keep the role of an unmarked mention. */
                    if(tag.gender || !(wanted.gender & (gender("м")|gender("ж"))))continue;
                    if(k!=OTHER && k!=j && !*wanted.group)continue;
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
    if(d->trace)fprintf(d->out,"= %s %s\n",k==OTHER?"participant":k?"value":"subject",name);
}
/* Private line protocol: only return cards actually accepted by the C
   parser, after reference resolution. Fields are whitespace-free tokens. */
static void record(Dialog *d,Id id,const Card *c) {
    if(!d->wire)return;
    fprintf(d->out,"\037card\t%u\t%d\t%d\t%u\t%s",id,c->source,c->time,c->ref,c->speaker);
    const Atom *atoms[]={&c->claim,&c->premise};
    for(int i=0;i<2;i++) {
        const Atom *a=atoms[i];
        fprintf(d->out,"\t%d\t%d\t%s\t%s\t%s",a->kind,a->neg,a->subject,a->action,a->value);
    }
    char when[64],premise[64];
    moment_write(when,c->claim.when);
    moment_write(premise,c->premise.when);
    fprintf(d->out,"\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%d\t%d\t%d\t%d\n",
            c->place.relation,c->place.object,when,premise,c->participant.role,
            c->participant.object,c->residual,c->claim.plural_subject,c->claim.plural_value,
            c->premise.plural_subject,c->premise.plural_value);
}
/* Project a field of a proven occurrence. Never join time and place
   across two events. Missing qualifiers in an open question are filters
   left unspecified, not changes to yes/no entailment. */
/* A direction may qualify an event with a direct object or be the
   governed argument of the verb. Always project from the same proof. */
static bool direction_answer(const Card *c,const Atom *goal,Target target,char *answer) {
    const Atom *a=&c->claim;
    if(a->neg!=goal->neg || strcmp(a->subject,goal->subject))return false;
    const Participant *arg=&c->participant;
    if(target==FROM && strstr(arg->role,"/gent") && goal->kind==PROPERTY &&
       a->kind==RELATION && strrchr(a->action,'/')) {
        /* The destination is part of the predicate, the source is
           the second participant. Both belong to this occurrence. */
        const char *sep=strrchr(a->action,'/');
        if((size_t)(sep-a->action)!=strlen(goal->value) ||
           strncmp(a->action,goal->value,strlen(goal->value)))return false;
        snprintf(answer,2*WORD,"%.*s:%s",(int)(strchr(arg->role,'/')-arg->role),arg->role,arg->object);
        return true;
    }
    if(a->kind==RELATION && goal->kind==PROPERTY) {
        const char *sep=strrchr(a->action,'/');
        if(!sep || (size_t)(sep-a->action)!=strlen(goal->value) ||
           strncmp(a->action,goal->value,strlen(goal->value)))return false;
        const char *prep=sep+1;
        if(target==FROM) {
            if(strcmp(prep,"из") && strcmp(prep,"от"))return false;
        } else if(strcmp(prep,"в") && strcmp(prep,"на") && strcmp(prep,"к") &&
                  strcmp(prep,"под") && strcmp(prep,"за"))return false;
        snprintf(answer,2*WORD,"%s:%s",prep,a->value);
        return true;
    }
    if(a->kind!=goal->kind || strcmp(a->action,goal->action) ||
           strcmp(a->value,goal->value))return false;
    const char *sep=strchr(arg->role,'/');
    if(!sep || (target==TO ? (strcmp(sep,"/acc") && strcmp(sep,"/datv")) :
                strcmp(sep,"/gent")))return false;
    snprintf(answer,2*WORD,"%.*s:%s",(int)(sep-arg->role),arg->role,arg->object);
    return true;
}

static void open_answer(Dialog *d,const Turn *t) {
    const Memory *m=&d->e->mem;
    const Card *q=&t->card;
    const Atom *goal=&q->claim;
    Moment want=goal->when;
    bool route=t->target==TO || t->target==FROM;
    bool on=t->target==ON_PERSON || t->target==ON_THING;
    bool linked=t->target==WHEN && goal->kind==RELATION && !goal->neg &&
                !strncmp(goal->action,"event/",6) && !strcmp(goal->value,"это");
    long focus=0;
    if(linked && !number(goal->action+6,1,CARD_CAPACITY,&focus))focus=0;
    char values[CARD_CAPACITY][2*WORD];
    Id ids[CARD_CAPACITY];
    unsigned count=0;
    for(Id id=1;id<=m->count;id++) {
        if(t->occurrence && id!=t->occurrence)continue;
        const Card *c=memory_get(m,id);
        const Atom *a=&c->claim;
        if((c->source!=FACT && c->source!=CONDITION) || c->missing)continue;
        if(a->neg ? !same_description(c->residual,q->residual)
                  : !covers_description(c->residual,q->residual))continue;
        bool passive=(t->target==WHEN || t->target==WHERE) && c->source==FACT &&
                     passive_match(goal,a);
        char *answer=values[count];
        if(route) {
            if(!direction_answer(c,goal,t->target,answer))continue;
        } else if(linked) {
            if(id!=focus || c->source!=FACT || a->neg || strcmp(a->subject,goal->subject) ||
               (a->kind!=PROPERTY && a->kind!=RELATION))continue;
        } else if(!passive && (a->kind!=goal->kind || a->neg!=goal->neg ||
           strcmp(a->action,goal->action) ||
           (t->target!=WHAT && strcmp(a->value,goal->value)) ||
           (t->target!=WHO && strcmp(a->subject,goal->subject))))continue;
        if(t->target==ROLE) {
            if(c->source!=FACT || !*c->participant.object || !strcmp(c->participant.object,"~") ||
               strcmp(c->participant.role,q->participant.role))continue;
        } else if(*q->participant.role) {
            if(!same_participant(&q->participant,&c->participant))continue;
        } else if(a->neg && *c->participant.role)continue;
        Moment at=a->when;
        if((want.date && want.date!=at.date) || (want.part && want.part!=at.part) ||
           !clock_matches(want,at) ||
           (*q->place.relation && !same_place(&q->place,&c->place)))continue;
        if(route) {
            /* The projected endpoint was filled during matching. */
        } else if(t->target==COUNT) {
            if(a->neg || c->source!=FACT || a->kind!=RELATION ||
               strncmp(c->residual,"count=",6))continue;
            size_t n=strcspn(c->residual+6,",");
            if(!n || n>=WORD)continue;
            memcpy(answer,c->residual+6,n);
            answer[n]=0;
        } else if(t->target==ROLE) {
            strcpy(answer,c->participant.object);
        } else if(t->target==WHO) {
            if(!*a->subject || !strcmp(a->subject,"~"))continue;
            strcpy(answer,a->subject);
        } else if(t->target==WHAT) {
            if(!*a->value || !strcmp(a->value,"~"))continue;
            strcpy(answer,a->value);
        } else if(t->target==WHERE || on) {
            if(on && strcmp(c->place.relation,"на"))continue;
            if(!*c->place.relation || !*c->place.object)continue;
            snprintf(answer,2*WORD,"%s:%s",c->place.relation,c->place.object);
        } else {
            if(t->target==CLOCK && !at.minute && !at.hour12)continue;
            if(!dated(at) || same_moment(want,at))continue;
            moment_write(answer,at);
        }
        unsigned i=0;
        while(i<count && (strcmp(answer,values[i]) ||
              (d->wire && !same_description(c->residual,memory_get(m,ids[i])->residual))))i++;
        if(i<count)continue;
        Card bound={.claim=*a,.place=c->place,.participant=c->participant,.time=-1};
        strcpy(bound.residual,c->residual);
        Result r=engine_ask_card(d->e,bound);
        if(r.answer!=1 || r.limited)continue;
        if(*c->participant.role && !a->neg) {
            /* A denial of the entire event also contests a more specific
               answer such as its recipient. Never drop a negative argument. */
            Card general=bound;
            general.participant=(Participant){0};
            *general.residual=0;
            Result check=engine_ask_card(d->e,general);
            if(check.answer!=1 || check.limited)continue;
        }
        if(passive) {
            *bound.residual=0;
            bound.claim=*goal;
            bound.claim.when=at;
            r=engine_ask_card(d->e,bound);
            if(r.answer!=1 || r.limited)continue;
        }
        /* A projected value may come from a rule. Preserve the actual
           witnesses, including premises, for each value separately. */
        if(d->wire && m->document) {
            fprintf(d->out,"\037support\t%u",id);
            for(unsigned j=0;j<r.proof.n;j++)fprintf(d->out,"\t%u",r.proof.ids[j]);
            fputc('\n',d->out);
        }
        ids[count++]=id;
    }
    if(!count) { fputs("неизвестно\n",d->out);return; }
    if(d->wire) {
        static const char *keys[]={[WHERE]="где",[WHEN]="когда",[CLOCK]="во-сколько",[COUNT]="сколько",[TO]="куда",
            [FROM]="откуда",[ON_PERSON]="на-ком",[ON_THING]="на-чём"};
        const char *key=keys[t->target];
        if(t->target==ROLE)key=!strcmp(q->participant.object,"кого")?"на/anim":q->participant.role;
        if(t->target==WHO)key=!strcmp(goal->subject,"что")?"что/nom":
            goal->kind==HAS?"у-кого":"кто";
        if(t->target==WHAT)key=goal->kind==HAS?"что":
            !strcmp(goal->value,"кого")?"кого":"что/acc";
        /* An inverse comparison moves a nominative question to the right. */
        if(t->target==WHAT && !strncmp(goal->action,"cmp/",4)) {
            if(!strcmp(goal->value,"кто"))key="кто/value";
            if(!strcmp(goal->value,"что"))key="что/value";
        }
        fprintf(d->out,"\037answers\t%s\t",key);
    }
    for(unsigned i=0;i<count;i++) {
        if(d->wire) {
            const Atom *witness=&memory_get(m,ids[i])->claim;
            bool plural=(t->target==WHAT && witness->plural_value) ||
                        (t->target==WHO && !strcmp(goal->subject,"что") && witness->plural_subject);
            fprintf(d->out,"%u\t%s%s%s",ids[i],values[i],plural?":мн":"",i+1<count?"\t":"");
        }
        else fprintf(d->out,"%s%s",i?", ":"",values[i]);
    }
    fputc('\n',d->out);
    if(d->trace)for(unsigned i=0;i<count;i++) {
        const Card *c=memory_get(m,ids[i]);
        Card bound={.claim=c->claim,.place=c->place,.participant=c->participant,.time=-1};
        Path proof=engine_ask_card(d->e,bound).proof;
        fputs("Основание",d->out);
        for(unsigned j=0;j<proof.n;j++)fprintf(d->out," #%u",proof.ids[j]);
        fputc('\n',d->out);
    }
}
/* A dated observation can qualify an answer in dialog, never a premise.
   Unknown order (including conflicting observations on the same day)
   does not establish that a result still holds. */
static bool later(Moment a,Moment b) {
    if(!a.date || !b.date)return false;
    if(a.date!=b.date)return a.date>b.date;
    if(a.minute && b.minute)return a.minute>b.minute;
    /* Night straddles midnight. */
    return a.part && b.part && a.part<4 && b.part<4 && a.part>b.part;
}

static bool dated_result(Dialog *d,const Turn *t,Result r) {
    const Atom *goal=&t->card.claim;
    if(!d->wire || !t->asof || goal->kind!=PROPERTY || goal->neg ||
       strncmp(goal->value,"pass/",5) || dated(goal->when) || *t->card.place.relation ||
       *t->card.participant.role ||
       r.limited || r.answer<0 || r.counter.n)return false;
    const Properties *p=&d->e->properties;
    const char *action=goal->value+5;
    unsigned first=0;
    while(first<p->nresults && strcmp(p->results[first].action,action))first++;
    if(first==p->nresults)return false;

    const Memory *m=&d->e->mem;
    Id best=0;
    Moment at={0};
    for(Id i=1;i<=m->count;i++) {
        const Card *c=memory_get(m,i);
        const Atom *a=&c->claim;
        if(c->source!=FACT || c->missing || a->neg || !a->when.date ||
           a->when.date>t->asof || (best && !later(a->when,at)))continue;
        if(!passive_match(goal,a) && !(a->kind==PROPERTY &&
           !strcmp(a->subject,goal->subject) && !strcmp(a->value,goal->value)))continue;
        /* Check the precise occurrence, including contradictions and place. */
        Card q=t->card;
        q.claim.when=a->when;
        q.place=c->place;
        q.participant=c->participant;
        Result proof=engine_ask_card(d->e,q);
        if(proof.limited || proof.answer!=1)continue;
        best=i;
        at=a->when;
    }
    if(!best && !r.answer)return false;
    for(Id i=1;i<=m->count;i++) {
        const Card *c=memory_get(m,i);
        const Atom *a=&c->claim;
        if(c->source!=FACT || c->missing || a->when.date>t->asof || later(at,a->when))continue;
        const char *key;
        if(a->kind==RELATION && !strcmp(a->value,goal->subject)) {
            key=a->action;
        } else if(a->kind==PROPERTY && !strcmp(a->subject,goal->subject)) {
            key=!strncmp(a->value,"pass/",5)?a->value+5:a->value;
        } else continue;
        bool cancel=a->neg && !strcmp(key,action);
        for(unsigned j=first;!a->neg && j<p->nresults;j++)
            if(!strcmp(action,p->results[j].action) && !strcmp(key,p->results[j].cancel))
                cancel=true;
        if(cancel) {
            fputs("неизвестно\n",d->out);
            return true;
        }
    }
    if(!best || r.answer)return false;
    char when[64];
    moment_write(when,at);
    fprintf(d->out,"\037answers\tasof\t%u\t%s\n",best,when);
    if(d->trace)fprintf(d->out,"Основание #%u\n",best);
    return true;
}

static void finish(Dialog *d,Turn t,Id edit) {
    keep_number(&t);
    Memory *m=&d->e->mem;
    if(t.card.claim.kind==SAID) {
        word(t.card.speaker,t.card.claim.subject);
        t.card.ref=0;
        const Card *prior=memory_get(m,edit?edit-1:m->count);
        if(!t.ask && prior && prior->source==REPORT && prior->time==t.card.time && same_moment(prior->claim.when,t.card.claim.when) &&
               same_context(prior,&t.card) &&
           !strcmp(prior->speaker,t.card.speaker) && same_atom(prior->claim,t.card.premise))
            t.card.ref=edit?edit-1:m->count;
    }
    if(!known(d,&t,edit)) { fputs("Ошибка: несовместимые метки\n",d->out);return; }
    if(t.target) {
        open_answer(d,&t);
    } else if(t.ask) {
        Result r=engine_ask_card(d->e,t.card);
        if(*t.card.residual || !dated_result(d,&t,r)) {
            fprintf(d->out,"%s\n",label(r.answer));
            if(d->wire && (r.counter.n || r.limited))
                fputs(r.limited?"\037limit\n":"\037conflict\n",d->out);
            if(d->wire && r.answer && !r.limited) {
                Path *path=&r.proof;
                fputs("\037proof",d->out);
                for(unsigned i=0;i<path->n;i++)fprintf(d->out,"\t%u",path->ids[i]);
                fputc('\n',d->out);
            }
            explain_rules(d->out,d->e,t.card,r,d->trace);
        }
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
    record(d,d->last_id,&t.card);
}
static void resolve(Dialog *d) {
    Turn *t=&d->pending;
    d->waiting=false;
    for(unsigned k=0;k<SLOTS_PER_CARD;k++)if(t->hole[k]) {
        Candidates choices=find(d,k);
        if(!choices.n) {
            d->has_last=false;
            fputs("неизвестно\n",d->out);
            return;
        }
        if(choices.n>1 || choices.confirm) {
            /* Avoid a needless prompt if another slot has no candidate. */
            for(unsigned j=k+1;j<SLOTS_PER_CARD;j++)if(t->hole[j] && !find(d,j).n) {
                d->has_last=false;
                fputs("неизвестно\n",d->out);
                return;
            }
            d->waiting=true;
            d->slot=k;
            prompt(d,choices);
            return;
        }
        bind_slot(d,k,choices.names[0]);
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
    bool place=*t.card.place.object && !strcmp(t.card.place.object,old);
    bool other=*t.card.participant.object && !strcmp(t.card.participant.object,old);
    if(subject+value+action+place+other!=1 || (t.target==WHO && subject))return false;
    if(other) {
        if(!field(&t,OTHER,replacement) || t.hole[OTHER])return false;
    } else if(place) {
        if(!strcmp(replacement,"_") || strchr(replacement,':') ||
           !word(t.card.place.object,replacement))return false;
    } else if(action) {
        if(!strcmp(replacement,"_") || !word(t.card.claim.action,replacement))return false;
    } else {
        unsigned k=subject?SUBJECT:VALUE;
        if(!field(&t,k,replacement) || t.hole[k])return false;
    }
    finish(d,t,id);
    return true;
}
/* + if p A x & p B y > p C z   (all conditions are required) */
typedef struct { Atom atoms[CONDITIONS+1]; unsigned count; } Rule;
static bool parse_rule(Rule *r,char **w,int n) {
    unsigned count=0,cut=0;
    int start=2;
    for(int i=2;i<=n;i++) {
        if(i<n && strcmp(w[i],"&") && strcmp(w[i],">"))continue;
        int len=i-start;
        if(len<3 || len>5 || count>CONDITIONS)return false;
        char *part[6]={"+"};
        for(int j=0;j<len;j++)part[j+1]=w[start+j];
        Turn t;
        if(!parse_turn(&t,part,len+1) || t.card.source!=FACT || *t.card.place.relation || *t.card.participant.role || t.card.time!=-1 ||
           t.hole[SUBJECT] || t.hole[VALUE] || t.card.claim.kind>RELATION)return false;
        r->atoms[count++]=t.card.claim;
        if(i<n && !strcmp(w[i],">")) {
            if(cut)return false;
            cut=count;
        }
        start=i+1;
    }
    if(!cut || cut!=count-1)return false;
    r->count=cut;
    return true;
}
/* A question about an implication does not assert any of its premises.
   Compare whole conjunctions, including polarity, in either sibling order. */
static bool same_conditions(const Memory *m,const Card *c,const Rule *r) {
    bool used[CONDITIONS]={false};
    Atom part=c->premise;
    Id ref=c->ref;
    for(unsigned k=0;k<r->count;k++) {
        unsigned i=0;
        while(i<r->count && (used[i] || !same_atom(r->atoms[i],part)))i++;
        if(i==r->count)return false;
        used[i]=true;
        if(!ref)return k+1==r->count;
        const Card *next=memory_get(m,ref);
        if(!next || next->source!=AND_PART || next->missing)return false;
        part=next->claim;
        ref=next->ref;
    }
    return false;
}

static void ask_rule(Dialog *d,const Rule *r) {
    const Memory *m=&d->e->mem;
    Card query={.source=CONDITION,.premise=r->atoms[0],.claim=r->atoms[r->count],.time=-1};
    Id yes=0,no=0;
    for(Id id=1;id<=m->count;id++) {
        const Card *c=memory_get(m,id);
        if(c->source!=CONDITION || c->missing || c->time!=-1 || *c->place.relation || *c->participant.role ||
           !same_key(c->claim,query.claim) || !same_conditions(m,c,r))continue;
        if(c->claim.neg==query.claim.neg)yes=id;
        else no=id;
    }
    fputs((!yes)==(!no)?"неизвестно\n":yes?"да\n":"нет\n",d->out);
    if(d->wire && yes && no)fputs("\037conflict\n",d->out);
    else if(d->wire && (yes || no))fprintf(d->out,"\037proof\t%u\n",yes?yes:no);
    record(d,0,&query);
}

static bool handle_rule(Dialog *d,char **w,int n) {
    Rule r;
    if(!parse_rule(&r,w,n))return false;
    if(!strcmp(*w,"?")) {
        ask_rule(d,&r);
        return true;
    }
    Memory *m=&d->e->mem;
    Id id=memory_add_rule(m,r.atoms,r.count,r.atoms[r.count]);
    if(!id) { fputs("Память заполнена\n",d->out);return true; }
    memset(d->tags[id-r.count],0,r.count*sizeof d->tags[0]);
    fprintf(d->out,"#%u\n",id);
    d->has_last=false;
    record(d,id,memory_get(m,id));
    return true;
}
/* Parse only. A preview must not ask a question, change memory or bind slots. */
static bool valid_draft(char **w,int n) {
    if(!n || n>=WORDS || (strcmp(*w,"+") && strcmp(*w,"?")))return false;
    if(n>1 && !strcmp(w[1],"if")) {
        Rule r;
        return parse_rule(&r,w,n);
    }
    Turn t;
    return parse_turn(&t,w,n);
}
static void trim_end(char *s,char mark) {
    size_t n=strlen(s);
    if(n && s[n-1]==mark)s[n-1]=0;
}
/* A natural polar question with one ambiguous reference can sometimes
   be answered "unknown" without binding any name. Never rank candidates by
   their proofs or discard the prompt for a statement, edit or open query. */
static bool no_evidence(Dialog *d) {
    Turn t=d->pending;
    if(!d->waiting || !t.ask || t.target!=POLAR || t.asof)return false;
    Candidates c=find(d,d->slot);
    if(c.n<2 || c.confirm)return false;
    for(unsigned k=0;k<SLOTS_PER_CARD;k++)if(k!=d->slot && t.hole[k])return false;
    for(unsigned i=0;i<c.n;i++) {
        word(slot(&t,d->slot),c.names[i]);
        Result r=engine_ask_card(d->e,t.card);
        if(r.limited || r.answer || r.proof.n || r.counter.n)return false;
    }
    return true;
}
static bool command(Dialog *d,char **w,int n) {
    if(d->wire && !d->waiting && n==1 && !strcmp(*w,"/document")) {
        d->e->mem.document=true;
        fprintf(d->out,"%u %u\n",d->e->mem.count,CARD_CAPACITY);
        return true;
    }
    if(n==1 && !strcmp(*w,"/reset")) {
        memory_clear(&d->e->mem);
        d->has_last=d->waiting=false;
        return true;
    }
    if(n==1 && !strcmp(*w,"/cancel")) {
        d->waiting=false;
        return true;
    }
    if(d->wire && n==2 && !strcmp(*w,"/actors") && pronoun(w[1])) {
        /* Ask the existing reference index for compatible subjects.
           No hypothesis is tried against the reasoner. */
        Turn saved=d->pending;
        d->pending=(Turn){.card.claim.kind=RELATION};
        d->pending.tags[SUBJECT].gender=pronoun(w[1]);
        Candidates names=find(d,SUBJECT);
        d->pending=saved;
        for(unsigned i=0;i<names.n;i++) {
            Tag tag=describe(d,names.names[i]);
            fprintf(d->out,"%s\t%d\t%s\n",names.names[i],tag.gender,tag.group);
        }
        return true;
    }
    if(d->wire && n==1 && !strcmp(*w,"/unproven")) {
        fputs(no_evidence(d)?"EMPTY\n":"ASK\n",d->out);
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
            if(!number(w[1]+1,1,CARD_CAPACITY,&id) || d->waiting)return false;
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
    if(d->wire && n==3 && !strcmp(*w,"/role")) {
        if(!number(w[1],0,CARD_CAPACITY,&id))return false;
        const Card *c=memory_get(&d->e->mem,(Id)id);
        if(!c || c->source!=FACT || c->claim.neg || strcmp(c->participant.role,w[2])) {
            fputs("неизвестно\n",d->out);
        } else {
            Turn t={.card=*c,.ask=true,.target=ROLE,.occurrence=(Id)id};
            open_answer(d,&t);
        }
        return true;
    }
    if(old)return correct(d,(Id)id,old,name);
    if(strcmp(*w,"+") && strcmp(*w,"?"))return false;
    if(n>2 && !strcmp(w[1],"if"))return handle_rule(d,w,n);
    Turn t;
    if(!parse_turn(&t,w,n))return false;
    d->pending=t;
    resolve(d);
    return true;
}
int dialog_run(Engine *engine,FILE *in,FILE *out,bool trace,bool wire) {
    Dialog d={.e=engine,.out=out,.trace=trace,.wire=wire};
    /* A multi-card utterance must either enter memory in full or not at all. */
    Dialog *saved=NULL;
    Engine *snapshot=NULL;
    memory_clear(&engine->mem);
    char line[2048+sizeof("/check ")];
    while(fgets(line,sizeof line,in)) {
        if(!strchr(line,'\n') && !feof(in)) {
            int ch;
            while((ch=fgetc(in))!='\n' && ch!=EOF) {}
            fputs("Ошибка: длинная строка\n",out);
        } else {
            bool preview=wire && !strncmp(line,"/check ",7);
            char *input=line+(preview?7:0);
            char *w[WORDS];
            int n=0;
            if(strlen(input)>=2048)n=WORDS;
            for(char *s=strtok(input," \t\r\n");s && n<WORDS;s=strtok(NULL," \t\r\n"))
                w[n++]=s;
            if(preview) {
                fputs(valid_draft(w,n)?"OK\n":"INVALID\n",out);
            } else if(!wire && d.waiting && (!n || (n==1 && (!strcmp(*w,"нет") || !strcmp(*w,"Нет"))))) {
                d.waiting=false;
            } else if(!n)continue;
            else if(n==1 && !strcmp(*w,"/quit"))break;
            else if(wire && n==1 && !strcmp(*w,"/begin") && !saved && !d.waiting) {
                saved=malloc(sizeof *saved);
                snapshot=malloc(sizeof *snapshot);
                if(!saved || !snapshot) { free(saved); free(snapshot); return 2; }
                *saved=d;
                *snapshot=*engine;
            } else if(wire && n==1 && saved &&
                      (!strcmp(*w,"/rollback") || !strcmp(*w,"/commit"))) {
                if(!strcmp(*w,"/rollback")) { *engine=*snapshot; d=*saved; }
                free(saved); free(snapshot);
                saved=NULL; snapshot=NULL;
            } else if(n==WORDS || !command(&d,w,n))fputs("Ошибка: проверьте реплику\n",out);
        }
        if(trace)fputc('\n',out);
        if(wire)fprintf(out,"\037end\t%d\n",d.waiting);
        if(fflush(out))break;
    }
    if(snapshot)*engine=*snapshot;
    free(saved); free(snapshot);
    return ferror(in) || ferror(out)?2:0;
}
