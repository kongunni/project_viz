
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from database import get_connection, init_db

from app.ai.text_to_sql import (
    generate_sql,
    summarize_result,
)
from app.ai.rag import answer_with_rag
from app.ai.query_router import (
    classify_query,
    decompose_hybrid_query,
)
from app.ai.answer_synthesizer import synthesize_hybrid_answer

from app.services.sql_executor import (
    execute_sql,
    SQLValidationError,
)


# ============================================================
# FastAPI 설정
# ============================================================

app = FastAPI(
    title="VIZ API",
    description="Enterprise AI Assistant",
    version="0.4.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# ============================================================
# Request Models
# ============================================================

class AIQueryRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=500,
        description="ERP 데이터에 대한 자연어 질문",
    )


class RAGQueryRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=500,
        description="공개 업무 규정에 대한 자연어 질문",
    )


class ChatQueryRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=500,
        description="VIZ 통합 AI 챗봇 질문",
    )


# ============================================================
# Application Startup
# ============================================================

@app.on_event("startup")
def startup():
    init_db()


# ============================================================
# Basic API
# ============================================================

@app.get("/")
def root():
    return {
        "message": "VIZ API Server is running"
    }


@app.get("/api/health")
def health():
    return {
        "status": "healthy"
    }


# ============================================================
# ERP API
# ============================================================

@app.get("/api/departments")
def get_departments():
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                department_id,
                department_name
            FROM departments
            ORDER BY department_id
            """
        ).fetchall()

        return [dict(row) for row in rows]


@app.get("/api/expenses/summary")
def get_expense_summary(month: str = "2026-10"):
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                d.department_name,
                COUNT(e.expense_id) AS expense_count,
                COALESCE(SUM(e.amount), 0) AS total_amount
            FROM departments d
            LEFT JOIN employees emp
                ON d.department_id = emp.department_id
            LEFT JOIN expenses e
                ON emp.employee_id = e.employee_id
                AND substr(e.expense_date, 1, 7) = ?
            GROUP BY
                d.department_id,
                d.department_name
            ORDER BY total_amount DESC
            """,
            (month,),
        ).fetchall()

        return {
            "month": month,
            "data": [dict(row) for row in rows],
        }


# ============================================================
# Text-to-SQL API
# ============================================================

@app.post("/api/ai/query", tags=["AI"])
def ai_query(request: AIQueryRequest):
    try:
        # 1. 자연어 질문을 SQL로 변환
        sql = generate_sql(request.question)

        # 2. SQL 검증 및 실행
        data = execute_sql(sql)

        # 3. 조회 결과를 자연어로 요약
        answer = summarize_result(
            request.question,
            data,
        )

        return {
            "question": request.question,
            "sql": sql,
            "data": data,
            "answer": answer,
            "row_count": len(data),
        }

    except SQLValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc


# ============================================================
# RAG API
# ============================================================

@app.post("/api/ai/rag", tags=["AI"])
def rag_query(request: RAGQueryRequest):
    try:
        return answer_with_rag(request.question)

    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc


# ============================================================
# Integrated AI Chat API
# ============================================================

@app.post("/api/ai/chat", tags=["AI"])
def integrated_chat(request: ChatQueryRequest):

    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="질문을 입력해 주세요.",
        )

    try:
        # ----------------------------------------------------
        # STEP 1. 질문 분류
        # ----------------------------------------------------

        route = classify_query(question)

        # ----------------------------------------------------
        # STEP 2-A. SQL 라우팅
        # ----------------------------------------------------

        if route == "SQL":

            sql = generate_sql(question)

            data = execute_sql(sql)

            answer = summarize_result(
                question,
                data,
            )

            return {
                "question": question,
                "route": route,
                "answer": answer,
                "sql": sql,
                "data": data,
                "sources": [],
            }

        # ----------------------------------------------------
        # STEP 2-B. RAG 라우팅
        # ----------------------------------------------------

        if route == "RAG":

            rag_result = answer_with_rag(question)

            return {
                "question": question,
                "route": route,
                "answer": rag_result["answer"],
                "sql": None,
                "data": [],
                "sources": rag_result["sources"],
            }

        # ----------------------------------------------------
        # STEP 2-C. HYBRID 라우팅
        # ----------------------------------------------------

        if route == "HYBRID":

            # 1. 복합 질문 분해
            sub_questions = decompose_hybrid_query(
                question
            )

            sql_question = sub_questions["sql_question"]
            rag_question = sub_questions["rag_question"]

            # 2. ERP 데이터 조회
            sql = generate_sql(sql_question)

            data = execute_sql(sql)

            # 3. 공개 규정 문서 검색
            rag_result = answer_with_rag(
                rag_question
            )

            # 4. SQL + RAG 결과 통합
            combined_answer = synthesize_hybrid_answer(
                question=question,
                sql_question=sql_question,
                sql_data=data,
                rag_question=rag_question,
                rag_result=rag_result,
            )

            # 5. 통합 결과 반환
            return {
                "question": question,
                "route": route,
                "sub_questions": sub_questions,
                "answer": combined_answer,
                "sql": sql,
                "data": data,
                "sources": rag_result["sources"],
                "data_provenance": {
                    "erp": "Synthetic ERP SQLite database",
                    "policies": "KICE public policy documents",
                },
            }

        # ----------------------------------------------------
        # STEP 3. 지원하지 않는 라우팅 결과
        # ----------------------------------------------------

        raise ValueError(
            f"지원하지 않는 실행 경로입니다: {route}"
        )

    # ========================================================
    # Exception Handling
    # ========================================================

    except SQLValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
