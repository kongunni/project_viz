
import json
import os
from typing import Literal

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

RouteType = Literal["SQL", "RAG", "HYBRID"]


def get_client():
    return OpenAI(
        api_key=os.environ["OPENAI_API_KEY"]
    )


def classify_query(question: str) -> RouteType:
    """
    질문을 SQL, RAG, HYBRID 중 하나로 분류합니다.
    """

    system_prompt = """
You are the query router for VIZ.

Classify the user's question into exactly one route.

SQL:
Questions that require actual ERP database records:
budgets, expenses, employees, departments, amounts,
statistics, rankings, and spending ratios.

RAG:
Questions about regulations, responsibilities,
procedures, policies, or document-based explanations.

HYBRID:
Questions requiring BOTH ERP records and
information from policy documents.

Rules:
- Mentioning "budget" does not automatically mean SQL.
- A question about budget-manager duties is RAG.
- A question about department spending and budget
  execution regulations together is HYBRID.
- Do not confuse synthetic ERP data with KICE documents.

Return JSON only:
{"route": "SQL" | "RAG" | "HYBRID"}
"""

    response = get_client().chat.completions.create(
        model=MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": question,
            },
        ],
    )

    content = response.choices[0].message.content

    if not content:
        raise ValueError("질문 분류 결과가 비어 있습니다.")

    result = json.loads(content)
    route = result.get("route")

    if route not in ("SQL", "RAG", "HYBRID"):
        raise ValueError(
            f"지원하지 않는 질문 분류 결과: {route}"
        )

    return route


def decompose_hybrid_query(question: str) -> dict:
    """
    HYBRID 질문을 ERP 조회용 질문과
    규정 검색용 질문으로 분해합니다.
    """

    system_prompt = """
You are a query decomposition assistant for VIZ.

The user asks a question requiring both:
1. Synthetic ERP database records.
2. Public policy documents from KICE.

Split the question into two independent Korean questions.

sql_question:
- Ask only for data that can be retrieved from ERP.
- Preserve the user's department and date constraints.
- Prefer aggregate amounts, budget, spending,
  remaining budget and execution ratio when
  the user asks for spending status.
- Do not ask about regulations.

rag_question:
- Ask only about policy-document information.
- Focus on relevant rules, procedures, controls,
  and approval requirements.
- Do not ask for ERP department spending records.
- Do not claim KICE policies apply to the ERP company.

Do not invent dates, departments, or facts.

Return JSON only:
{
  "sql_question": "...",
  "rag_question": "..."
}
"""

    response = get_client().chat.completions.create(
        model=MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": question,
            },
        ],
    )

    content = response.choices[0].message.content

    if not content:
        raise ValueError("질문 분해 결과가 비어 있습니다.")

    result = json.loads(content)

    sql_question = result.get("sql_question")
    rag_question = result.get("rag_question")

    if not isinstance(sql_question, str) or not sql_question.strip():
        raise ValueError("SQL 하위 질문이 생성되지 않았습니다.")

    if not isinstance(rag_question, str) or not rag_question.strip():
        raise ValueError("RAG 하위 질문이 생성되지 않았습니다.")

    return {
        "sql_question": sql_question.strip(),
        "rag_question": rag_question.strip(),
    }
