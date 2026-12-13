"""Verify every Russian paper can be read/searched in the running application."""
from collections import Counter
import json
from pathlib import Path
import time
import httpx

ROOT = Path(__file__).resolve().parents[1]
expected = json.loads((ROOT / 'data/corpus.json').read_text(encoding='utf-8'))
russian = [p for p in expected['papers'] if p.get('language') == 'ru']
checks, samples = [], []
started = time.perf_counter()
with httpx.Client(base_url='http://127.0.0.1:38018', trust_env=False, timeout=180) as client:
    response = client.get('/api/papers')
    response.raise_for_status()
    library = response.json()
    assert len(library['papers']) == library['total'] == 400
    assert sum(p.get('language') == 'ru' for p in library['papers']) == 200
    assert {p['id'] for p in library['papers']} == {p['id'] for p in expected['papers']}
    for i, paper in enumerate(russian, 1):
        response = client.get('/api/papers/' + paper['id'])
        response.raise_for_status()
        assert response.json() == paper
        response = client.post('/api/search', json={'message': paper['title'][:500], 'method': 'bm25', 'chunk_size': 256, 'paper_ids': [paper['id']]})
        response.raise_for_status()
        hits = response.json()['hits']
        assert hits and all(h['paper_id'] == paper['id'] for h in hits)
        known = {p['id']: p['text'] for p in paper['paragraphs']}
        assert all(h['paragraph_texts'][pid] == known[pid] for h in hits for pid in h['paragraph_ids'])
        checks.append({'id': paper['id'], 'title': paper['title'], 'read': 'passed', 'bm25': 'passed'})
        if i % 25 == 0:
            print(f'Read and BM25: {i}/200', flush=True)
    representatives = {}
    for paper in russian:
        representatives.setdefault(paper.get('domain', 'nlp'), paper)
    for domain, paper in representatives.items():
        for size in (256, 512, 1024):
            for method in ('dense', 'hybrid'):
                response = client.post('/api/search', json={'message': paper['title'][:500], 'method': method, 'chunk_size': size, 'paper_ids': [paper['id']]})
                response.raise_for_status()
                hits = response.json()['hits']
                assert hits and all(h['paper_id'] == paper['id'] for h in hits)
                samples.append({'domain': domain, 'paper_id': paper['id'], 'method': method, 'chunk_size': size, 'status': 'passed'})
        print(f'Dense/hybrid all sizes: {domain}', flush=True)
    metrics = client.get('/api/experiments').json()
    assert metrics['corpus_matches'] is False and metrics['corpus_note']
report = {'status': 'passed', 'corpus_sha256': expected['sha256'], 'library_count': 400,
          'russian_count': 200, 'languages': {'ru': 200, 'en': 200},
          'domains': dict(Counter(p.get('domain_name', 'NLP') for p in russian)),
          'all_russian_papers': checks, 'dense_hybrid_checks': samples,
          'historical_metrics_labeled': True, 'seconds': time.perf_counter()-started}
(ROOT / 'reports/multidomain-library-check.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print('All 200 Russian papers readable/searchable; dense/hybrid checked in 9 subject groups and all 3 chunk sizes.', flush=True)
