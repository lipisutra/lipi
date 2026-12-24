# D6 пропускает ошибочные цели covers внутри каталога description

- Created: 2026-12-24
- Updated: 2026-12-24
- Status: closed
- Closed: 2026-12-24
- Result: D6 проверяет `covers` в отдельном, вложенном и совпадающем с `docs` каталоге `description` один раз на страницу.
- Kind: friction

## Observation

В Lipi 1.5.1 [D6](../../../docs/ru/codes.md#d6) пропускает битую связь,
если страница с `covers` находится в каталоге `description`. При совпадении
`description` и `docs` пропускается весь каталог. Достаточно одной языковой
редакции. Случай с переводами описан в [ISS-039](iss-039-d6-propuskaet-oshibochnye-celi-covers-v.md).

## Как воспроизвести

1. В `lipi.json` записать `{"workflow":null,"docs":"docs","description":"docs/development"}`.
   Создать `docs/README.md` с заголовком и ссылкой на `development/README.md`.
   В `docs/development/README.md` под заголовком поместить
   `<!-- covers: docs/README.md#missing -->`. Якорь `missing` нигде не объявлять.
2. Выполнить `lipi check`. Код возврата 0, ошибок и предупреждений нет.
3. Перенести строку с `covers` в `docs/README.md`. Теперь код возврата 1,
   D6 сообщает об отсутствующем якоре.
4. Задать `"description":"docs"` и повторить проверку. Код возврата снова 0.

## Критерий завершения

[Правила приложения](../../../docs/ru/rules.md#project-type) описывают
`covers` в пользовательской справке. Проекты также ставят эту связь
в описании системы. По [ADR-023](../../adr/adr-023-resheniya-v-sreze-po-svyazyam-covers.md)
в шагах 2–4 ожидается код 1 и одна ошибка D6 на строке связи. То же
правило действует для `description` вне `docs`. После исправления цели
проверка проходит во всех вариантах.
