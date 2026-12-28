set -eu
app=${DIALOG_APP:-./nerve}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Each turn has its own expected output block, including the empty reset block.
awk -F ' [|] ' -v input="$tmp/in" '
    /^## / {n++; print "/reset" > input; print ""; next}
    !NF {next}
    NF!=2 || !n {exit 1}
    {print $1 > input; gsub(" / ", "\n", $2); print $2 "\n"}
    END {if(n!=30) exit 1}
' tests/dialogues.txt > "$tmp/expected"
"$app" dialog --trace < "$tmp/in" > "$tmp/actual"
diff -u "$tmp/expected" "$tmp/actual"

# Only count after exact agreement on prompts, answers, IDs and both slot names.
awk '
    FNR==NR {cmd[NR]=$1; next}
    /^$/ {turn++; next}
    /^(да|нет|неизвестно)$/ {
        if(cmd[turn+1]=="+") failed_fact++
        else {answer[$0]++; total++}
    }
    /^(Кто|Что): / {prompts++}
    /^= / {bindings++}
    END {
        printf "30 диалогов, верно %d (да %d, нет %d, неизвестно %d)\n", total, answer["да"], answer["нет"], answer["неизвестно"]
        printf "Переспросов %d, подстановок %d, сообщений без кандидата %d\n", prompts, bindings, failed_fact
    }
' "$tmp/in" "$tmp/actual"

# Protocol errors, cancellation and reset are outside the scored dialogues.
"$app" dialog > "$tmp/out" <<'END'
+ p Игорь:м спит
+ p Коля:м ест
? p он спит
+ p Виктор:м идёт
Игорь
? p он ест
/cancel
! #7 Коля Сева
+ p Игорь:ж спит
? p Коля ест
? p он ест
/reset
? p он ест
? p Коля ест
+ p Коля:м играет
? p он играет
/quit
? p Коля ест
END
diff -u - "$tmp/out" <<'END'
#1
#2
Кто: Игорь или Коля?
Ошибка: проверьте реплику
да
Кто: Игорь или Коля?
Ошибка: проверьте реплику
Ошибка: несовместимые метки
да
Кто: Игорь или Коля?
неизвестно
неизвестно
#1
да
END

# A full memory must preserve the first card and still accept corrections.
awk 'BEGIN {
    for(i=1;i<=257;i++) print "+ p X" i " ok"
    print "? p X1 ok\n? p X257 ok\n! #1 X1 Y\n? p Y ok\n? p X1 ok"
}' | "$app" dialog > "$tmp/out"
awk 'BEGIN {
    for(i=1;i<=256;i++) print "#" i
    print "Память заполнена\nда\nнеизвестно\n#1\nда\nнеизвестно"
}' > "$tmp/expected"
diff -u "$tmp/expected" "$tmp/out"

"$app" dialog > "$tmp/out" <<'END'
+ r Тарас:м взял весло
! взял вернул
? r он взял весло
? r он вернул весло
! #1 Тарас Паша:м
? r он вернул весло
? r Тарас вернул весло
END
diff -u - "$tmp/out" <<'END'
#1
#1
неизвестно
да
#1
да
неизвестно
END

# A possible participant cannot be discarded just because a different
# participant has both a known gender and a proof for the question.
"$app" dialog > "$tmp/out" <<'END'
+ p Дима:м ушел
+ p Саша пришел
? p он ушел
Саша
? p он ушел
Дима
/reset
+ p Мила:ж вернулась
+ p Женя ждет
+ p Женя читает
? p она вернулась
Женя
+ m Женя:м гость
? p она вернулась
? p он читает
/reset
+ p Валя дома
? p она дома
Валя
END
diff -u - "$tmp/out" <<'END'
#1
#2
Кто: Дима или Саша?
неизвестно
Кто: Дима или Саша?
да
#1
#2
#3
Кто: Мила или Женя?
неизвестно
#4
да
да
#1
Кто: Валя?
да
END

# Marked predicates, actions, classes and numbers never supply participants.
# A property may still fill a property gap.
"$app" dialog > "$tmp/out" <<'END'
+ p Фома:м спокоен:м
+ r Фома проверил билет
+ m Фома пилот:м
+ b пилот:м сотрудник:м
+ r Фома равно 7:м
? p он спокоен
? p Фома _
+ p Витя дежурит
? p он спокоен
Витя
/reset
+ p Тимур:м:врач занят
+ m Слава:врач стажёр
+ p Алекс:пациент ждёт
? p он:врач занят
Тимур
END
diff -u - "$tmp/out" <<'END'
#1
#2
#3
#4
#5
да
да
#6
Кто: Фома или Витя?
неизвестно
#1
#2
#3
Кто: Тимур или Слава?
да
END

