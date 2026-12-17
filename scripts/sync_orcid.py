"""Generate a public works page from ORCID. No credentials or private data."""
import argparse
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

ORCID = '0009-0008-9834-7358'
ROOT = Path(__file__).resolve().parent.parent

def value(obj):
    return str((obj or {}).get('value') or '')

def extract(payload):
    if not isinstance(payload.get('group'), list):
        raise ValueError('Unexpected ORCID response')
    works = []
    seen = set()
    for group in payload['group']:
        public = [w for w in group.get('work-summary', []) if str(w.get('visibility') or '').strip().lower() == 'public']
        if not public:
            continue
        w = max(public, key=lambda x: int(x.get('display-index') or 0))
        title = value((w.get('title') or {}).get('title'))
        if not title:
            continue
        ids = (w.get('external-ids') or {}).get('external-id') or []
        doi = next((i.get('external-id-value', '').strip().lower() for i in ids
                    if i.get('external-id-type', '').lower() == 'doi'
                    and str(i.get('external-id-relationship') or '').strip().lower() == 'self'
                    and re.fullmatch(r'10\.\d{4,9}/\S+', i.get('external-id-value', '').strip())), '')
        key = doi or str(w.get('put-code') or title)
        if key in seen:
            continue
        seen.add(key)
        date = w.get('publication-date') or {}
        year = value(date.get('year'))
        month = value(date.get('month'))
        day = value(date.get('day'))
        date_text = '-'.join(x for x in (year, month, day) if x)
        works.append({'title': title, 'type': (w.get('type') or 'work').replace('-', ' ').title(),
                      'date': date_text, 'doi': doi})
    return sorted(works, key=lambda w: (w['date'], w['title']), reverse=True)

def render(works, updated):
    esc = html.escape
    cards = []
    for w in works:
        link = ''
        if w['doi']:
            href = 'https://doi.org/' + quote(w['doi'], safe='/')
            link = f'<p><a href="{esc(href, quote=True)}">DOI: {esc(w["doi"])}</a></p>'
        cards.append(f'<article><h2>{esc(w["title"])}</h2><p>{esc(w["type"])} · {esc(w["date"] or "Date not listed")}</p>{link}</article>')
    listing = '\n'.join(cards) or '<p>No public works are currently listed. Consult the ORCID record directly.</p>'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Research outputs | Olajide Hammed Abolade</title><meta name="description" content="Public research works from the ORCID record of Olajide Hammed Abolade"><link rel="canonical" href="https://olajidehammed.github.io/works.html"><style>body{{margin:0;background:#f6f8f6;color:#182f39;font:16px/1.6 system-ui,sans-serif}}main{{max-width:880px;margin:auto;padding:28px 20px 60px}}a{{color:#126b60;overflow-wrap:anywhere}}article{{background:white;border:1px solid #dce5e1;border-radius:10px;padding:18px 22px;margin:14px 0}}h2{{font-size:1.1rem;line-height:1.4}}p{{margin:.5em 0}}.note{{color:#526871;font-size:.9rem}}</style></head><body><main><p><a href="./">← Academic portfolio</a></p><h1>Public research outputs</h1><p>Olajide Hammed Abolade · <a href="https://orcid.org/{ORCID}">ORCID {ORCID}</a></p><p class="note">Public works listed by ORCID. Software, preprints and journal articles are distinct output types; inclusion is not proof of peer review. For manuscripts under consideration and project context, see the academic portfolio.</p><p class="note">Record snapshot: {esc(updated)} · {len(works)} works</p>{listing}</main></body></html>\n'''

def self_test():
    def work(title, visibility, index, doi):
        return {'title': {'title': {'value': title}}, 'visibility': visibility, 'display-index': index,
                'type': 'software', 'publication-date': {'year': {'value': '2026'}},
                'external-ids': {'external-id': [{'external-id-type': 'doi', 'external-id-relationship': 'SELF', 'external-id-value': doi}]}}
    public = work('<script>bad</script>', 'public', '2', '10.5281/zenodo.123')
    old = work('older duplicate', 'PUBLIC', '1', '10.5281/zenodo.123')
    private = work('private test record', 'private', '3', '10.5281/zenodo.456')
    public['external-ids']['external-id'][0]['external-id-relationship'] = 'self'
    limited = work('limited test record', 'limited', '4', '10.5281/zenodo.789')
    unknown = work('unknown test record', None, '5', '10.5281/zenodo.999')
    data = {'group': [{'work-summary': [old, public, private]}, {'work-summary': [public]}, {'work-summary': [private, limited, unknown]}]}
    result = extract(data)
    assert len(result) == 1 and result[0]['doi'] == '10.5281/zenodo.123'
    page = render(result, 'test')
    assert '&lt;script&gt;bad&lt;/script&gt;' in page and '<script>' not in page
    assert 'private test record' not in page and 'older duplicate' not in page
    assert 'limited test record' not in page and 'unknown test record' not in page
    assert len(extract({'group': [{'work-summary': [old]}]})) == 1
    print('PASS: public-only filtering, preferred record, deduplication, escaped HTML and DOI link')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        request = Request(f'https://pub.orcid.org/v3.0/{ORCID}/works', headers={'Accept': 'application/vnd.orcid+json', 'User-Agent': 'AcademicPortfolioSync/1.0'})
        with urlopen(request, timeout=45) as response:
            payload = json.loads(response.read())
        works = extract(payload)
        if not works:
            raise RuntimeError('No public works returned; refusing to replace existing page')
        out = ROOT / 'docs' / 'works.html'
        temp = out.with_suffix('.tmp')
        temp.write_text(render(works, datetime.now(timezone.utc).date().isoformat()), encoding='utf-8')
        temp.replace(out)
        print(f'Generated {out.name}: {len(works)} public works')
