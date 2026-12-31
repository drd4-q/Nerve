#define _POSIX_C_SOURCE 200809L
#include <unistd.h>
#include "dialog.h"
#include "engine.h"
#include "evolve.h"
#include "json.h"
#include <errno.h>
#include <stdlib.h>

#define MODEL "nerve.profile"
#define PROPERTIES "nerve.properties"

static bool load_properties(Properties *p) {
    FILE *fp=fopen(PROPERTIES,"r");
    if(!fp) return errno==ENOENT;
    bool ok=properties_read(p,fp);
    return fclose(fp)==0 && ok;
}

static bool load(Profile *p) {
    FILE *fp=fopen(MODEL,"r");
    if(!fp) return errno==ENOENT;
    char tail;
    int n=fscanf(fp,"nerve1 %9u %9u %9u %c",&p->subset,&p->exclusion,&p->condition,&tail);
    bool ok=n==3 && !ferror(fp);
    fclose(fp);
    return ok;
}

static bool save(Profile p) {
    const char *tmp=MODEL ".tmp";
    FILE *fp=fopen(tmp,"wx");
    if(!fp) return false;
    int n=fprintf(fp,"nerve1 %u %u %u\n",p.subset,p.exclusion,p.condition);
    if(fclose(fp) || n<0 || rename(tmp,MODEL)) {
        remove(tmp);
        return false;
    }
    return true;
}

static int batch(Engine *e,const char *file,bool train) {
    FILE *fp=fopen(file,"r");
    if(!fp) { perror(file); return 2; }
    unsigned total=0,correct=0;
    char line[65537];
    Profile learned={0};
    for(;;) {
        size_t len=0;
        int ch;
        while((ch=fgetc(fp))!=EOF && ch!='\n') {
            if(!ch || len==sizeof line-1) goto invalid;
            line[len++]=(char)ch;
        }
        if(ch==EOF && !len) break;
        line[len]=0;
        Row row;
        memory_clear(&e->mem);
        if(!json_row(line,&row) ||
           (strcmp(row.answer,label(1)) && strcmp(row.answer,label(-1)) &&
            strcmp(row.answer,label(0))) ||
           !encode_context_with_properties(&e->mem,row.context,&e->properties)) goto invalid;
        Result r=engine_ask(e,row.question);
        total++;
        if(!strcmp(row.answer,label(r.answer))) {
            correct++;
            if(train && r.answer) evolve_learn(&learned,&e->mem,r.proof);
        } else {
            fprintf(stderr,"%s:%u [%s] ожидалось «%s», получено ",file,total,row.id,row.answer);
            explain(stderr,&e->mem,r);
        }
    }
    if(ferror(fp) || !total) goto invalid;
    fclose(fp);
    printf("Верно %u/%u\n",correct,total);
    if(train && !save(learned)) { perror(MODEL); return 2; }
    return !train && correct!=total;
invalid:
    fprintf(stderr,"%s:%u — ошибка чтения, формата или лимита данных\n",file,total+1);
    fclose(fp);
    return 2;
}

/* The optional front end loads PyTorch only on the first ordinary phrase.
   Locate it next to this binary, regardless of the caller's working directory. */
static void frontend(const char *file, const char *flag, bool needs_backend) {
    char exe[4096],script[4096],python[4096];
    ssize_t n=readlink("/proc/self/exe",exe,sizeof exe-1);
    if(n<=0 || n>=(ssize_t)sizeof exe-1)return;
    exe[n]=0;
    const char *home=getenv("HOME");
    char *slash=strrchr(exe,'/');
    if(!slash || !home)return;
    if(snprintf(script,sizeof script,"%.*s/%s",(int)(slash-exe),exe,file)>=(int)sizeof script)return;
    if(snprintf(python,sizeof python,"%s/ds/.venv/bin/python",home)>=(int)sizeof python)return;
    if(access(script,R_OK))return;
    if(access(python,X_OK))strcpy(python,"/usr/bin/python3");
    if(needs_backend) execl(python,python,"-B","-u",script,exe,flag,(char *)NULL);
    else execl(python,python,"-B","-u",script,flag,(char *)NULL);
    perror(file);
}

int main(int argc,char **argv) {
    static Engine engine;
    if(argc==1) {
        frontend("unified.py",NULL,true);
        fputs("Не удалось запустить общий диалог.\n",stderr);
        return 2;
    }
    bool train=argc>1 && !strcmp(argv[1],"train");
    bool ask=argc>1 && !strcmp(argv[1],"ask");
    bool trace=argc>2 && !strcmp(argv[argc-1],"--trace");
    int nargs=argc-trace;
    bool wire=nargs==3 && !strcmp(argv[2],"--wire");
    bool manual=nargs==3 && !strcmp(argv[2],"--manual");
    bool dialog=(nargs==2 || wire || manual) && !strcmp(argv[1],"dialog");
    if(argc>=2 && !strcmp(argv[1],"brain")) {
        if(argc==2 || (argc==3 && (!strcmp(argv[2],"--partial") || !strcmp(argv[2],"--assisted"))))
            frontend("brains/cli.py",argv[2],false);
        fputs("nerve brain [--partial|--assisted]\n",stderr);
        return 2;
    }
    if(dialog && !wire && !manual)frontend("dialog_encoder.py",trace?"--trace":NULL,true);
    if(!dialog && !((ask && argc>=4) || ((train || (argc>1 && !strcmp(argv[1],"test"))) &&
                               (argc==2 || argc==3)))) {
        fputs("nerve\nnerve brain [--partial|--assisted]\nnerve dialog [--manual] [--trace]\nnerve ask CONTEXT QUESTION [QUESTION ...]\nnerve train|test [FILE.jsonl]\n",stderr);
        return 2;
    }
    if(!load_properties(&engine.properties)) {
        fputs("Ошибка чтения " PROPERTIES "\n",stderr);
        return 2;
    }
    if(!train && !load(&engine.profile)) {
        fputs("Ошибка чтения " MODEL "\n",stderr);
        return 2;
    }
    if(dialog) return dialog_run(&engine,stdin,stdout,trace,wire);
    if(!ask) return batch(&engine,argc==3?argv[2]:"train.jsonl",train);
    if(!encode_context_with_properties(&engine.mem,argv[2],&engine.properties)) {
        fputs("Слишком большой контекст\n",stderr);
        return 2;
    }
    for(int i=3;i<argc;i++) {
        Card q;
        if(!encode_question_with_properties(argv[i],&q,&engine.properties)) {
            explain(stdout,&engine.mem,(Result){.limited=true});
            continue;
        }
        Result r=engine_ask_card(&engine,q);
        explain(stdout,&engine.mem,r);
        if(!r.proof.n)explain_rules(stdout,&engine,q,r,true);
    }
    return 0;
}