# Several premises: every one is required, the missing one is named,
# a disputed one does not count, and a cycle of rules terminates.
"$app" dialog > "$tmp/out" <<'END'
+ if p Аня ушел & p Боря ушел > p Вера ушел
+ p Аня ушел
? p Вера ушел
+ p Боря ушел
? p Вера ушел
+ !p Боря ушел
? p Вера ушел
/reset
+ if p A x & p C x > p B x
+ if p B x & p C x > p A x
+ p C x
? p A x
END
diff -u - "$tmp/out" <<'END'
#2
#3
неизвестно
Не доказано: p Боря ушел
#4
да
#5
неизвестно
Не доказано: p Боря ушел
#2
#4
#5
неизвестно
Не доказано: p B x
END
echo "Правила с несколькими посылками: ok"

# A refuted premise is distinct from missing evidence. A conflict in the
# inline premise blocks the same rule in either order. No AND_PART is a fact.
"$app" dialog > "$tmp/out" <<'END'
+ if p шлюз открыт & p катер готов > p рейс разрешён
? p катер готов
+ p катер готов
+ !p шлюз открыт
? p рейс разрешён
+ p шлюз открыт
? p рейс разрешён
+ if p катер готов & p шлюз открыт > p путь свободен
? p путь свободен
+ !p рейс разрешён
? p рейс разрешён
/reset
+ if p ветер стих & !p море штормит & h команда карта > p поход начат
+ p ветер стих
+ !p море штормит
+ U h команда карта
? p поход начат
+ h команда карта
? p поход начат
! #7 карта компас
? p поход начат
END
diff -u - "$tmp/out" <<'END'
#2
неизвестно
#3
#4
неизвестно
Опровергнуто: p шлюз открыт
#5
неизвестно
Не доказано: p шлюз открыт
#7
неизвестно
Не доказано: p шлюз открыт
#8
нет
#3
#4
#5
#6
неизвестно
Не доказано: h команда карта
#7
да
#7
неизвестно
Не доказано: h команда карта
END

# Nested trees preserve proof IDs and the order of sibling branches, even
# after a cached query. A loop in a later conjunct needs independent support.
"$app" dialog --trace > "$tmp/out" <<'END'
+ if p лёд растаял & p трап опущен > p причал доступен
+ if p маяк горит & p причал доступен > p порт открыт
+ p маяк горит
+ p трап опущен
? p порт открыт
+ p лёд растаял
? p порт открыт
? p порт открыт
/reset
+ if p пол сухой & p зал свободен > p класс готов
+ if p пол сухой & p класс готов > p зал свободен
+ p пол сухой
? p класс готов
+ p зал свободен
? p класс готов
END
grep -qx '      Не доказано: p лёд растаял' "$tmp/out"
grep -qx '        Цикл через #2' "$tmp/out"
test "$(grep -c '^да$' "$tmp/out")" = 3
test "$(grep -c '^неизвестно$' "$tmp/out")" = 2
awk '/^да$/{n++} n==1 && NF' "$tmp/out" > "$tmp/branch"
diff -u - "$tmp/branch" <<'END'
да
#4 маяк горит и причал доступен ⇒ порт открыт
  #5 маяк горит
  #2 лёд растаял и трап опущен ⇒ причал доступен
    #7 лёд растаял
    #6 трап опущен
END

# Qualified negative evidence must not leak to another description,
# the unrestricted atom, or a rule whose premise lacks that description.
printf '%s\n' '+ ~снова !r Нина открыла окно' '? r Нина открыла окно' '? ~снова r Нина открыла окно' '? ~снова !r Нина открыла окно' '? ~вчера r Нина открыла окно' '+ if !r Нина открыла окно > p двор тихий' '? p двор тихий' '+ ~снова r Нина открыла окно' '? ~снова r Нина открыла окно' | "$app" dialog --manual > "$tmp/qualified"
grep -E '^(да|нет|неизвестно)$' "$tmp/qualified" > "$tmp/got"
printf '%s\n' неизвестно нет да неизвестно неизвестно неизвестно > "$tmp/want"
diff -u "$tmp/want" "$tmp/got"
