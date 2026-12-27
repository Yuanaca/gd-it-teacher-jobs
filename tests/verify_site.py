"""发布包必须只有网页及对应的两份 CSV。"""
import csv,json,re
from pathlib import Path
site=Path(__file__).resolve().parents[1]/'site'
assert {x.name for x in site.iterdir()} == {'index.html','2025年招聘回顾.csv','最新招聘.csv'}
doc=(site/'index.html').read_text('utf8')
match=re.search(r'<script type="application/json" id="data">(.*?)</script>',doc,re.S)
assert match and '__DATA__' not in doc
obj=json.loads(match.group(1))
assert len(obj['history'])==46 and sum(r['count'] for r in obj['history'])==57
assert any(s['status'].startswith('成功') for s in obj['sources'])
for r in obj['current']+obj['history']:
    assert r['url'].startswith('https://')
    assert not r.get('file') or r['file'].startswith('https://')
    if r['status'] in ('开放','即将开始'):
        assert r['verified'] or (r.get('machine') and r.get('category')=='social')
for name,key in [('2025年招聘回顾','history'),('最新招聘','current')]:
    with (site/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        assert len(list(csv.reader(f)))==1+len(obj[key])
print('已校验网站、明细、历史样本和报名状态。')
