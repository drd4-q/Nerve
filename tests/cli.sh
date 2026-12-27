set -eu
root=$PWD
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
app=$root/nerve
data=$root/train.jsonl
"$app" ask 'В 6 пломба цела.' 'В 8 пломба цела?' > out
grep -qx неизвестно out
printf 'state PROPERTY цела stable\nstate PROPERTY сухо volatile\n' > nerve.properties
"$app" ask 'В 6 пломба цела. В 7 поле сухо.' 'В 8 пломба цела?' 'В 8 поле сухо?' > out
grep -qx да out
grep -qx неизвестно out
echo 'state PROPERTY цела volatile' >> nerve.properties
code=0
"$app" ask 'Пломба цела.' 'Пломба цела?' 2>err || code=$?
test "$code" = 2
grep -q nerve.properties err
# The legacy hatch example assumes persistence between observations.
echo 'state PROPERTY открыт stable' > nerve.properties
"$app" test "$data"
"$app" train "$data"
grep -qx 'nerve1 1 1 2' nerve.profile
"$app" test "$data"
"$app" ask 'Мотор работает.' 'Мотор работает?' 'Мотор не работает?' > out
grep -qx да out
grep -qx нет out
grep -q '^#1 ' out
cp nerve.profile old
echo '{"id":"broken"}' > invalid
code=0
"$app" train invalid 2>err || code=$?
test "$code" = 2
cmp old nerve.profile
echo '{"id":"wrong","context":"","question":"Мотор работает?","answer":"да"}' > wrong
code=0
"$app" test wrong >out 2>err || code=$?
test "$code" = 1
grep -q неизвестно err

# Only the configuration changes between the first two runs.
text='Марс видит Юпитер. Юпитер видит Сатурн.'
"$app" ask "$text" 'Марс видит Сатурн?' >out
grep -qx неизвестно out
echo 'relation видит transitive' > nerve.properties
"$app" ask "$text" 'Марс видит Сатурн?' >out
grep -qx да out
echo 'relation приоритетнее asymmetric transitive' > nerve.properties
"$app" ask 'План1 приоритетнее план2. План2 приоритетнее план3.' 'План3 приоритетнее план1?' >out
grep -qx нет out
grep -q '^#1 .* → #2 ' out
for mode in 'transitive transitive' 'unknown' '' ; do
    echo "relation тест $mode" > nerve.properties
    code=0
    "$app" ask "$text" 'Марс видит Сатурн?' 2>err || code=$?
    test "$code" = 2
done
printf 'relation тест asymmetric\nrelation тест transitive\n' > nerve.properties
code=0
"$app" ask "$text" 'Марс видит Сатурн?' 2>err || code=$?
test "$code" = 2

cp "$root/nerve.properties" nerve.properties
check_number() {
    "$app" ask "$1" "$2" >out
    test "$(head -n1 out)" = "$3"
}
check_number 'Улица температура-с -2,50.' 'Улица ниже-с -2.49?' да
check_number 'Улица температура-с -2.50.' 'Улица выше-с -2,5?' нет
check_number 'Лёд температура-с -0.00.' 'Лёд температура-с +0?' да
check_number 'Трос длина-м 0.001.' 'Трос меньше-м 0,01?' да
check_number 'Трос масса-кг 2.' 'Трос меньше-м 5?' неизвестно
check_number 'Автобус вместимость 38.' 'Автобус вместимость-от 38?' да
check_number 'Автобус вместимость 38.' 'Автобус вместимость-до 37?' нет
check_number 'Кабина вместимость-до 15.' 'Кабина вместимость 14?' неизвестно
check_number 'Вес равно 2.4.5.' 'Вес меньше 5?' неизвестно
for config in 'number вес кг' 'number вес кг ?' 'number вес кг = extra' \
    'number вес кг =\nnumber вес м <' 'number вес кг =\nrelation вес asymmetric' \
    'relation вес asymmetric\nnumber вес кг <'; do
    printf '%b\n' "$config" > nerve.properties
    code=0
    "$app" ask 'Груз вес 3.' 'Груз вес 3?' 2>err || code=$?
    test "$code" = 2
done

# The same rule syntax is available via the small text parser.
cp "$root/nerve.properties" nerve.properties
rule='Если склад открыт и товар принят, то выдача разрешена.'
"$app" ask "$rule Склад открыт." 'Выдача разрешена?' >out
grep -qx неизвестно out
grep -qx '  Не доказано: p товар принят' out
"$app" ask "$rule Товар не принят. Склад открыт." 'Выдача разрешена?' >out
grep -qx неизвестно out
grep -qx '  Опровергнуто: p товар принят' out
"$app" ask "$rule Склад открыт. Товар принят." 'Выдача разрешена?' >out
diff -u - out <<'END'
да
#2 склад открыт и товар принят ⇒ выдача разрешена
  #3 склад открыт
  #4 товар принят
END
