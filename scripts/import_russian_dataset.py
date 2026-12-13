"""Select 197 full papers from a pinned scientific summarization dataset."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.corpus import normalized

LOCK = json.loads((ROOT / 'data/russian_dataset.lock.json').read_text(encoding='utf-8'))
CACHE = ROOT / 'data/raw/russian_dataset'
DOMAINS = {'chemistry': 'Химия', 'economics': 'Экономика', 'history': 'История', 'it': 'Информатика',
           'journalism': 'Журналистика', 'law': 'Право', 'linguistics': 'Лингвистика', 'medicine': 'Медицина'}

def fetch(entry):
    path = entry['path']
    target = CACHE / path
    if target.exists():
        body = target.read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/{LOCK['repository']}/{LOCK['commit']}/{quote(path)}"
        for attempt in range(4):
            try:
                response = requests.get(url, timeout=30)
                response.raise_for_status()
                body = response.content
                break
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(attempt + 1)
    actual = hashlib.sha1(b'blob ' + str(len(body)).encode() + b'\0' + body).hexdigest()
    if actual != entry['sha']:
        raise ValueError(f'Source checksum mismatch: {path}')
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(body)
    return path, body.decode('utf-8-sig')

def prepare():
    # Round-robin domains; shortest complete papers first, to keep local indexing practical.
    groups = {domain: sorted([f for f in LOCK['files'] if f['path'].startswith(f'dataset/{domain}/') and f['path'].endswith('/text.txt') and f['size'] >= 6000], key=lambda f: (f['size'], f['path'])) for domain in DOMAINS}
    selected = []
    while any(groups.values()):
        for domain in DOMAINS:
            if groups[domain]:
                selected.append(groups[domain].pop(0)['path'].rsplit('/', 1)[0])
    wanted = [f for f in LOCK['files'] if f['path'].rsplit('/', 1)[0] in selected]
    contents = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for number, (path, text) in enumerate(pool.map(fetch, wanted), 1):
            contents[path] = text
            if number % 30 == 0:
                print(f'Downloaded {number}/{len(wanted)} verified text files', flush=True)
    papers = []
    seen_titles, seen_texts = set(), set()
    excluded = []
    for folder in selected:
        if len(papers) == 197:
            break
        title = normalized(contents[folder + '/name.txt'])
        abstract = normalized(contents[folder + '/abstract.txt'])
        text = contents[folder + '/text.txt']
        domain, local_id = folder.split('/')[1:3]
        identifier = f'ru-summarization-{domain}-{local_id}'
        paragraphs = []
        for line_no, line in enumerate(text.splitlines()):
            line = normalized(line)
            if line:
                paragraphs.append({'id': f'{identifier}:l{line_no + 1}', 'section': 'Полный текст', 'text': line, 'source_line': line_no + 1})
        body = normalized(text)
        title_key = re.sub(r'\W+', '', title.casefold())
        text_key = hashlib.sha256(body.encode()).hexdigest()
        if title_key in seen_titles or text_key in seen_texts:
            excluded.append({'path': folder, 'reason': 'duplicate title or full text'})
            continue
        letters = re.findall(r'[^\W\d_]', body)
        cyrillic_ratio = len(re.findall('[А-Яа-яЁё]', body)) / max(len(letters), 1)
        if len(body) < 3000 or cyrillic_ratio < .6:
            excluded.append({'path': folder, 'reason': 'short or insufficiently Russian text'})
            continue
        seen_titles.add(title_key)
        seen_texts.add(text_key)
        source = f"https://github.com/{LOCK['repository']}/tree/{LOCK['commit']}/{quote(folder)}"
        papers.append({'id': identifier, 'title': title, 'abstract': abstract, 'split': 'supplement', 'language': 'ru',
                       'domain': domain, 'domain_name': DOMAINS[domain], 'url': source,
                       'source_dataset': LOCK['repository'], 'source_revision': LOCK['commit'],
                       'source_text': f'data/raw/russian_dataset/{folder}/text.txt',
                       'source_sha256': hashlib.sha256((CACHE / folder / 'text.txt').read_bytes()).hexdigest(),
                       'metadata_note': 'Dataset supplies title, abstract and full text; separate author/year fields are not supplied.',
                       'extraction': 'Original dataset text lines, whitespace normalized; figures and table images are not indexed.',
                       'paragraphs': paragraphs})
    target = ROOT / 'data/supplements/russian_multidomain.json'
    if len(papers) != 197:
        raise ValueError(f'Only {len(papers)} valid unique papers')
    target.write_text(json.dumps({'version': 'russian-multidomain-197-v1', 'selection': 'Round-robin 8 domains, ascending full-text byte length >=6000, then path; skip duplicates, texts <3000 characters, Cyrillic ratio <0.6', 'excluded': excluded, 'papers': papers}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'added': len(papers), 'domains': {d: sum(p['domain'] == d for p in papers) for d in DOMAINS}, 'words': sum(len(p['text'].split()) for a in papers for p in a['paragraphs'])}, ensure_ascii=False), flush=True)

if __name__ == '__main__':
    prepare()
