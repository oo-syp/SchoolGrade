# Белорусский перевод SchoolGrade и SchoolTest (2.0)

SchoolGrade: перевод на уровне страницы (static/i18n.js, общий с SchoolTest).
- `extract.py` собирает строки интерфейса в `sg_strings.json`, `sg_srv.json`, `srv2.json`.
- Переводы лежат построчно в `be/b0–b5.txt`, `be/srv.txt`, `be/srv2.txt` (строка N = строка N списка; `-` — не переводить),
  новые строки и фразы — `be/extra.tsv`.
- `python3 mkbe.py` пишет `SchoolGrade/schoolgrade/static/i18n_be.js` (SG_BE и фразы SG_BE_P).
- Справка: `node mkhelp.js help.js help_be.js` (тексты в `be/help/h0–h3.txt`).

SchoolTest: словарь `SchoolTest/schooltest/static/be.tsv` (русский<TAB>белорусский). Строки 2.0 переведены
из `st_miss.json` (`be/st/s0–s2.txt`). Сервер отдаёт словарь и фразы в /i18n_be.js.

Не переводятся: введённые данные, отметки (прим., зач. и т. п. — это значения), содержание
психодиагностических методик, файлы Excel, которые формирует сервер.
