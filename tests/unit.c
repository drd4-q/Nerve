#include "engine.h"
#include "evolve.h"
#include "json.h"
#include <assert.h>

static Engine e;
static void context(const char *s) {
    memory_clear(&e.mem);
    assert(encode_context_with_properties(&e.mem,s,&e.properties));
    facts_build_with_properties(&e.index,&e.mem,&e.properties);
}

static Result check(const char *s,int answer) {
    Result r=engine_ask(&e,s);
    assert(r.answer==answer);
    if(answer) assert(r.proof.n);
    Path paths[]={r.proof,r.counter};
    for(int i=0;i<2;i++) if(paths[i].n) {
        const Card *base=memory_get(&e.mem,paths[i].ids[0]);
        assert(base && base->source==FACT && !base->missing);
        for(unsigned j=1;j<paths[i].n;j++) {
            const Card *rule=memory_get(&e.mem,paths[i].ids[j]);
            assert(rule && ((rule->source==FACT && rule->claim.kind==RELATION) ||
                            rule->source==CONDITION || rule->claim.kind==SUBSET ||
                            rule->claim.kind==EXCLUDES));
        }
    }
    return r;
}

static void test_memory(void) {
    Memory m={0};
    assert(!memory_get(&m,0) && !memory_add(&m,(Card){.ref=1}));
    for(Id i=1;i<=LIMIT;i++) assert(memory_add(&m,(Card){.ref=i-1})==i);
    assert(!memory_add(&m,(Card){0}));
    assert(memory_get(&m,LIMIT)->ref==LIMIT-1);
    memory_clear(&m);
    assert(!memory_get(&m,1) && m.revision==LIMIT+1);
}

static void test_encoder(void) {
    context("В 7:15 ЛЁД не тает. Слух: лёд тает. Пилот сказал, что лёд тает. Корпус.");
    const Card *c=memory_get(&e.mem,1);
    assert(c->time==435 && c->claim.neg && !strcmp(c->claim.subject,"лёд"));
    assert(memory_get(&e.mem,2)->source==RUMOR);
    assert(memory_get(&e.mem,3)->source==REPORT && memory_get(&e.mem,4)->ref==3);
    assert(memory_get(&e.mem,5)->missing==MISSING_VALUE);
    check("Пилот сказал, что лёд тает?",1);
    check("Пилот сказал, что лёд не тает?",0);
    check("Лёд тает?",-1);
    context("Отчёт: «Бак пуст. Насос выключен». Свет горит?");
    check("Насос выключен?",0);
    check("Свет горит?",0);
    check("?",0);
    context("Люк не открыли.");
    check("Люк закрыт?",0);
    context("У робота есть ключ.");
    check("Есть ли у робота ключ?",1);
}

static void test_facts(void) {
    e.properties=(Properties){.count=1,.states={{PROPERTY,"работает",true}}};
    context("В 12:10 вал остановили. В 08:30 вал работает. По слухам, вал работает.");
    assert(facts_first(&e.index,&memory_get(&e.mem,2)->claim)==2);
    assert(facts_active(&e.index,&e.mem,2,550));
    assert(!facts_active(&e.index,&e.mem,2,730));
    assert(!facts_active(&e.index,&e.mem,3,740));
    check("В 7 вал работает?",0);
    check("В 9 работает ли вал?",1);
    check("Вал работает?",-1);
    e.properties=(Properties){0};
    context("А знает Б. Б знает В.");
    check("А знает В?",0);
    check("Б знает А?",0);
    check("А видит Б?",0);
}

static void test_persistence(void) {
    e.properties=(Properties){.count=3,.states={
        {PROPERTY,"опломбирован",true}, {PROPERTY,"шумит",false},
        {RELATION,"содержит",true}}};
    context("В 6 фонарь светит. В 8 насос шумит. В 9 сторож дежурит.");
    check("В 6 фонарь светит?",1);
    check("В 7 фонарь светит?",0);
    check("В 9 насос шумит?",0);
    check("Насос шумит?",0);
    check("Сторож дежурит?",1);
    check("В 10 сторож дежурит?",0);
    context("В 10 бак не опломбирован. В 5 бак опломбирован.");
    check("В 4 бак опломбирован?",0);
    check("В 7 бак опломбирован?",1);
    check("В 10 бак опломбирован?",-1);
    check("В 12 бак опломбирован?",-1);
    context("В 2 ящик содержит мел. В 3 у мастера нет карты.");
    check("В 4 ящик содержит мел?",1);
    check("В 4 у мастера есть карты?",0);
    check("В 3 у мастера есть карты?",-1);
    context("В 1 мотор шумит. Если мотор шумит, то датчик активен.");
    check("В 1 датчик активен?",1);
    check("В 2 датчик активен?",0);
    context("В 6 сейф опломбирован. В 6 сейф не опломбирован.");
    assert(check("В 7 сейф опломбирован?",0).counter.n);
    context("В 5 экран светит. В 7 по слухам, экран погас. Кедр зелёный.");
    check("Экран светит?",1);
    check("В 9 кедр зелёный?",0);
    check("Кедр зелёный?",1);
    e.properties=(Properties){0};
}

