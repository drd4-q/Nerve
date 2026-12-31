#include "reasoner.h"
#include "evolve.h"
#include "numbers.h"
#include <stdlib.h>
/* A future trigger is a one-way obligation. Only an unqualified
   completion can discharge it. Never infer the past by contraposition. */
static const char *predicate(const Atom *a) {
    return a->kind==RELATION?a->action:a->kind==PROPERTY?a->value:"";
}
static bool prospective(const Atom *a) {
    const char *key=predicate(a);
    return !strncmp(key,"upon/",5) || !strncmp(key,"when/",5) || !strncmp(key,"fut/",4);
}
Atom premise_goal(Atom a) {
    if(!a.neg && !strncmp(predicate(&a),"upon/",5)) {
        char *key=a.kind==RELATION?a.action:a.value;
        memmove(key,key+5,strlen(key+5)+1);
    }
    return a;
}

/* Backward chaining. Each edge reduces a goal to one necessary proof obligation. */
static bool reduce_goal(Atom g,const Card *c,bool joint,Atom *out) {
    Atom a=c->claim;
    if(c->source==CONDITION) {
        if(same_atom(g,a)) { *out=c->premise; return true; }
        /* not(A and B) does not say which one is false: no contraposition. */
        if(joint) return false;
        Atom p=c->premise;
        p.neg=!p.neg;
        if(!same_atom(g,p)) return false;
        a.neg=!a.neg;
        *out=a;
        return true;
    }
    if(g.kind!=MEMBER) return false;
    *out=g;
    if(a.kind==SUBSET) {
        if(strcmp(g.value,g.neg?a.subject:a.value)) return false;
        strcpy(out->value,g.neg?a.value:a.subject);
        return true;
    }
    if(a.kind!=EXCLUDES || !g.neg) return false;
    out->neg=false;
    if(!strcmp(g.value,a.subject)) strcpy(out->value,a.value);
    else if(!strcmp(g.value,a.value)) strcpy(out->value,a.subject);
    else return false;
    return true;
}
/* Use only undisputed positive assignments in derived proofs. */
static bool disputed(const Memory *m,const Facts *f,Id id,FactScope scope) {
    const Atom *a=&memory_get(m,id)->claim;
    for(Id j=facts_first(f,a);j;j=f->next[j]) {
        const Atom *b=&memory_get(m,j)->claim;
        if(b->neg && same_key(*a,*b) && facts_in_scope(f,m,j,scope)) return true;
    }
    if(!(f->relation[id]&FUNCTIONAL)) return false;
    for(Id j=1;j<=m->count;j++) {
        const Atom *b=&memory_get(m,j)->claim;
        if(!b->neg && b->kind==RELATION && !strcmp(a->subject,b->subject) &&
           !strcmp(a->action,b->action) && strcmp(a->value,b->value) &&
           facts_in_scope(f,m,j,scope)) return true;
    }
    return false;
}

/* A personal description can refer to a named individual only if a
   single explicit, unqualified identification survives in memory. */
static bool personal_role(const char *name) {
    const char *possessives[]={"мой/","моя/","моё/","мое/","твой/","твоя/","твоё/","твое/",
                               "наш/","наша/","наше/","ваш/","ваша/","ваше/"};
    for(size_t i=0;i<sizeof possessives/sizeof *possessives;i++)
        if(!strncmp(name,possessives[i],strlen(possessives[i])))return true;
    return false;
}
static bool identity(const Card *c) {
    return c->source==FACT && !c->missing && c->claim.kind==MEMBER &&
           !dated(c->claim.when) && c->time<0 && !*c->place.relation &&
           !*c->participant.role && !*c->residual && personal_role(c->claim.value);
}
static Path by_description(const Memory *m,const Facts *f,Atom goal,FactScope scope) {
    Path none={0};
    if(goal.neg || (goal.kind!=MEMBER && goal.kind!=PROPERTY && goal.kind!=RELATION) ||
       (goal.kind==MEMBER && personal_role(goal.value)))return none;
    for(Id i=1;i<=m->count;i++) {
        const Card *link=memory_get(m,i);
        const Atom *a=&link->claim;
        if(!identity(link) || a->neg || strchr(a->subject,'/'))continue;
        const char *other=!strcmp(goal.subject,a->value)?a->subject:
                          !strcmp(goal.subject,a->subject)?a->value:NULL;
        if(!other)continue;
        bool unique=true;
        for(Id k=1;k<=m->count;k++) {
            const Card *c=memory_get(m,k);
            if(identity(c) && !strcmp(c->claim.value,a->value) &&
               (c->claim.neg || strcmp(c->claim.subject,a->subject))) {
                unique=false;
                break;
            }
        }
        if(!unique)continue;
        Atom alt=goal;
        strcpy(alt.subject,other);
        for(Id j=facts_first(f,&alt);j;j=f->next[j]) {
            const Card *fact=memory_get(m,j);
            if(j!=i && same_atom(fact->claim,alt) && facts_in_scope(f,m,j,scope)
               && !disputed(m,f,j,scope))
                return (Path){.n=2,.ids={i,j}};
        }
    }
    return none;
}

