"""Generate semantic targets only. No training data or prose templates are read."""
import argparse, json, random


SEED = 271227
PEOPLE = {
    'train': ('антон артур борис вадим валерий виталий глеб денис егор иван кирилл лев максим марат никита олег павел пётр роман саид сергей тимур фёдор юрий',
              'алёна амина валя вера галина дина елена жанна зоя инна ирина карина лариса лиза люся марина мила наташа нина ольга полина рита светлана тамара'),
    'val': ('алексей андрей давид илья константин леонид матвей руслан семён яков',
            'алиса асель варя дарья ева катя лайла надежда соня юля')
}
ITEMS = 'фонарь зонт блокнот термос ключ пропуск чемодан кошелёк билет свисток рюкзак велосипед зарядка карта аптечка рация кружка гитара печать посылка отвёртка кепка сумка флешка микрофон фотоаппарат бинокль'
ROLES = 'врач повар курьер редактор архитектор геолог фотограф кассир юрист переводчик капитан тренер волонтёр стажёр водитель инженер дизайнер экскурсовод диспетчер инструктор'
STATES = dict(открыт='киоск магазин буфет бассейн порт рынок зал прокат',включён='обогреватель утюг планшет монитор проектор вентилятор',заперт='шкаф ящик сейф гараж сарай подвал',работает='лифт принтер терминал холодильник насос автомат',горит='маяк фонарь свет костёр прожектор',активен='абонемент доступ тариф аккаунт пропуск')
VERBS = 'ищет несёт держит проверяет чинит фотографирует покупает упаковывает забирает прячет'
CLASSES = ('пианист музыкант;скрипач музыкант;хоккеист спортсмен;пловец спортсмен;роза цветок;берёза дерево;такса собака;рысь хищник;ель дерево;воробей птица;груша фрукт;трамвай транспорт;автобус транспорт;словарь книга;кларнет инструмент;акула рыба;карабин оружие;сосна дерево;чашка посуда;сапог обувь;сокол птица;сирень кустарник;молоток инструмент;комар насекомое')
DISJOINT = ('судья участник;новичок наставник;стажёр руководитель;зритель игрок;кассир охранник;победитель проигравший;соперник союзник;ученик преподаватель;член-жюри конкурсант;волонтёр организатор;пассажир водитель;гость хозяин;финалист выбывший;резервист основной-игрок;проверяющий кандидат;покупатель продавец;спонсор номинант;ребёнок взрослый;профессионал любитель;экскурсант экскурсовод')
# A rule describes a possible local procedure, not a universal world fact.
RULES = ('дождь идёт|тренировка отменена;свет горит|мастер на-месте;мост открыт|автобус идёт;билет действителен|вход разрешён;касса работает|билет продаётся;шлагбаум поднят|проезд разрешён;датчик активен|сигнал поступает;насос работает|вода течёт;зал свободен|репетиция состоится;печать стоит|заявка принята;курьер приехал|заказ выдаётся;ветер сильный|паром ходит;лифт работает|груз поднимают;сеть доступна|файл отправляется;замок заперт|индикатор горит;сирена звучит|смена закончена;бак полон|мотор включён;канал свободен|передача начинается;концерт отменён|деньги возвращают;заказ оплачен|товар отгружают')
TYPES = ['PROPERTY','MEMBER','HAS','RELATION','SAID','source','SUBSET','EXCLUDES','IF','clear','ambiguous','previous','change']

def atom(kind='PROPERTY',subject='',value='',neg=False,action=''):
    return dict(kind=kind,subject=subject,action=action,value=value,neg=neg)

def card(a,src='FACT',time=-1,speaker='',premise=None,ref=0):
    return dict(claim=a,premise=premise or atom(),source=src,speaker=speaker,
                time=time,ref=ref,missing=int(not a['subject']))

