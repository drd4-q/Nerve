#include "reasoner.h"
#include "evolve.h"
#include "numbers.h"
/* Backward chaining. Each edge reduces a goal to one necessary proof obligation. */
static bool reduce_goal(Atom g,const Card *c,Atom *out) {
    Atom a=c->claim;
    if(c->source==CONDITION) {
        if(same_atom(g,a)) { *out=c->premise; return true; }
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
static bool disputed(const Memory *m,const Facts *f,Id id,int time) {
    const Atom *a=&memory_get(m,id)->claim;
    for(Id j=facts_first(f,a);j;j=f->next[j]) {
        const Atom *b=&memory_get(m,j)->claim;
        if(b->neg && same_key(*a,*b) && facts_active(f,m,j,time)) return true;
    }
    if(!(f->relation[id]&FUNCTIONAL)) return false;
    for(Id j=1;j<=m->count;j++) {
        const Atom *b=&memory_get(m,j)->claim;
        if(!b->neg && b->kind==RELATION && !strcmp(a->subject,b->subject) &&
           !strcmp(a->action,b->action) && strcmp(a->value,b->value) &&
           facts_active(f,m,j,time)) return true;
    }
    return false;
}

static bool functional_conflict(const Memory *m,const Facts *f,const Atom *goal,int time) {
    if(goal->kind!=RELATION) return false;
    for(Id i=1;i<=m->count;i++) {
        if(!(f->relation[i]&FUNCTIONAL)) continue;
        const Atom *a=&memory_get(m,i)->claim;
        if(!a->neg && !strcmp(a->subject,goal->subject) && !strcmp(a->action,goal->action)
           && facts_active(f,m,i,time)) return disputed(m,f,i,time);
    }
    return false;
}

/* A path starts with the requested action. Further steps must preserve that
   action by transitivity or by an explicitly ordered composition. */
static Path relation_path(const Memory *m,const Facts *f,const Atom *goal,
                          int time,unsigned budget,bool *limited) {
    const char *start=goal->neg ? goal->value : goal->subject;
    const char *end=goal->neg ? goal->subject : goal->value;
    typedef struct { Id id; bool first,continuation; } Edge;
    Edge edges[LIMIT];
    unsigned n=0;
    for(Id i=1;i<=m->count;i++) {
        const Atom *a=&memory_get(m,i)->claim;
        if(a->kind!=RELATION || a->neg || !facts_active(f,m,i,time)) continue;
        unsigned flags=f->relation[i];
        bool same=!strcmp(a->action,goal->action);
        if(goal->neg && same && (flags&FUNCTIONAL) &&
           !strcmp(a->subject,goal->subject) && strcmp(a->value,goal->value) &&
           !disputed(m,f,i,time))
            return (Path){.n=1,.ids={i}};
        bool first=same && (!goal->neg || (flags&ASYMMETRIC));
        bool continuation=(same && (flags&TRANSITIVE)) ||
                          composes(&f->compositions,goal->action,a->action);
        if((first || continuation) && !disputed(m,f,i,time))
            edges[n++]=(Edge){i,first,continuation};
    }
    /* BFS visits each endpoint once. Keep original card IDs for the proof. */
    typedef struct { const char *name; unsigned parent; Id edge; } Visit;
    Visit queue[LIMIT+1]={{start,0,0}};
    unsigned count=1;
    for(unsigned head=0;head<count;head++) {
        for(unsigned i=0;i<n;i++) {
            if(head ? !edges[i].continuation : !edges[i].first) continue;
            Id id=edges[i].id;
            const Atom *a=&memory_get(m,id)->claim;
            if(strcmp(a->subject,queue[head].name)) continue;
            if(!strcmp(a->value,end)) {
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
            while(k<count && strcmp(queue[k].name,a->value)) k++;
            if(k==count) queue[count++]=(Visit){a->value,head,id};
        }
    }
    return (Path){0};
}

typedef struct { Atom goal; Path suffix; } Node;
#define NODES (4*LIMIT+1)
Path reason(const Memory *m,const Facts *f,Card q,Profile p,bool *limited) {
    Node nodes[NODES];
    Id order[LIMIT];
    int time=q.time<0?f->latest:q.time;
    Path best={0};
    if(q.missing || q.source!=FACT || f->revision!=m->revision) return best;
    for(unsigned i=0;i<f->nrules;i++) {
        Id id=f->rules[i];
        unsigned j=i,score=evolve_priority(p,memory_get(m,id));
        while(j && evolve_priority(p,memory_get(m,order[j-1]))>score) {
            order[j]=order[j-1]; j--;
        }
        order[j]=id;
    }
    nodes[0]=(Node){.goal=q.claim};
    /* Revisit a goal only if a shorter derivation reaches it. */
    unsigned pending[NODES]={0}, count=1,total=1;
    bool queued[NODES]={true};
    while(count) {
        unsigned i=pending[--count];
        queued[i]=false;
        Node cur=nodes[i];
        if(best.n && cur.suffix.n+1>=best.n) continue;
        if(functional_conflict(m,f,&cur.goal,time)) continue;
        Path path={0};
        unsigned budget=DEPTH-cur.suffix.n;
        if(!number_proof(m,f,&cur.goal,time,&path)) {
            for(Id j=facts_first(f,&cur.goal);j;j=f->next[j]) {
                const Card *c=memory_get(m,j);
                if(!same_atom(c->claim,cur.goal) || !facts_active(f,m,j,time)) continue;
                if(cur.goal.kind==SAID && !same_atom(q.premise,c->premise)) continue;
                path=(Path){.n=1,.ids={j}};
                break;
            }
            if(!path.n && cur.goal.kind==RELATION)
                path=relation_path(m,f,&cur.goal,time,budget,limited);
        }
        if(path.too_long || path.n>budget) {
            *limited=true;
            if(!best.n) best.too_long=true;
        } else if(path.n) {
            for(unsigned k=cur.suffix.n;k>0;k--) path.ids[path.n++]=cur.suffix.ids[k-1];
            evolve_keep(&best,path);
        }
        if(best.n && cur.suffix.n+2>=best.n) continue;
        for(unsigned j=0;j<f->nrules;j++) {
            Atom next;
            if(!reduce_goal(cur.goal,memory_get(m,order[j]),&next)) continue;
            unsigned k=0;
            while(k<total && !same_atom(nodes[k].goal,next)) k++;
            if(k<total && nodes[k].suffix.n<=cur.suffix.n+1) continue;
            if(cur.suffix.n+1>=DEPTH || k==NODES) { *limited=true; continue; }
            Node child={.goal=next,.suffix=cur.suffix};
            child.suffix.ids[child.suffix.n++]=order[j];
            nodes[k]=child;
            if(k==total) total++;
            if(!queued[k]) { pending[count++]=k; queued[k]=true; }
        }
    }
    return best;
}