static bool functional_conflict(const Memory *m,const Facts *f,const Atom *goal,FactScope scope) {
    if(goal->kind!=RELATION) return false;
    for(Id i=1;i<=m->count;i++) {
        if(!(f->relation[i]&FUNCTIONAL)) continue;
        const Atom *a=&memory_get(m,i)->claim;
        if(!a->neg && !strcmp(a->subject,goal->subject) && !strcmp(a->action,goal->action)
           && facts_in_scope(f,m,i,scope)) return disputed(m,f,i,scope);
    }
    return false;
}

/* Only a positive occurrence can witness a broader interval. A single
   negative observation does not say the event never occurred that day.
   Don't widen edges when building paths, intervals or functional bounds. */
static bool occurrence(const Memory *m,const Facts *f,Id id,Atom goal,FactScope scope) {
    const Atom *a=&memory_get(m,id)->claim;
    Moment t=a->when, query=goal.when;
    if(goal.neg || !dated(query) || t.date!=query.date || query.minute || !clock_matches(query,t) ||
       (query.part && query.part!=t.part) || same_moment(t,query) ||
       (goal.kind!=PROPERTY && goal.kind!=RELATION) || f->relation[id])return false;
    scope.when=goal.when=t;
    return same_atom(*a,goal) && facts_in_scope(f,m,id,scope) && !disputed(m,f,id,scope);
}

bool passive_match(const Atom *goal,const Atom *active) {
    return goal->kind==PROPERTY && !goal->neg && !strncmp(goal->value,"pass/",5) &&
           active->kind==RELATION && !active->neg && !strcmp(active->value,goal->subject) &&
           !strcmp(active->action,goal->value+5);
}

/* Drop a target or the agent only for an actual positive occurrence.
   Keep its time, ordinary location and evidence checks intact. */
static Path projection(const Memory *m,const Facts *f,Atom goal,FactScope scope) {
    Path none={0};
    if(goal.neg || (goal.kind!=RELATION && goal.kind!=PROPERTY))return none;
    for(Id id=1;id<=m->count;id++) {
        const Card *c=memory_get(m,id);
        Atom a=c->claim;
        if((a.kind!=RELATION && a.kind!=PROPERTY) || a.neg || c->source!=FACT)continue;
        FactScope local=scope;
        bool drop=!*scope.participant->role && *c->participant.role;
        if(drop)local.participant=&c->participant;
        Atom full=a;
        full.when=goal.when;
        if(!passive_match(&goal,&a) && !(drop && same_key(goal,full)))continue;
        if((facts_in_scope(f,m,id,local) && !disputed(m,f,id,local)) ||
           occurrence(m,f,id,full,local))
            return (Path){.n=1,.ids={id}};
    }
    return none;
}

/* Compare two explicitly clocked, unique events, never a forecast, a
   reported event, a different action, or one of several possible runs. */
