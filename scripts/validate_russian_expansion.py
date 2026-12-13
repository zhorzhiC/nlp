"""Check complete source provenance and uniqueness for the 200 Russian papers."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.corpus import load_corpus, normalized, digest

corpus = load_corpus()
assert digest({k: v for k, v in corpus.items() if k != 'sha256'}) == corpus['sha256']
russian = [p for p in corpus['papers'] if p.get('language') == 'ru']
assert len(corpus['papers']) == 400 and len(russian) == 200
assert len({p['id'] for p in corpus['papers']}) == 400
assert len({re.sub(r'\W+', '', p['title'].casefold()) for p in russian}) == 200
paragraph_ids = [p['id'] for paper in corpus['papers'] for p in paper['paragraphs']]
assert len(paragraph_ids) == len(set(paragraph_ids))
baseline = json.loads((ROOT / 'data/evaluation_baseline/corpus.json').read_text(encoding='utf-8'))
current = {p['id']: p for p in corpus['papers']}
assert all(current[p['id']] == p for p in baseline['papers'])
for paper in russian:
    source = ROOT / paper.get('source_text', paper.get('source_pdf', ''))
    assert source.is_file() and hashlib.sha256(source.read_bytes()).hexdigest() == paper['source_sha256']
    if paper.get('source_text'):
        lines = source.read_text(encoding='utf-8-sig').splitlines()
        assert len(paper['paragraphs']) == sum(bool(normalized(line)) for line in lines)
        for paragraph in paper['paragraphs']:
            assert paragraph['text'] == normalized(lines[paragraph['source_line'] - 1])
        assert sum(len(p['text']) for p in paper['paragraphs']) > 3000
    assert paper['url'].startswith('https://') and paper['abstract'] and paper['paragraphs']
report = {'status': 'passed', 'papers': 400, 'russian': 200, 'english': 200,
          'corpus_sha256': corpus['sha256'], 'unique_titles_and_ids': True,
          'original_qasper_unchanged': True, 'source_checksums': 'passed', 'complete_text_lines': 'passed',
          'russian_domains': dict(Counter(p.get('domain_name', 'NLP') for p in russian))}
(ROOT / 'reports/russian-expansion-validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=2))
