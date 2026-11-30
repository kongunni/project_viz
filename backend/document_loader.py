
# PDF 텍스트 추출 및 청킹

import re 
from pathlib import Path
import pymupdf as fitz

BASE_DIR = Path(__file__).resolve().parent
DOCUMENT_DIR = BASE_DIR / "data" / "documents"

CHUNK_SIZE = 900
CHUNK_OVERLAP = 150


def normalize_text(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_text(text: str) -> list[str]:
    if not text:
        return []

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))

        if end < len(text):
            boundary = text.rfind(
                "\n", start + CHUNK_SIZE // 2, end
            )
            if boundary > start:
                end = boundary

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        start = max(start + 1, end - CHUNK_OVERLAP)

    return chunks


def load_documents() -> list[dict]:
    if not DOCUMENT_DIR.exists():
        raise FileNotFoundError(
            f"PDF 폴더가 없습니다: {DOCUMENT_DIR}"
        )

    pdf_files = sorted(DOCUMENT_DIR.glob("*.pdf"))

    if not pdf_files:
        raise FileNotFoundError(
            "documents 폴더에 PDF 파일이 없습니다."
        )

    records = []

    for pdf_path in pdf_files:
        print(f"읽는 중: {pdf_path.name}")

        with fitz.open(pdf_path) as pdf:
            for page_index, page in enumerate(pdf):
                text = normalize_text(
                    page.get_text("text", sort=True)
                )

                for chunk_index, chunk in enumerate(
                    split_text(text)
                ):
                    records.append({
                        "id": (
                            f"{pdf_path.stem}"
                            f":p{page_index + 1}"
                            f":c{chunk_index + 1}"
                        ),
                        "title": pdf_path.stem,
                        "filename": pdf_path.name,
                        "page": page_index + 1,
                        "content": chunk,
                    })

    return records


if __name__ == "__main__":
    documents = load_documents()
    print(f"추출된 청크: {len(documents)}개")
    for document in documents[:3]:
        print(
            document["title"],
            document["page"],
            document["content"][:100],
        )