static Path clock_order(const Memory *m,const Facts *f,const Atom *g,FactScope scope) {
    Path none={0};
    if(g->kind!=RELATION || !*f->clock.before || !strcmp(g->subject,g->value))return none;
    const char *sep=strrchr(g->action,'/');
    if(!sep || !sep[1])return none;
    size_t n=(size_t)(sep-g->action);
    bool before=n==strlen(f->clock.before) && !strncmp(g->action,f->clock.before,n);
    if(!before && (n!=strlen(f->clock.after) || strncmp(g->action,f->clock.after,n)))return none;
    Id ids[2]={0};
    Moment times[2]={{0}};
    for(Id i=1;i<=m->count;i++) {
        const Card *c=memory_get(m,i);
        const Atom *a=&c->claim;
        if(c->source!=FACT || c->missing || a->kind!=PROPERTY || strcmp(a->value,sep+1) ||
           !same_place(&c->place,scope.place) ||
           !same_participant(&c->participant,scope.participant))continue;
        unsigned k=!strcmp(a->subject,g->subject)?0:!strcmp(a->subject,g->value)?1:2;
        Moment t=a->when;
        if(k==2 || (scope.when.date && scope.when.date!=t.date) ||
           (scope.when.part && scope.when.part!=t.part) ||
           !clock_matches(scope.when,t))continue;
        if(a->neg || !t.minute || (ids[k] && !same_moment(t,times[k])))return none;
        ids[k]=i;
        times[k]=t;
    }
    if(!ids[0] || !ids[1] || times[0].date!=times[1].date)return none;
    bool holds=before ? times[0].minute<times[1].minute : times[0].minute>times[1].minute;
    if(holds==g->neg)return none;
    return (Path){.n=2,.ids={ids[0],ids[1]}};
}

/* A path starts with the requested action. Further steps must preserve that
   action by transitivity or by an explicitly ordered composition. */
static Path relation_path(const Memory *m,const Facts *f,const Atom *goal,
                          FactScope scope,unsigned budget,bool *limited) {
    /* For explicitly declared spatial predicates the place is the endpoint.
       Ordinary relations instead require identical places along the path. */
    bool spatial=goal->kind==PROPERTY;
    const char *value=spatial ? scope.place->object : goal->value;
    const char *start=goal->neg ? value : goal->subject;
    const char *end=goal->neg ? goal->subject : value;
    typedef struct { Id id; bool first,continuation; } Edge;
    Edge edges[CARD_CAPACITY];
    unsigned n=0;
    for(Id i=1;i<=m->count;i++) {
        const Card *card=memory_get(m,i);
        const Atom *a=&card->claim;
        if(a->kind!=goal->kind || a->neg)continue;
        unsigned flags=f->relation[i];
        if(spatial) {
            FactScope local=scope;
            local.place=&card->place;
            if(!flags || strcmp(a->value,goal->value) ||
               strcmp(card->place.relation,scope.place->relation) ||
               !facts_in_scope(f,m,i,local))continue;
            if(!disputed(m,f,i,local))
                edges[n++]=(Edge){i,!goal->neg || (flags&ASYMMETRIC),flags&TRANSITIVE};
            continue;
        }
        if(!facts_in_scope(f,m,i,scope))continue;
        bool same=!strcmp(a->action,goal->action);
        if(goal->neg && same && (flags&FUNCTIONAL) &&
           !strcmp(a->subject,goal->subject) && strcmp(a->value,goal->value) &&
           !disputed(m,f,i,scope))
            return (Path){.n=1,.ids={i}};
        bool first=same && (!goal->neg || (flags&ASYMMETRIC));
        bool continuation=(same && (flags&TRANSITIVE)) ||
                          composes(&f->compositions,goal->action,a->action);
        if((first || continuation) && !disputed(m,f,i,scope))
            edges[n++]=(Edge){i,first,continuation};
    }
    /* BFS visits each endpoint once. Keep original card IDs for the proof. */
    typedef struct { const char *name; unsigned parent; Id edge; } Visit;
    Visit queue[CARD_CAPACITY+1]={{start,0,0}};
    unsigned count=1;
    for(unsigned head=0;head<count;head++) {
        for(unsigned i=0;i<n;i++) {
            if(head ? !edges[i].continuation : !edges[i].first) continue;
            Id id=edges[i].id;
            const Card *card=memory_get(m,id);
            if(strcmp(card->claim.subject,queue[head].name)) continue;
            const char *target=spatial ? card->place.object : card->claim.value;
            if(!strcmp(target,end)) {
                Path path={.n=1,.ids={id}};
                for(unsigned k=head;k;k=queue[k].parent) {
                    if(path.n==budget) { *limited=true; return (Path){.too_long=true}; }
                    path.ids[path.n++]=queue[k].edge;
                }
                for(unsigned k=0;k<path.n/2;k++) {
                    Id tmp=path.ids[k];
                    path.ids[k]=path.ids[path.n-1-k];
                    path.ids[path.n-1-k]=tmp;
                }
                return path;
            }
            /* The initial node has different allowed actions from later visits. */
            unsigned k=1;
            while(k<count && strcmp(queue[k].name,target)) k++;
            if(k==count) queue[count++]=(Visit){target,head,id};
        }
    }
    return (Path){0};
}