static void test_reasoner(void) {
    context("Если кран открыт, то поток идёт. Поток идёт.");
    check("Кран открыт?",0);
    context("Если кран открыт, то поток идёт. Поток не идёт.");
    assert(check("Кран открыт?",-1).proof.n==2);
    context("Если А готов, то Б готов. Если Б готов, то А готов. Отчёт: А готов.");
    check("Б готов?",0);
    context("А — Б. Каждый Б — В. Каждый В — Г. Ни один Г не является Д.");
    assert(check("А — Д?",-1).proof.n==4);
    check("А не является Д?",1);
    check("Б — А?",0);
}

static void test_conjunction(void) {
    context("Если трава сухая и воздух тёплый и ветер стих, то прогулка возможна.");
    const Card *rule=memory_get(&e.mem,3);
    assert(rule && rule->source==CONDITION && rule->ref==2);
    const Card *part=memory_get(&e.mem,rule->ref);
    assert(part && part->source==AND_PART && part->ref==1);
    assert(memory_get(&e.mem,1)->source==AND_PART && !memory_get(&e.mem,1)->ref);
    assert(!facts_first(&e.index,&part->claim));
    check("Воздух тёплый?",0);
    check("Прогулка возможна?",0);
    assert(encode_context(&e.mem,"Трава сухая. Воздух тёплый. Ветер стих."));
    Result yes=engine_ask(&e,"Прогулка возможна?");
    assert(yes.answer==1 && yes.proof.n==4 && yes.proof.span[3]==4);
    assert(yes.proof.ids[0]==4 && yes.proof.ids[1]==5 && yes.proof.ids[2]==6 &&
           yes.proof.ids[3]==3);
    assert(!memory_replace(&e.mem,1,(Card){0}));
    assert(!memory_add(&e.mem,(Card){.source=CONDITION,.ref=4}));
    assert(!memory_add(&e.mem,(Card){.source=AND_PART,.ref=5}));
    assert(encode_context(&e.mem,"Трава не сухая."));
    assert(!engine_ask(&e,"Прогулка возможна?").answer);

    /* No contraposition from a joint rule. No proof from a rumour or a
       statement at a different time. A negative conclusion requires support. */
    context("Если кедр высок и берег крут, то склон опасен. Склон не опасен.");
    check("Кедр высок?",0);
    check("Берег крут?",0);
    context("Если луч яркий и экран белый, то зал освещён. "
            "По слухам, экран белый. В 6 луч яркий. В 7 экран белый.");
    check("В 6 зал освещён?",0);
    check("В 7 зал освещён?",0);
    context("Если рейс отменён и груз не отправлен, то заказ не выполнен. "
            "Рейс отменён. Груз не отправлен.");
    assert(engine_ask(&e,"Заказ выполнен?").answer==-1);
    context("Если мост готов и путь открыт, то поезд прибыл. "
            "Если дождь стих и ветер слаб, то поезд прибыл. Дождь стих. Ветер слаб.");
    assert(engine_ask(&e,"Поезд прибыл?").answer==1);
    context("Если лес тих и и ветер слаб, то путь открыт.");
    assert(e.mem.count==1 && e.mem.cards[0].missing);
    memory_clear(&e.mem);
    for(Id i=1;i<LIMIT;i++)assert(memory_add(&e.mem,(Card){0}));
    Atom pair[2]={0};
    uint64_t rev=e.mem.revision;
    assert(!memory_add_rule(&e.mem,pair,2,(Atom){0}));
    assert(e.mem.count==LIMIT-1 && e.mem.revision==rev);
}

