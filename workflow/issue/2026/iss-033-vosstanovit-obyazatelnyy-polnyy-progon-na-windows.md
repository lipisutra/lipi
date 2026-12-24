# Восстановить обязательный полный прогон на Windows

- Created: 2026-11-27
- Updated: 2026-12-24
- Status: open
- Kind: bug

## Observation

В [CI тега v1.4.2](https://github.com/lipisutra/lipi/actions/runs/46048297483) полный набор на Windows дал 101 падение и 59 ошибок выполнения на Python 3.9, 109 падений и 44 ошибки выполнения на 3.x. Среди причин — окончания строк, кодировка, недопустимые имена файлов и запуск дочерних процессов.

## Что проверено

На теге `v1.6.0` полный набор прошёл на Windows с
[Python 3.9](https://github.com/lipisutra/lipi/actions/runs/51604889884/job/159502467591)
и [актуальным Python](https://github.com/lipisutra/lipi/actions/runs/51604889884/job/159502468039).
В новой матрице убран допуск `continue-on-error`. Полный набор остаётся
на актуальном Python. На 3.9 обязательны запуск CLI, кодировка и проверки
[ISS-032](iss-032-crlf-v-chistom-klone-i-puti.md).

## Критерий закрытия

Оба обязательных задания Windows проходят в GitHub Actions по новой матрице.
Ошибка в любом из них блокирует выпуск. Для веток, pull request и `v1`
остаются быстрые проверки.