typedef struct { Atom goal; Path suffix; } Node;
#define NODES (4*CARD_CAPACITY+1)
/* One search for each sign. Exclude only rules already on this branch,
   so a cycle cannot prove itself but independent alternatives remain usable. */
typedef struct {
    Id order[CARD_CAPACITY];
    unsigned eligible; /* number of entries left after scope filtering */
    bool active[CARD_CAPACITY+1], exhausted;
    unsigned calls;
} Search;
static Path reason_at(const Memory *,const Facts *,Card,Search *,bool *,unsigned);

static void append_rule(Path *path,Id id) {
    path->ids[path->n]=id;
    path->n++;
    path->span[path->n-1]=path->n;
}
static void finish_path(Path *best,Path path,const Path *suffix) {
    for(unsigned k=suffix->n;k>0;k--)append_rule(&path,suffix->ids[k-1]);
    evolve_keep(best,path);
}

/* Timeless rules apply within one scope. An explicit schedule instead
   binds each premise and the conclusion to its own written time. */
bool timed_rule(const Memory *m,const Card *rule) {
    if(dated(rule->claim.when) || dated(rule->premise.when))return true;
    for(Id i=rule->ref;i;) {
        const Card *p=memory_get(m,i);
        if(!p || p->source!=AND_PART || p->ref>=i)break;
        if(dated(p->claim.when))return true;
        i=p->ref;
    }
    return false;
}

/* Apply the same proof and counterproof checks to every conjunct, including
   the inline one. The rule itself is never evidence for any of its premises. */
static Path joint_proof(const Memory *m,const Facts *f,Card q,Id id,
                        Search *search,bool *limited,unsigned level) {
    const Card *rule=memory_get(m,id);
    Path all={0};
    q.premise=(Atom){0};
    Moment inherited=q.claim.when;
    bool scoped=!timed_rule(m,rule);
    q.claim=premise_goal(rule->premise);
    if(scoped)q.claim.when=inherited;
    Id ref=rule->ref;
    for(;;) {
        Path yes=reason_at(m,f,q,search,limited,level+1);
        if(!yes.n || yes.too_long)return (Path){0};
        q.claim.neg=!q.claim.neg;
        Path no=reason_at(m,f,q,search,limited,level+1);
        if(no.n || no.too_long || search->exhausted)return (Path){0};
        if(all.n+yes.n>=DEPTH) { *limited=true; return (Path){.too_long=true}; }
        for(unsigned i=0;i<yes.n;i++) {
            all.ids[all.n]=yes.ids[i];
            all.span[all.n++]=yes.span[i];
        }
        if(!ref)break;
        const Card *part=memory_get(m,ref);
        if(!part || part->source!=AND_PART || part->missing)return (Path){0};
        q.claim=premise_goal(part->claim);
        if(scoped)q.claim.when=inherited;
        ref=part->ref;
    }
    append_rule(&all,id);
    return all;
}

