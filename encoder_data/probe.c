/* Audit the existing parser before pronoun resolution. No change to nerve. */
#include "dialog.c"
int main(void) {
    static Memory m;
    Dialog view={.wire=true,.out=stdout};
    char buf[2048];
    while(fgets(buf,sizeof buf,stdin)) {
        char *w[WORDS];
        int n=0;
        for(char *s=strtok(buf," \t\r\n");s && n<WORDS;s=strtok(NULL," \t\r\n"))w[n++]=s;
        Turn t;
        if(n==0 || n==WORDS || !parse_turn(&t,w,n)){puts("INVALID");continue;}
        const Card *c=&t.card;
        if(!t.ask) {
            memory_clear(&m);
            if(memory_add(&m,*c)!=1)return 2;
            c=memory_get(&m,1);
            if(!c || memcmp(c,&t.card,sizeof(Card)))return 3;
        }
        printf("%d\t%d\t%u\t%d\t%d\t",t.ask,t.target,c->missing,t.hole[SUBJECT],t.tags[SUBJECT].gender);
        record(&view,0,c);
    }
    return ferror(stdin)!=0;
}
