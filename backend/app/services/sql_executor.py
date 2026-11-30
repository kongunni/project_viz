# 포트폴리오 MVP용 방어 계층 
# 실제 사내 시스템에서는 사용자별 권한, 쿼리 비용 제한, 감사 로그, 별도 격리 환경 등이 추가 필요
import sqlite3
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from database import DB_PATH


ALLOWED_SCHEMA = {
    "departments": {
        "department_id",
        "department_name",
    },
    "employees": {
        "employee_id",
        "employee_name",
        "department_id",
    },
    "budgets": {
        "budget_id",
        "department_id",
        "budget_month",
        "budget_amount",
    },
    "expenses": {
        "expense_id",
        "employee_id",
        "expense_date",
        "category",
        "description",
        "amount",
    },
}

MAX_ROWS = 100

FORBIDDEN_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.Union,
    exp.Intersect,
    exp.Except,
    exp.Subquery,
    exp.With,
    exp.CTE,
    exp.Into,
)


class SQLValidationError(Exception):
    pass


def validate_sql(sql: str) -> str:
    try:
        statements = sqlglot.parse(
            sql, read="sqlite"
        )
    except ParseError as exc:
        raise SQLValidationError(
            "SQL 문법을 해석할 수 없습니다."
        ) from exc

    if len(statements) != 1:
        raise SQLValidationError(
            "하나의 SQL 문장만 허용합니다."
        )

    statement = statements[0]

    if not isinstance(statement, exp.Select):
        raise SQLValidationError(
            "SELECT 쿼리만 허용합니다."
        )

    for node in statement.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SQLValidationError(
                "허용되지 않은 SQL 구문입니다."
            )

    # MVP에서는 중첩 SELECT를 제한합니다.
    selects = list(statement.find_all(exp.Select))
    if len(selects) != 1:
        raise SQLValidationError(
            "중첩 SELECT는 지원하지 않습니다."
        )

    tables = list(statement.find_all(exp.Table))

    if not tables:
        raise SQLValidationError(
            "조회 대상 테이블이 없습니다."
        )

    for table in tables:
        if table.name not in ALLOWED_SCHEMA:
            raise SQLValidationError(
                f"허용되지 않은 테이블: {table.name}"
            )

        if table.db or table.catalog:
            raise SQLValidationError(
                "외부 데이터베이스 참조는 금지됩니다."
            )

    # 실제 컬럼 접근은 SQLite authorizer에서도 검증합니다.
    return statement.sql(dialect="sqlite")


def execute_sql(sql: str) -> list[dict]:
    safe_sql = validate_sql(sql)

    if not DB_PATH.exists():
        raise SQLValidationError(
            "ERP 데이터베이스가 없습니다."
        )

    uri = f"{DB_PATH.resolve().as_uri()}?mode=ro"

    conn = sqlite3.connect(
        uri,
        uri=True,
        timeout=3,
    )
    conn.row_factory = sqlite3.Row

    def authorizer(action, arg1, arg2, db, source):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK

        if action == sqlite3.SQLITE_READ:
            allowed_columns = ALLOWED_SCHEMA.get(
                arg1, set()
            )
            if arg2 in allowed_columns:
                return sqlite3.SQLITE_OK

        if action == sqlite3.SQLITE_FUNCTION:
            allowed_functions = {
                "sum",
                "count",
                "avg",
                "min",
                "max",
                "round",
                "ifnull",
                "coalesce",
                "nullif",
                "strftime",
                "substr",
            }
            if (arg2 or "").lower() in allowed_functions:
                 return sqlite3.SQLITE_OK

        return sqlite3.SQLITE_DENY

    conn.set_authorizer(authorizer)

    # 긴 쿼리를 중단하기 위한 실행 예산
    conn.set_progress_handler(
        lambda: 1, 100000
    )

    try:
        cursor = conn.execute(safe_sql)
        rows = cursor.fetchmany(MAX_ROWS + 1)

        if len(rows) > MAX_ROWS:
            raise SQLValidationError(
                "조회 결과가 100행을 초과했습니다."
            )

        return [dict(row) for row in rows]

    except sqlite3.DatabaseError as exc:
        raise SQLValidationError(
            f"SQL 실행 실패: {exc}"
        ) from exc

    finally:
        conn.close()