static Path reason_at(const Memory *m,const Facts *f,Card q,Search *search,
                      bool *limited,unsigned level) {
    FactScope scope={q.time<0?f->latest:q.time,&q.place,q.claim.when,q.time>=0,&q.participant};
    Path best={0};
    if(level>=DEPTH || ++search->calls>4*NODES) {
        search->exhausted=true;
        return best;
    }
    /* Keep nested worklists off the C stack. Only populated nodes are read. */
    Node *nodes=malloc(NODES*sizeof *nodes);
    if(!nodes) { search->exhausted=true; return best; }
    nodes[0]=(Node){.goal=q.claim};
    /* Revisit a goal only if a shorter derivation reaches it. */
    unsigned pending[NODES]={0}, count=1,total=1;
    bool queued[NODES]={true};
    while(count && !search->exhausted) {
        unsigned i=pending[--count];
        queued[i]=false;
        Node cur=nodes[i];
        if(best.n && cur.suffix.n+1>=best.n) continue;
        if(functional_conflict(m,f,&cur.goal,scope)) continue;
        Path path={0};
        unsigned budget=DEPTH-cur.suffix.n;
        if(!number_proof(m,f,&cur.goal,scope,&path)) {
            for(Id j=facts_first(f,&cur.goal);j;j=f->next[j]) {
                const Card *c=memory_get(m,j);
                if(!(same_atom(c->claim,cur.goal) && facts_in_scope(f,m,j,scope)) &&
                   !occurrence(m,f,j,cur.goal,scope))continue;
                if(cur.goal.kind==SAID && !same_atom(q.premise,c->premise)) continue;
                path=(Path){.n=1,.ids={j}};
                break;
            }
            if(!path.n)path=by_description(m,f,cur.goal,scope);
            if(!path.n)path=projection(m,f,cur.goal,scope);
            if(!path.n)path=clock_order(m,f,&cur.goal,scope);
            if(!path.n && (cur.goal.kind==RELATION ||
                           (cur.goal.kind==PROPERTY && *q.place.relation)))
                path=relation_path(m,f,&cur.goal,scope,budget,limited);
        }
        if(path.too_long || path.n>budget) {
            *limited=true;
            if(!best.n) best.too_long=true;
        } else if(path.n) {
            path.span[path.n-1]=path.n;
            finish_path(&best,path,&cur.suffix);
        }
        if(best.n && cur.suffix.n+2>=best.n) continue;
        for(unsigned j=0;j<search->eligible && !search->exhausted;j++) {
            Id id=search->order[j];
            const Card *rule=memory_get(m,id);
            bool scheduled=rule->source==CONDITION && timed_rule(m,rule);
            bool joint=rule->source==CONDITION &&
                       (scheduled || rule->ref || prospective(&rule->premise) || prospective(&rule->claim));
            Atom next,goal=cur.goal;
            if(!scheduled && rule->source==CONDITION)goal.when=(Moment){0};
            if(!reduce_goal(goal,rule,joint,&next))continue;
            if(!scheduled)next.when=cur.goal.when;
            if(joint) {
                if(search->active[id])continue;
                search->active[id]=true;
                Path tree=joint_proof(m,f,q,id,search,limited,level);
                search->active[id]=false;
                if(tree.too_long || tree.n>budget) {
                    *limited=true;
                    if(!best.n)best.too_long=true;
                } else if(tree.n)finish_path(&best,tree,&cur.suffix);
                continue;
            }
            unsigned len=cur.suffix.n+1;
            unsigned k=0;
            while(k<total && !same_atom(nodes[k].goal,next)) k++;
            if(k<total && nodes[k].suffix.n<=len) continue;
            if(len>=DEPTH || k==NODES) { *limited=true; continue; }
            Node child={.goal=next,.suffix=cur.suffix};
            child.suffix.ids[child.suffix.n++]=id;
            nodes[k]=child;
            if(k==total) total++;
            if(!queued[k]) { pending[count++]=k; queued[k]=true; }
        }
    }
    free(nodes);
    return best;
}

Path reason(const Memory *m,const Facts *f,Card q,Profile p,bool *limited) {
    if(q.missing || q.source!=FACT || f->revision!=m->revision)return (Path){0};
    Search search={0};
    for(unsigned i=0;i<f->nrules;i++) {
        Id id=f->rules[i];
        const Card *rule=memory_get(m,id);
        if(!same_participant(&q.participant,&rule->participant))continue;
        const Place *where=&rule->place;
        if(*where->relation && !same_place(where,&q.place))continue;
        unsigned j=search.eligible++,score=evolve_priority(p,rule);
        while(j && evolve_priority(p,memory_get(m,search.order[j-1]))>score) {
            search.order[j]=search.order[j-1]; j--;
        }
        search.order[j]=id;
    }
    Path result=reason_at(m,f,q,&search,limited,0);
    if(search.exhausted) {
        *limited=true;
        return (Path){.too_long=true};
    }
    return result;
}
