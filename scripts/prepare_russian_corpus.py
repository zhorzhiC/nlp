"""Extract publisher text blocks, with PDF page provenance, into a supplement."""
import hashlib
import json
from pathlib import Path
import re
import sys
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.corpus import normalized

SOURCES = [
    ("bertscore-ru-2025", "BERTScore для русского языка", ["Е. П. Бручес", "Д. Т. Батурова", "И. Ю. Бондаренко"], 2025, "10.15514/ISPRAS-2025-37(3)-10", 147, "Труды ИСП РАН, т. 37, вып. 3, с. 147–158"),
    ("sentiment-relations-2021", "Применение языковых моделей в задаче извлечения оценочных отношений", ["Н. Л. Русначенко"], 2021, "10.15514/ISPRAS-2021-33(3)-14", 199, "Труды ИСП РАН, т. 33, вып. 3, с. 199–222"),
    ("multilevel-nlp-2023", "Разноуровневая обработка естественного языка для интеллектуального поиска и анализа текстов", ["И. В. Смирнов"], 2023, "10.14357/20718594230109", 90, "Искусственный интеллект и принятие решений, № 1, с. 90–99"),
]

def extract():
    papers = []
    for key, title, authors, year, doi, first_page, journal in SOURCES:
        path = ROOT / f"data/raw/russian/{key}.pdf"
        document = pymupdf.open(path)
        paragraphs = []
        for page_no, page in enumerate(document):
            # Native PDF block order preserves columns; do not interleave by y.
            for block_no, block in enumerate(page.get_text("blocks")):
                if block[6] != 0:
                    continue
                text = normalized(re.sub(r"([а-яёА-ЯЁ])-\s*\n\s*([а-яёА-ЯЁ])", r"\1\2", block[4]))
                if len(text) < 25 or text.startswith(("Труды ИСП РАН, том", "Rusnachenko N.L.", "Бручес Е.П., Батурова", "ИСКУССТВЕННЫЙ ИНТЕЛЛЕКТ И ПРИНЯТИЕ")):
                    continue
                paragraphs.append({"id": f"ru-{key}:page{page_no + 1}:b{block_no}", "section": f"PDF, страница {page_no + 1}", "text": text, "pdf_page": page_no + 1})
        first_text = " ".join(p["text"] for p in paragraphs[:20])
        match = re.search(r"Аннотация\.\s*(.*?)\s*Ключевые слова", first_text)
        if not match or len(paragraphs) < 10:
            raise ValueError(f"Incomplete extraction: {key}")
        papers.append({"id": f"ru-{key}", "title": title, "abstract": match[1], "authors": authors,
                       "year": year, "doi": doi, "journal": journal, "language": "ru", "split": "supplement",
                       "url": f"https://doi.org/{doi}", "source_pdf": path.relative_to(ROOT).as_posix(),
                       "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "extraction": "PyMuPDF 1.26.6 native text blocks; whitespace and Cyrillic line hyphenation normalized; tables/formulas may lose layout",
                       "paragraphs": paragraphs})
    target = ROOT / "data/supplements/russian.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps({"version": "russian-nlp-1", "papers": papers}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Extracted {len(papers)} Russian papers, {sum(len(p['paragraphs']) for p in papers)} text blocks")

if __name__ == "__main__":
    extract()
