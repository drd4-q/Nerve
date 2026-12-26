#include "critic.h"
Result critic_check(const Memory *m,const Facts *f,Card q,Profile p,Path yes) {
    Result r={.proof=yes,.answer=yes.n?1:0};
    q.claim.neg=!q.claim.neg;
    Path no=reason(m,f,q,p,&r.limited);
    if(no.n && yes.n) { r.answer=0; r.counter=no; }
    else if(no.n) { r.answer=-1; r.proof=no; }
    /* A known but unprintable relation path can contradict the short side. */
    if(yes.too_long || no.too_long) {
        r.answer=0;
        r.limited=true;
        r.proof.too_long=true;
    }
    return r;
}
