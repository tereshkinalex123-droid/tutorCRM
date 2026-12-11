# Известные ограничения и технический долг

## Платежи
- Истёкшие Stripe-сессии: повторная ссылка заблокирована до ручной отмены
  (в `create_checkout_session` остался комментарий «дописать логику с истекшей ссылкой»)
- Возвраты: только через ADJUSTMENT, нет REFUNDED-сценария; статус FAILED не используется
- Нет отмены и редактирования платежа через API
- Гонка в POST /payments/ закрыта индексом, но без красивого 409
  (в `create_checkout_session` IntegrityError переводится в `PaymentAlreadyExistsError`,
  в `POST /payments/` отдельной обработки нет)
- Предоплата через Stripe без занятия не поддерживается
- Вызов Stripe синхронный (блокирует event loop)
- Несовпадение суммы в webhook только логируется, `PaymentWebhookMismatchError`
  импортируется в роутер, но не используется
- `DELETE /payments/{id}` удаляет платёж без компенсации баланса

## Занятия (хвосты №4)
Защита от пересечений и двойного списания работает и покрыта тестами
(`test_race_create_overlapping_lesson`, `test_race_lesson_passed`). Остаётся:

1. `status` принимается в `LessonCreate` (через `LessonBase`) и в `LessonUpdate`: занятие
   можно создать или перевести в COMPLETED через POST/PATCH без списания баланса.
   Эндпоинта, который вызывает `MoneyService.lesson_passed`, в `routers/lessons.py` нет.
2. `routers/lessons.py`: GET и DELETE используют `HTTPException` вместо `LessonNotFoundError`;
   `delete_lesson` в crud делает `commit`, что противоречит решению «commit только в роутере».
3. `cruds/lessons.py` импортирует `services.students` без префикса `app.*`.
4. Миграции с нуля на пустой БД не проверены (`alembic upgrade head`); `downgrade()` в
   `5adf1fc672e3` пустой (`pass`).
5. Контрольные эксперименты не зафиксированы: без `FOR UPDATE` и без exclusion constraint
   тесты должны краснеть.
6. `get_lesson_for_update` делает `JOIN` со `Student`, поэтому `FOR UPDATE` блокирует и строку
   студента; при необходимости сузить через `of=Lesson`.

## Общее
- `mypy app`: в `schemas/lesson.py` не импортирован `Lesson` в аннотации `LessonResponse.from_model`.
  Проверить запуском.
- `ERROR_STATUS` в `main.py` не содержит `TutorNotFoundError` и `PaymentWebhookMismatchError`
- Опечатка в префиксе роутера: `/calender`
- Импорты в тестах непоследовательны: `test_lesson.py` и `test_concurrency.py` берут
  `from factories import ...`, а `conftest.py` и `test_constraints.py` используют `tests.factories`
- Уведомления не реализованы

## Календарь (производительность)
- Частичный индекс `ix_tasks_incomplete_tutor` календарём не используется: календарь не фильтрует по `is_completed`. Он выбран по замерам списка незавершённых задач, которые шумные (разница между запусками от 0.02 до 1 мс). Решение оставить не подтверждено
- Даты периодов в `benchmark_calendar.py` и `explain_analyze_check.py` зашиты (`2026-10-27` и далее), а данные `seed_bench` генерируются от текущей даты. При повторном наполнении в другой день периоды могут не совпасть с данными
- Узкое место сценария: время ORM и Pydantic-маппинга, а не SQL. Для года SQL по урокам около 2 мс, полное время около 44 мс. Следующая оптимизация касается ограничения периода и маппинга, а не индексов. Дашборд из №5 ещё не сделан