def generate(seed=SEED):
    rng=random.Random(seed)
    choose=lambda s:rng.choice(s.split())
    def state(neg):
        key=rng.choice(list(STATES))
        return atom('PROPERTY',choose(STATES[key]),key,neg)
    action_rng=random.Random(seed+1)
    action_pool=[]
    def person(kind,name,neg):
        if kind=='MEMBER': return atom(kind,name,choose(ROLES),neg)
        if kind=='HAS': return atom(kind,name,choose(ITEMS),neg)
        item=choose(ITEMS)
        offset=rng.randrange(len(VERBS.split()))
        if not action_pool:
            action_pool.extend(action_rng.sample(VERBS.split(),len(VERBS.split())))
        verb=action_pool.pop(offset%len(action_pool))
        if verb=='чинит' and item not in 'микрофон рация бинокль чемодан зонт фонарь велосипед фотоаппарат'.split():
            item=action_rng.choice('микрофон рация бинокль чемодан зонт фонарь велосипед фотоаппарат'.split())
        return atom(kind,name,item,neg,verb)
    def clock():
        return rng.randrange(6,23)*60+rng.choice([0,5,10,15,20,25,30,40,45,50,55])
    pools=[rng.sample(s.split(';'),16) for s in (CLASSES,DISJOINT,RULES)]
    seen=set()
    for g,kind in enumerate(TYPES):
        count=8 if kind=='change' else 16
        val_size=3 if g<9 else 4 if count==16 else 1
        for j in range(count):
            split='val' if j>=count-val_size else 'train'
            neg=bool(rng.getrandbits(1))
            gender=rng.randrange(2)
            names=PEOPLE[split][gender].split()
            name,other=rng.sample(names,2)
            t=clock() if rng.random()<.4 else -1
            # Fixed mode quotas preserve matching across new seeds.
            q=((g<4 and j not in (0,6,12,14))
               or (kind=='SAID' and j in (1,4,5,7,8,10,13,15))
               or (kind=='ambiguous' and (j%3==1 or j in (0,12)))
               or (kind=='previous' and j not in (0,3,6,9,12)))
            refs=[]
            if g<4:
                while True:
                    a=state(neg) if not g else person(kind,name,neg)
                    k=tuple(a.values())
                    if k not in seen: break
                seen.add(k)
                cards=[card(a,time=t)]
            elif kind in ('SAID','source'):
                a=state(neg) if j%2==0 else person(rng.choice(['MEMBER','HAS','RELATION']),other,neg)
                if kind=='source':
                    cards=[card(a,'RUMOR' if j%2==0 else 'REPORT',t,'' if j%2==0 else name)]
                else:
                    verb=choose('сказал сообщил написал заявил')+('а' if gender else '')
                    said=atom('SAID',name,'',bool(rng.getrandbits(1)),verb)
                    cards=[] if q or said['neg'] else [card(a,'REPORT',t,name)]
                    cards.append(card(said,'FACT',t,name,a,len(cards)))
            elif g in (6,7):
                s,v=pools[g-6][j].split()
                cards=[card(atom(kind,s,v))]
            elif kind=='IF':
                a,b=pools[2][j].split('|')
                cards=[card(atom('PROPERTY',*b.split(),neg),'CONDITION',
                            premise=atom('PROPERTY',*a.split(),bool(rng.getrandbits(1))))]
            elif kind=='change':
                a=state(neg)
                t,u=sorted(rng.sample(range(6*60,22*60,5),2))
                cards=[card(a,time=t),card(dict(a,neg=not neg),time=u)]
            else:
                pronoun='она' if gender else 'он'
                options=[name]
                cards=[]
                if kind=='clear':
                    cards.append(card(person('MEMBER',name,False)))
                elif kind=='ambiguous':
                    options=[name,other] if j%4!=0 else []
                    if not q and options:
                        role=choose(ROLES)
                        cards.extend(card(atom('MEMBER',n,role)) for n in options)
                a=person(rng.choice(['HAS','RELATION']),'' if kind=='ambiguous' else name,neg)
                refs=[dict(card=len(cards)+1,slot='claim.subject',status=kind,
                           pronoun=pronoun,candidates=options)]
                cards.append(card(a,time=t))
            yield dict(id=f'e{g*16+j+1:03}',split=split,mode='question' if q else 'statement',
                       group=kind,cards=cards,refs=refs)

def brief(a):
    return ('!' if a['neg'] else '')+' '.join(filter(None,[a['kind'][0],a['subject'] or '?',a['action'],a['value']]))

def show(c):
    t=c['time']
    prefix=f'{t//60}:{t%60:02} ' if t>=0 else ''
    if c['source']!='FACT':prefix+=c['source']+' '+c['speaker']+' '
    return prefix+(brief(c['premise'])+' => ' if c['premise']['subject'] else '')+brief(c['claim'])

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--seed',type=int,default=SEED)
    p.add_argument('--brief',action='store_true')
    args=p.parse_args()
    for r in generate(args.seed):
        if args.brief:
            print(r['id'],r['split'][0], '?' if r['mode']=='question' else '.',
                  *map(show,r['cards']), *(a['pronoun']+str(a['candidates']) for a in r['refs']))
        else: print(json.dumps(r,ensure_ascii=False))
