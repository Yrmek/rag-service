import datetime
import asyncpg
from loguru import logger

from app.config import settings


async def fetch_admission_scores_context(target_year: int | None, target_specialty: str | None) -> str:
    current_year = datetime.datetime.now().year
    db_context = ""

    logger.info(f"[Postgres] specialty={target_specialty!r} year={target_year}")

    try:
        conn = await asyncpg.connect(settings.postgres_url)
    except Exception as e:
        logger.error(f"[Postgres] connection error: {e}")
        return "В данный момент официальная база данных недоступна."

    try:
        if target_year and target_year < current_year:
            if target_specialty:
                sql = """
                    SELECT year, program, budget_min, paid_min
                    FROM admission_scores_yearly
                    WHERE program ILIKE $1 AND year = $2;
                """
                rows = await conn.fetch(sql, f"%{target_specialty}%", target_year)
            else:
                sql = """
                    SELECT year, program, budget_min, paid_min
                    FROM admission_scores_yearly
                    WHERE year = $1;
                """
                rows = await conn.fetch(sql, target_year)

            if rows:
                db_context = f"=== ИСТОРИЧЕСКИЕ ПРОХОДНЫЕ БАЛЛЫ (ИТОГИ {target_year} ГОДА) ===\n"
                db_context += "\n".join(
                    f"Специальность: {r['program']} | Бюджет: {r['budget_min']} | Платное: {r['paid_min']}"
                    for r in rows
                )
            else:
                db_context = f"Данные за {target_year} год не найдены."
        else:
            if target_specialty:
                sql = """
                    SELECT recorded_at, program, budget_min, paid_min
                    FROM admission_scores_snapshots
                    WHERE program ILIKE $1 AND year = $2
                    ORDER BY recorded_at DESC
                    LIMIT 5;
                """
                rows = await conn.fetch(sql, f"%{target_specialty}%", current_year)
            else:
                sql = """
                    SELECT DISTINCT ON (program) recorded_at, program, budget_min, paid_min
                    FROM admission_scores_snapshots
                    WHERE year = $1
                    ORDER BY program, recorded_at DESC;
                """
                rows = await conn.fetch(sql, current_year)

            if rows:
                db_context = f"=== ТЕКУЩАЯ ПРИЕМНАЯ КАМПАНИЯ ({current_year} ГОД) - ПОСЛЕДНИЕ ОБНОВЛЕНИЯ ===\n"
                db_context += "\n".join(
                    f"Время: {r['recorded_at'].strftime('%d.%m.%Y %H:%M')} | Специальность: {r['program']} | Бюджет: {r['budget_min']} | Платное: {r['paid_min']}"
                    for r in rows
                )
            else:
                db_context = "Актуальных данных по текущей приемной кампании пока нет."

    except Exception as e:
        logger.error(f"[Postgres] query error: {e}")
        db_context = "Произошла ошибка при чтении данных из базы."
    finally:
        await conn.close()

    return db_context