static void test_filtered_rules(void) {
    /* A skipped rule must not leave a zero ID in the traversal or sort. */
    memory_clear(&e.mem);
    Card fact={.time=-1,.claim={.kind=PROPERTY,.subject="стенд",.value="собран"},
               .participant={.role="ablt",.object="ключ"}};
    Card rule={.source=CONDITION,.time=-1,.premise=fact.claim,
               .claim={.kind=PROPERTY,.subject="стенд",.value="готов"}};
    Card query=fact;
    query.claim=rule.claim;
    assert(memory_add(&e.mem,rule)==1);
    assert(memory_add(&e.mem,fact)==2);
    assert(engine_ask_card(&e,query).answer==0);
    assert(engine_ask_card(&e,fact).answer==1);
    rule.participant=fact.participant;
    rule.place=(Place){.relation="в",.object="ангар"};
    assert(memory_add(&e.mem,rule)==3);
    assert(engine_ask_card(&e,query).answer==0);
    rule.place=(Place){0};
    assert(memory_add(&e.mem,rule)==4);
    Result r=engine_ask_card(&e,query);
    assert(r.answer==1 && r.proof.n==2 && r.proof.ids[0]==2 && r.proof.ids[1]==4);
}

static void test_relations(void) {
    e.properties=(Properties){.nrelations=3,.relations={
        {"глубже",TRANSITIVE|ASYMMETRIC},
        {"включает",TRANSITIVE}, {"победил",ASYMMETRIC}}};
    context("Дно глубже уступ. Уступ глубже отмель. Отмель глубже берег.");
    Result chain=check("Дно глубже берег?",1);
    assert(chain.proof.n==3 && chain.proof.ids[0]==1 && chain.proof.ids[2]==3);
    assert(check("Берег глубже дно?",-1).proof.n==3);
    check("Берег не глубже дно?",1);
    Profile profile={0};
    evolve_learn(&profile,&e.mem,chain.proof);
    assert(!profile.exclusion && !profile.condition && !profile.subset);
    context("Дно глубже уступ. Уступ глубже берег. Дно глубже берег.");
    assert(check("Дно глубже берег?",1).proof.n==1);
    context("Альфа включает бета. Бета включает гамма.");
    check("Альфа включает гамма?",1);
    check("Гамма включает альфа?",0);
    context("Север победил юг. Юг победил восток.");
    check("Юг победил север?",-1);
    check("Север победил восток?",0);
    context("Лев глубже кот. Кот глубже тигр. Тигр глубже лев.");
    assert(check("Лев глубже кот?",0).counter.n==2);
    check("Лев глубже волк?",0);
    context("Луч глубже луч.");
    assert(check("Луч глубже луч?",0).counter.n==1);
    context("Яр глубже ров. Ров не глубже пруд.");
    check("Яр глубже пруд?",0);
    check("Пруд глубже ров?",0);
    context("Яр глубже ров. Ров глубже пруд. Ров не глубже пруд.");
    check("Яр глубже пруд?",0);
    context("Яр глубже ров. По слухам, ров глубже пруд. Ров включает море.");
    check("Яр глубже пруд?",0);
    check("Яр глубже море?",0);
    context("В 5 яр глубже ров. В 6 ров глубже пруд.");
    check("В 6 яр глубже пруд?",0);
    context("Яр глубже ров. Ров глубже пруд. Если яр глубже пруд, то путь опасен.");
    Result mixed=check("Путь опасен?",1);
    assert(mixed.proof.n==3);
    evolve_learn(&profile,&e.mem,mixed.proof);
    assert(profile.condition==1 && !profile.exclusion);
    memory_clear(&e.mem);
    for(int i=0;i<=DEPTH;i++) {
        Card c={.time=-1,.claim={.kind=RELATION,.action="глубже"}};
        snprintf(c.claim.subject,WORD,"x%d",i);
        snprintf(c.claim.value,WORD,"x%d",i+1);
        assert(memory_add(&e.mem,c));
    }
    char q[WORD];
    snprintf(q,WORD,"x0 глубже x%d?",DEPTH);
    assert(check(q,1).proof.n==DEPTH);
    snprintf(q,WORD,"x0 глубже x%d?",DEPTH+1);
    assert(check(q,0).limited);
    Card reverse={.time=-1,.claim={.kind=RELATION,.action="глубже",.value="x0"}};
    snprintf(reverse.claim.subject,WORD,"x%d",DEPTH+1);
    assert(memory_add(&e.mem,reverse));
    assert(check(q,0).proof.too_long);
    snprintf(q,WORD,"x%d глубже x0?",DEPTH+1);
    assert(check(q,0).proof.too_long);
    e.properties=(Properties){0};
}

