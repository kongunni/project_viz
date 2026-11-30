
# PDF 문서 임베딩 인덱스 생성

import json
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from document_loader import load_documents

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
INDEX_PATH = BASE_DIR / "data" / "rag_index.json"

EMBEDDING_MODEL = "text-embedding-3-small"
BATCH_SIZE = 64


def main():
    client = OpenAI(
        api_key=os.environ["OPENAI_API_KEY"]
    )

    documents = load_documents()

    print(f"전체 청크: {len(documents)}개")

    if not documents:
        raise ValueError(
            "추출된 텍스트가 없습니다. PDF를 확인하세요."
        )

    records = []

    for start in range(0, len(documents), BATCH_SIZE):
        batch = documents[start:start + BATCH_SIZE]

        inputs = [
            (
                f"문서: {doc['title']}\n"
                f"내용: {doc['content']}"
            )
            for doc in batch
        ]

        response = client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=inputs,
        )

        embeddings = {
            item.index: item.embedding
            for item in response.data
        }

        for index, document in enumerate(batch):
            records.append({
                **document,
                "embedding": embeddings[index],
            })

        print(
            f"임베딩 완료: {len(records)}/{len(documents)}"
        )

    index_data = {
        "embedding_model": EMBEDDING_MODEL,
        "source_organization": "한국교육과정평가원",
        "documents": records,
    }

    INDEX_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 완료되기 전까지 기존 인덱스를 보존합니다.
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".json",
            dir=INDEX_PATH.parent,
            delete=False,
        ) as temp:
            temporary_path = Path(temp.name)
            json.dump(
                index_data,
                temp,
                ensure_ascii=False,
            )

        os.replace(temporary_path, INDEX_PATH)

    finally:
        if (
            temporary_path is not None
            and temporary_path.exists()
        ):
            temporary_path.unlink()

    print("RAG 인덱스 생성 완료")
    print(f"저장 위치: {INDEX_PATH}")


if __name__ == "__main__":
    main()
