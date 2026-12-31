"""Corpus-specific Russian morphology and spoken time normalization, no ID filters."""
import json,re
from collections import defaultdict
from pathlib import Path
from generate import PEOPLE,ITEMS,ROLES,STATES,CLASSES,DISJOINT,VERBS,RULES

ROOT=Path(__file__).resolve().parent
CLOCK=re.compile(r'''(?x)
\b(?:в\s+)?(?:
\d{1,2}:\d\d |
без\s+(?:пяти|десяти|двадцати|четверти)\s+(?:час|семь|восемь|десять|одиннадцать|двенадцать) |
(?:четверть|половине|(?:пять|десять|двадцать)\s+минут)\s+(?:первого|второго|третьего|четвертого|пятого|седьмого|восьмого|одиннадцатого|двенадцатого) |
(?:три|четыре|шесть|семь|восемь|девять|одиннадцать|полдевятого)(?:\s+(?:часа|часов|двадцать(?:\s+пять)?))?(?=\s+(?:утра|дня|вечера|пополудни))
)(?:\s+(?:утра|дня|вечера|пополудни))?\b''')
def forms(words):
    result=set()
    for word in words.lower().replace('ё','е').split():
        result.add(word)
        stem=(word[:-1] if word.endswith(tuple('аяьй')) else word)
        result.update(stem+s for s in 'а я ы и о е у ю ом ем ой ей ами ями ам ям ов ев ах ях'.split())
    return result
names=forms(' '.join(' '.join(x) for x in PEOPLE.values())+'льва петра льв петр')
objects=forms(' '.join([ITEMS,*STATES.values(),ROLES,CLASSES.replace(';',' '),DISJOINT.replace(';',' '),
    *[a.split()[0] for a in RULES.replace(';','|').split('|')]]))
objects.update('пловцов оружию воробьи проигравших продавцом проверяющих новичкам замке собак касиров стажеров деревьев перевдчик повором термса фонрая архитектоы спорстменами птциы конкурсаннт игрокм волонтра зоннт акаунт сумок'.split())
verbs=set(VERBS.replace('ё','е').split()+ 'держыт упаковывет пакупает ищит забирал проверял фотографирует'.split())
states=set('открыт закрыт откыт заперт запертт отперт работает работал горит горел погасшим включен выключен активен актиен неактивен'.split())
def skeleton(text,wide=False):
    text=CLOCK.sub(' ВРЕМЯ ',text.lower().replace('ё','е'))
    tokens=re.findall('[а-яА-Я0-9]+',text)
    out=[]
    for w in tokens:
        if w in names: w='ИМЯ'
        elif w in objects: w='ПРЕДМЕТ'
        elif wide:
            if w in verbs: w='ДЕЙСТВИЕ'
            elif w in states: w='СОСТОЯНИЕ'
            elif w in ('она','он','нее','него'): w='МЕСТ'
            elif w in ('был','была','было','были'): w='был'
            elif w in ('то','же','ведь','а','ну','да','уж','еще','уже','вот','точно'): continue
            elif w in ('сказала','сказал','заявил','заявила','написала','сообщила','сообщяла','сообщал','сообщала','говорила','говорил'): w='РЕЧЬ'
        out.append(w)
    return ' '.join(out)

DROP=set('ВРЕМЯ был в на как так именно это с вовсе тоже случайно уже все еще раз сам сама ну точно до ли только'.split())
def key(text,mode):
    normalized=skeleton(text,mode!='base')
    if mode=='compact':
        return ' '.join(w for w in normalized.split() if w not in DROP)
    return normalized

def groups(rows,mode):
    g=defaultdict(list)
    for r in rows: g[key(r['text'],mode)].append(r['id'])
    return {k:sorted(v) for k,v in g.items() if len(v)>1}

def audit(rows):
    return {mode:groups(rows,mode) for mode in ('base','wide','compact')}

def load():
    return sorted([json.loads(l) for split in ('train','val')
                   for l in (ROOT/(split+'.jsonl')).read_text().splitlines()],key=lambda x:x['id'])

def report(rows):
    before=json.loads((ROOT/'audit-before.json').read_text())
    prior=audit([dict(id=k,text=t) for k,t in before.items()])
    after=audit(rows)
    current={r['id']:r['text'] for r in rows}
    lines=['# Повторы конструкций в 200 репликах','',
           'Сравнивается текущий текст без предыдущей реплики и знаков препинания. Разные вопросительные знаки не создают разные скелеты. Учитываются словесные записи часов, падежи и часть опечаток. Словарь ограничен этим корпусом.','',
           '1. base заменяет имена, предметы, названия ролей и время.',
           '2. wide также обобщает действия, речь, состояния, личные местоимения и часть частиц.',
           '3. compact дополнительно убирает время, связки и служебные слова из DROP. Это поиск кандидатов на похожесть, а не синтаксический анализ.','',
           'Повторы считаются отдельно для каждого режима. Складывать числа между режимами нельзя.','',
           '| Режим | Групп до | Групп после |','|---|---:|---:|']
    for mode,g in prior.items():
        lines.append(f'| {mode} | {len(g)} | {len(after[mode])} |')
    for mode,g in prior.items():
        lines+=['',f'## {mode}','']
        if not g: lines.append('Совпадений до правки не было.')
        for k,ids in g.items():
            lines+=['',f'### `{k}`','','| ID | До | После |','|---|---|---|']
            lines.extend(f'| {i} | {before[i]} | {current[i]} |' for i in ids)
    (ROOT/'skeletons.md').write_text('\n'.join(lines)+'\n')
    (ROOT/'skeletons.tsv').write_text('id\tbase\twide\tcompact\n'+''.join(
        i+'\t'+'\t'.join(key(t,m) for m in after)+'\n' for i,t in sorted(current.items())))
    for mode,g in after.items():
        print(mode,len(prior[mode]),'->',len(g),g)
    return after

if __name__=='__main__':
    report(load())