static void test_numbers(void) {
    e.properties=(Properties){.numbers={.count=7,.items={
        {"вес","kg",NUM_EQ},{"легче","kg",NUM_LT},{"тяжелее","kg",NUM_GT},
        {"максимум","kg",NUM_LE},{"минимум","kg",NUM_GE},
        {"длина","m",NUM_EQ},{"длиннее","m",NUM_GT}}}};
    context("Посылка вес 3,50. Посылка длина 1.25.");
    check("Посылка легче 3.5?",-1);
    check("Посылка максимум 3.500?",1);
    check("Посылка минимум 3,5?",1);
    check("Посылка тяжелее 3.4999?",1);
    check("Посылка вес +003.50?",1);
    check("Посылка длиннее 2?",-1);
    check("Контейнер вес 3,5?",0);
    context("Ящик вес 9007199254740993.");
    check("Ящик тяжелее 9007199254740992?",1);
    check("Ящик вес 9007199254740992?",-1);
    check("Ящик длиннее 4?",0);
    context("Тюк минимум 7. Тюк максимум 12.");
    check("Тюк легче 7?",-1);
    check("Тюк тяжелее 7?",0);
    check("Тюк тяжелее 12?",-1);
    check("Тюк легче 12?",0);
    check("Тюк вес 10?",0);
    check("Тюк вес 13?",-1);
    context("Сейф минимум 20. Сейф максимум 20.");
    assert(check("Сейф вес 20?",1).proof.n==2);
    check("Сейф не вес 20?",-1);
    context("Гиря не вес 8. Гиря минимум 8.");
    assert(check("Гиря тяжелее 8?",1).proof.n==2);
    check("Гиря вес 8?",-1);
    context("Пакет не легче 6.");
    check("Пакет минимум 6?",1);
    check("Пакет тяжелее 6?",0);
    context("Тара легче 3. Тара минимум 3.");
    check("Тара легче 3?",0);
    check("Тара максимум 20?",0);
    context("Блок вес 4. Блок вес 5.");
    check("Блок вес 4?",0);
    context("Коробка вес 3. Коробка не вес 3.");
    check("Коробка минимум 2?",0);
    context("По слухам, ящик вес 5. В 7 ящик вес 4. В 8 ящик вес 8.");
    check("В 6 ящик легче 6?",0);
    check("В 7 ящик легче 6?",1);
    check("В 8 ящик легче 6?",-1);
    check("В 9 ящик легче 6?",0);
    context("Вагон минимум 30. Вагон максимум 30. Если вагон вес 30, то сигнал активен.");
    assert(check("Сигнал активен?",1).proof.n==3);
    assert(!number_valid("1e3") && !number_valid("--5") && !number_valid("4kg"));
    assert(!number_valid("2..3") && !number_valid("nan") && !number_valid("3,"));
    e.properties=(Properties){0};
}

static void test_cache_critic(void) {
    context("Блок активен. По слухам, блок неактивен.");
    check("Блок активен?",1);
    Card query;
    Result hit;
    assert(encode_question("Активен ли блок?",&query));
    assert(cache_get(&e.cache,e.mem.revision,query,&hit) && hit.answer==1);
    check("Блок не активен?",-1);
    assert(encode_context(&e.mem,"Блок неактивен."));
    assert(!cache_get(&e.cache,e.mem.revision,query,&hit));
    Result r=check("Блок активен?",0);
    assert(r.counter.n==1 && r.counter.ids[0]==3 && r.proof.ids[0]==1);
    context("Отчёт: блок активен.");
    assert(check("Блок активен?",0).ignored==1);
}

static void test_evolve(void) {
    context("А готов. Если А готов, то Г готов. Если А готов, то Б готов. "
            "Если Б готов, то В готов. Если В готов, то Г готов.");
    Result r=check("Г готов?",1);
    assert(r.proof.n==2 && r.proof.ids[1]==2);
    Profile p={0};
    evolve_learn(&p,&e.mem,r.proof);
    assert(p.condition==1 && !p.exclusion && !p.subset);
    Path best={.n=4,.ids={1,3,4,5}};
    evolve_keep(&best,r.proof);
    assert(best.n==2 && best.ids[1]==2);
    context("А — Б. Каждый Б — Г. Если А — Б, то А — Г.");
    Result before=check("А — Г?",1);
    e.profile=p;
    e.cache=(Cache){0};
    Result after=check("А — Г?",1);
    assert(before.proof.n==after.proof.n);
}

static void test_json(void) {
    Row r;
    char line[]="{\"id\":42,\"context\":\"\\u0410\\n\\ud83d\\ude00\","
                "\"answer\":\"да\",\"question\":\"Q?\"}";
    assert(json_row(line,&r) && !strcmp(r.context,"А\n😀") && !strcmp(r.id,"42"));
    char bad[]="{\"id\":\"\\ud800\"}";
    assert(!json_row(bad,&r));
}
int main(void) {
    test_memory();
    test_encoder();
    test_facts();
    test_persistence();
    test_reasoner();
    test_conjunction();
    test_filtered_rules();
    test_relations();
    test_numbers();
    test_cache_critic();
    test_evolve();
    test_json();
    puts("Модульные тесты пройдены");
}
