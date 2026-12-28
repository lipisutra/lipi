# Граф структуры пропускает covers в описании системы и переводах

- Created: 2026-12-28
- Updated: 2026-12-28
- Status: closed
- Closed: 2026-12-28
- Result: В Lipi 1.9.0 граф учитывает прямые связи `covers` из описания системы и всех редакций. Во всех трёх конфигурациях видны четыре связи, охват T2 и `structure.stale` сохранён.
- Kind: request

## Observation

В Lipi 1.7.0 и 1.8.0 [D6](../../../docs/ru/codes.md#d6) проверяет цель
`covers` в описании системы, а срез показывает связанное решение. В графе
`check --structure` эта связь теряется. То же происходит в переводах.

## Как воспроизвести или где встретилось

1. Подключить соседа `core` с `read: ["decisions"]` и четырьмя принятыми ADR.
   Задать `"docs": "docs"` и `"description": "docs/development"`.
2. В `docs/README.md` сослаться на `development/README.md` и указать
   `<!-- covers: core::ADR-004 -->`. На второй странице указать
   `<!-- covers: core::ADR-001, core::ADR-002, core::ADR-003 -->`.
3. В `lipi check --structure --format json` видно одно ребро `covers`
   вместо четырёх. Без ключа `description` видны все четыре, при
   `"description": "docs"` пропадают все.

## Критерий завершения

Во всех трёх конфигурациях граф содержит четыре прямые связи и узлы
на обоих концах. Пересечение каталогов не удваивает связи. T2 и
`structure.stale` сохраняют прежний охват по [ADR-026](../../adr/adr-026-yavnye-svyazi-covers-v-grafe-struktury.md).
