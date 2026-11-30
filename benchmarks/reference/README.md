# Поля дополнительной серии

Все 15 раскладок доступны в трёх вариантах. Архив и исходные файлы сохранены побайтно. Результаты по каждому полю собраны в [таблице](comparison.csv).

- [inputs](inputs/) содержит те же поля, награды и цены с удалённым ORDER для запуска поиска и сравнения версий.
- [original](original/) содержит исходные файлы с заданными ORDER из [reference.rar](reference.rar).
- [solutions](solutions/) содержит лучшие проверенные ORDER и верхние границы.
- [submission](submission/) содержит отчёты о проверке исходных ORDER.
- [proof](proof/) содержит протоколы точного поиска, входы для его запуска и сохранённую очередь для ref10.txt.

Для поля [50.txt](inputs/50.txt) ранее была получена граница 2307. Точный максимум **2301** подтверждён поиском. Для [ref10.txt](inputs/ref10.txt) найдено **9600** при доказанном потолке **9690**. В архиве используется имя ref10.txt.

~~~sh
python solver.py benchmarks/reference/inputs/50.txt --seconds 10 -o result-50.txt
python solver.py benchmarks/reference/inputs/ref10.txt --seconds 10 -o result-ref10.txt
python solver.py benchmarks/reference/solutions/50.txt
python solver.py benchmarks/reference/solutions/ref10.txt
~~~

Первые две команды запускают поиск. Последние две пересчитывают фактический балл сохранённых маршрутов. Для повторения доказательного поиска по 50.txt можно собрать ядро на C и передать ему исходный проверенный маршрут полной сборки через скрипт native_proof.py. Бюджет 330 секунд выделяется каждому из двух направлений.

~~~sh
cc -O3 scripts/native/threshold.c -o threshold
python scripts/native_proof.py benchmarks/reference/proof/input/50.txt runs/proof-50 --exe ./threshold --seconds 330
~~~

Для продолжения перебора по ref10.txt скопируйте [контрольную точку](proof/ref10_split.json) в рабочую папку и передайте копию скрипту split_proof.py. После исключения всех путей стоимостью до 209 включительно в сохранённой очереди остались префиксы для проверки стоимости 210.

~~~sh
python scripts/split_proof.py benchmarks/reference/proof/input/ref10.txt ref10_split.json --exe ./threshold --initial-floor 209 --seconds 300
~~~
