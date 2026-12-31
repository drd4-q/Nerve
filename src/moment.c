#include "card.h"
#include <stdio.h>
#include <stdlib.h>

static const char *parts[]={"-","утро","день","вечер","ночь"};
static unsigned part_at(int hour) {
    return hour<6 ? 4 : hour<12 ? 1 : hour<18 ? 2 : 3;
}
static bool valid_date(int y,int m,int d) {
    static const int days[]={0,31,28,31,30,31,30,31,31,30,31,30,31};
    bool leap=y%4==0 && (y%100!=0 || y%400==0);
    return y>0 && y<=9999 && m>=1 && m<=12 && d>=1 && d<=days[m]+(m==2 && leap);
}
void moment_write(char key[64],Moment t) {
    *key=0;
    if(!dated(t))return;
    char day[24]="-",clock[16]="-";
    if(t.date)snprintf(day,sizeof day,"%04d-%02d-%02d",t.date/10000,t.date/100%100,t.date%100);
    if(t.hour12)snprintf(clock,sizeof clock,"~%02u",(unsigned)t.hour12);
    else if(t.minute)snprintf(clock,sizeof clock,"%02d:%02d",(t.minute-1)/60,(t.minute-1)%60);
    snprintf(key,64,"%s/%s/%s",day,parts[t.part],clock);
}
bool moment_read(const char *s,Moment *out) {
    Moment t={0};
    if(*s && strlen(s)<=4 && strspn(s,"0123456789")==strlen(s)) {
        int minutes=atoi(s);
        if(minutes>=1440)return false;
        t.minute=minutes+1;
        t.part=part_at(minutes/60);
    } else {
        char day[12],part[16],clock[8],tail,check[64];
        int y,m,d,h,min;
        if(sscanf(s,"%11[^/]/%15[^/]/%7s%c",day,part,clock,&tail)!=3)return false;
        if(strcmp(day,"-")) {
            if(sscanf(day,"%4d-%2d-%2d",&y,&m,&d)!=3 || !valid_date(y,m,d))return false;
            t.date=y*10000+m*100+d;
        }
        for(unsigned i=1;i<=4;i++)if(!strcmp(parts[i],part))t.part=i;
        if(clock[0]=='~') {
            if(t.part || sscanf(clock+1,"%2d",&h)!=1 || h<1 || h>12)return false;
            t.hour12=h;
        } else if(strcmp(clock,"-")) {
            if(sscanf(clock,"%2d:%2d",&h,&min)!=2 || h<0 || h>=24 || min<0 || min>=60 ||
               t.part!=part_at(h))return false;
            t.minute=h*60+min+1;
        }
        moment_write(check,t);
        if(!dated(t) || strcmp(s,check))return false;
    }
    *out=t;
    return true;
}
