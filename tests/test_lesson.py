import asyncio
from decimal import Decimal

from .factories import (
    AMOUNT,
    add_lesson,
    create_lesson,
    get_balances,
    get_charges,
    get_lessons,
    lesson_passed,
)

N = 12


async def test_race_create_overlapping_lesson(session_factory, seeded):
    barrier = asyncio.Barrier(N)
    results = await asyncio.gather(
        *[add_lesson(session_factory, seeded, barrier) for _ in range(N)],
        return_exceptions=True,
    )

    errors = [r for r in results if isinstance(r, Exception)]
    assert not errors, errors
    assert results.count(True) == 1
    assert results.count(False) == N - 1

    tutor_id, student_id = seeded
    async with session_factory() as db:
        lessons = await get_lessons(db, tutor_id, student_id)
        assert len(lessons) == 1


async def test_race_lesson_passed(session_factory, seeded):
    async with session_factory() as db:
        tutor_id, student_id = seeded
        lesson_id = await create_lesson(db, tutor_id, student_id)
    results = await asyncio.gather(
        *[lesson_passed(session_factory, lesson_id, tutor_id) for _ in range(10)],
        return_exceptions=True,
    )

    errors = [r for r in results if isinstance(r, Exception)]
    assert not errors, errors
    assert results.count(True) == 1
    assert results.count(False) == 9

    async with session_factory() as db:
        assert await get_balances(db, tutor_id, student_id) == (
            Decimal("0.00"),
            -AMOUNT,
        )
        assert len(await get_charges(db, lesson_id)) == 1
