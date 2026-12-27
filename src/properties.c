#include "properties.h"

unsigned relation_flags(const Properties *properties,const char *name) {
    if(!properties)return 0;
    /* A qualified relation shares the ordering laws of its base. Equality
       of edges still requires the entire key (including the event verb). */
    const char *sep=strchr(name,'/');
    unsigned inherited=0;
    for(unsigned i=0;i<properties->nrelations;i++) {
        const RelationProperty *r=&properties->relations[i];
        if(!strcmp(r->name,name))return r->flags;
        if(sep && sep[1] && strlen(r->name)==(size_t)(sep-name) &&
           !strncmp(name,r->name,(size_t)(sep-name)))
            inherited=r->flags & (TRANSITIVE|ASYMMETRIC);
    }
    return inherited;
}

bool composes(const Compositions *rules,const char *first,const char *second) {
    for(unsigned i=0;i<rules->count;i++) {
        const Composition *c=&rules->items[i];
        if(!strcmp(first,c->first) && !strcmp(second,c->second)) return true;
    }
    return false;
}

bool relation_known(const Properties *p,const char *name) {
    if(!p) return false;
    if(relation_flags(p,name)) return true;
    for(unsigned i=0;i<p->compositions.count;i++) {
        const Composition *c=&p->compositions.items[i];
        if(!strcmp(c->first,name) || !strcmp(c->second,name)) return true;
    }
    return false;
}

const NumberProperty *number_find(const Numbers *numbers,const char *action) {
    for(unsigned i=0;i<numbers->count;i++)
        if(!strcmp(numbers->items[i].action,action)) return &numbers->items[i];
    return NULL;
}

static bool read_number(Properties *p,const char *ws) {
    char *name=strtok(NULL,ws);
    char *quantity=strtok(NULL,ws);
    char *op=strtok(NULL,ws);
    if(!op || strtok(NULL,ws) || strlen(name)>=WORD || strlen(quantity)>=WORD ||
       p->numbers.count==LIMIT || relation_known(p,name) || number_find(&p->numbers,name))
        return false;
    static const char *const ops[]={"=","<","<=",">",">="};
    unsigned k=0;
    while(k<NUM_NE && strcmp(op,ops[k])) k++;
    if(k==NUM_NE) return false;
    NumberProperty *item=&p->numbers.items[p->numbers.count++];
    strcpy(item->action,name);
    strcpy(item->quantity,quantity);
    item->op=(Comparison)k;
    return true;
}

static bool read_relation(Properties *p,const char *ws) {
    char *name=strtok(NULL,ws);
    if(!name || strlen(name)>=WORD || p->nrelations==LIMIT || relation_flags(p,name) ||
       number_find(&p->numbers,name))
        return false;
    unsigned flags=0;
    for(char *s=strtok(NULL,ws);s;s=strtok(NULL,ws)) {
        unsigned flag=!strcmp(s,"transitive") ? TRANSITIVE :
                      !strcmp(s,"asymmetric") ? ASYMMETRIC :
                      !strcmp(s,"functional") ? FUNCTIONAL : 0;
        if(!flag || (flags & flag)) return false;
        flags|=flag;
    }
    if(!flags) return false;
    RelationProperty *r=&p->relations[p->nrelations++];
    strcpy(r->name,name);
    r->flags=flags;
    return true;
}

static bool read_composition(Properties *p,const char *ws) {
    char *first=strtok(NULL,ws);
    char *second=strtok(NULL,ws);
    Compositions *rules=&p->compositions;
    if(!second || strtok(NULL,ws) || strlen(first)>=WORD || strlen(second)>=WORD ||
       rules->count==LIMIT || number_find(&p->numbers,first) ||
       number_find(&p->numbers,second) || composes(rules,first,second)) return false;
    Composition *c=&rules->items[rules->count++];
    strcpy(c->first,first);
    strcpy(c->second,second);
    return true;
}

bool properties_read(Properties *out, FILE *file) {
    static const char *const kinds[]={"PROPERTY","MEMBER","HAS","RELATION","SAID"};
    Properties parsed={0};
    char line[512];
    while(fgets(line,sizeof line,file)) {
        if(!strchr(line,'\n') && !feof(file)) return false;
        line[strcspn(line,"#")]=0;
        const char *ws=" \t\r\n";
        char *type=strtok(line,ws);
        if(!type) continue;
        if(!strcmp(type,"result_until")) {
            char *action=strtok(NULL,ws),*cancel=strtok(NULL,ws);
            if(!action || !cancel || strtok(NULL,ws) || strlen(action)>=WORD ||
               strlen(cancel)>=WORD || !strcmp(action,cancel) || parsed.nresults==LIMIT)return false;
            for(unsigned i=0;i<parsed.nresults;i++)
                if(!strcmp(action,parsed.results[i].action) &&
                   !strcmp(cancel,parsed.results[i].cancel))return false;
            ResultUntil *rule=&parsed.results[parsed.nresults++];
            strcpy(rule->action,action);
            strcpy(rule->cancel,cancel);
            continue;
        }
        if(!strcmp(type,"clock_order")) {
            char *before=strtok(NULL,ws),*after=strtok(NULL,ws);
            if(*parsed.clock.before || !before || !after || strtok(NULL,ws) ||
               strlen(before)>=WORD || strlen(after)>=WORD || !strcmp(before,after))return false;
            strcpy(parsed.clock.before,before);
            strcpy(parsed.clock.after,after);
            continue;
        }
        if(!strcmp(type,"composition")) {
            if(!read_composition(&parsed,ws)) return false;
            continue;
        }
        if(!strcmp(type,"number")) {
            if(!read_number(&parsed,ws)) return false;
            continue;
        }
        if(!strcmp(type,"relation")) {
            if(!read_relation(&parsed,ws)) return false;
            continue;
        }
        char *kind=strtok(NULL,ws);
        char *name=strtok(NULL,ws);
        char *mode=strtok(NULL,ws);
        if(strcmp(type,"state") || !kind || !name || !mode || strtok(NULL,ws) ||
           strlen(name)>=WORD || parsed.count==LIMIT) return false;
        unsigned k=0;
        while(k<=SAID && strcmp(kind,kinds[k])) k++;
        if(k>SAID || (strcmp(mode,"stable") && strcmp(mode,"volatile"))) return false;
        for(unsigned i=0;i<parsed.count;i++)
            if(parsed.states[i].kind==k && !strcmp(parsed.states[i].name,name)) return false;
        StateProperty *s=&parsed.states[parsed.count++];
        s->kind=(Kind)k;
        strcpy(s->name,name);
        s->stable=!strcmp(mode,"stable");
    }
    if(ferror(file)) return false;
    *out=parsed;
    return true;
}

bool state_stable(const Properties *properties,const Atom *a) {
    if(!properties) return false;
    const char *name=a->kind==RELATION || a->kind==SAID ? a->action : a->value;
    for(unsigned i=0;i<properties->count;i++) {
        const StateProperty *s=&properties->states[i];
        if(s->kind==a->kind && !strcmp(s->name,name)) return s->stable;
    }
    return false;
}
