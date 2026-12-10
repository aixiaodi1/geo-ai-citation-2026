#!/usr/bin/env python3
"""重算《豆包、DeepSeek、千问各信哪些网站？》报告里的数字。

只读 data/ 下的 CSV，重算 tables/by_tier.csv（各类网站的搜到、引用和搜到后引用的比例）、
tables/first_week_mentions.csv（第一周的提及）和 tables/summary.csv 里的汇总数，
再和 tables/ 下发布的数逐格比对；有一格对不上就报错退出。

用法：在本仓库根目录运行 `python recompute.py`（Python 3.8 及以上，只用标准库）。
"""
import csv
import re
import sys
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLATFORMS = ['豆包', 'DeepSeek', '千问']
CODE = {'豆包': 'doubao', 'DeepSeek': 'deepseek', '千问': 'qwen'}
NAME = {v: k for k, v in CODE.items()}
CITE = ['DeepSeek', '千问']  # 逐条标注引用来源的平台；豆包的角标几乎只挂权威信源，不算引用
TIERS = ['A级', 'B级', '实体确权', 'C级', '其他']


def read(rel):
    with open(ROOT / rel, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def f1(v):
    """保留一位小数；两边一样近时取大的（与发布时用的 JavaScript toFixed 相同）。"""
    return '' if v is None else str(Decimal(v).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))


def pct(a, b):
    return a / b * 100 if b else None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


mismatches = []


def check(label, got, published):
    got, published = str(got), str(published)
    mark = '一致' if got == published else f'不一致（发布的是 {published}）'
    if got != published:
        mismatches.append(label)
    print(f'  {label}: {got}  {mark}')


# ---------- 来源：每条回答搜到了哪些网站、哪些被标成正文引用 ----------
answers = read('data/source_answers.csv')
links = read('data/source_links.csv')
by_answer = defaultdict(list)
for row in links:
    by_answer[row['answer_key']].append(row)

S = {p: {'all': 0, 'visible': 0, 'links': 0, 'cited': 0,
         'cand_all': Counter(), 'cand_vis': Counter(), 'cite_vis': Counter()} for p in PLATFORMS}
site_hits = defaultdict(lambda: {'hit': 0, 'vis': 0, 'cited': 0})  # (平台, 网站) -> 回答数
douyin_visible_links = douyin_visible_cited = 0
doubao_links, doubao_cited = Counter(), Counter()  # 豆包看得到角标的回答：各级链接出现几次、挂了几次角标
for a in answers:
    p, rows = a['platform'], by_answer.get(a['answer_key'], [])
    visible = a['citation_visible'] == '是'
    s = S[p]
    s['all'] += 1
    s['visible'] += visible
    s['links'] += len(rows)
    s['cited'] += sum(r['cited'] == '是' for r in rows)
    for t in TIERS:
        mine = [r for r in rows if r['tier'] == t]
        if mine:
            s['cand_all'][t] += 1
        if visible:
            if mine:
                s['cand_vis'][t] += 1
            if any(r['cited'] == '是' for r in mine):
                s['cite_vis'][t] += 1
    for site in {r['site'] for r in rows}:
        h = site_hits[(p, site)]
        h['hit'] += 1
        if visible:
            h['vis'] += 1
            h['cited'] += any(r['cited'] == '是' for r in rows if r['site'] == site)
    if p == '豆包' and visible:
        dy = [r for r in rows if r['site'] in ('iesdouyin.com', 'douyin.com')]
        douyin_visible_links += len(dy)
        douyin_visible_cited += sum(r['cited'] == '是' for r in dy)
        for r in rows:
            doubao_links[r['tier']] += 1
            doubao_cited[r['tier']] += r['cited'] == '是'

print('by_tier.csv：各类网站的搜到、引用和搜到后引用的比例（DeepSeek、千问各算一遍再取平均）')
published = {r['tier']: r for r in read('tables/by_tier.csv')}
for t in TIERS:
    rc = mean([pct(S[p]['cand_vis'][t], S[p]['visible']) for p in CITE])
    ri = mean([pct(S[p]['cite_vis'][t], S[p]['visible']) for p in CITE])
    got = {
        'searched_pct_deepseek_qwen': f1(rc),
        'cited_pct_deepseek_qwen': f1(ri),
        'ccr_deepseek_qwen': f1(ri / rc * 100),
        'ccr_deepseek': f1(pct(S['DeepSeek']['cite_vis'][t], S['DeepSeek']['cand_vis'][t])),
        'ccr_qwen': f1(pct(S['千问']['cite_vis'][t], S['千问']['cand_vis'][t])),
        **{f'searched_pct_all_{CODE[p]}': f1(pct(S[p]['cand_all'][t], S[p]['all'])) for p in PLATFORMS},
    }
    print(f' {t}')
    for col, value in got.items():
        check(col, value, published[t][col])

# ---------- 提及：首周（第 0 周）不带企业名的回答里，提没提到这家企业 ----------
mentions = read('data/mention_answers.csv')
first = [m for m in mentions if m['week'] == '0']
parts = {p: [m['mentioned'] == '是' for m in first if m['platform'] == p] for p in PLATFORMS}
per_company = []
for company in sorted({m['company'] for m in first}):
    mine = [m for m in first if m['company'] == company]
    rates = [mean([m['mentioned'] == '是' for m in mine if m['platform'] == p]) for p in PLATFORMS]
    per_company.append(mean(rates) * 100)
ordered = sorted(per_company)
zero = sum(v == 0 for v in per_company)
got2 = {
    'first_week_answers': len(first),
    **{f'first_week_answers_{CODE[p]}': len(parts[p]) for p in PLATFORMS},
    **{f'ndr_{CODE[p]}': f1(pct(sum(parts[p]), len(parts[p]))) for p in PLATFORMS},
    'ndr_overall': f1(mean([sum(parts[p]) / len(parts[p]) for p in PLATFORMS]) * 100),
    'companies': len(per_company),
    'zero_mention_companies': zero,
    'zero_mention_pct': f1(pct(zero, len(per_company))),
    'company_median': f1(ordered[len(ordered) // 2]),
    'company_mean': f1(mean(per_company)),
}
print('\nfirst_week_mentions.csv：第一周不带企业名的回答里，企业被提到的比例')
published2 = {r['metric']: r['value'] for r in read('tables/first_week_mentions.csv')}
for metric, value in got2.items():
    check(metric, value, published2[metric])

# ---------- 汇总数 ----------
sites = read('data/sites.csv')
got3 = {
    'answers_total': len(answers),
    'links_total': len(links),
    'cited_links_deepseek_qwen': sum(S[p]['cited'] for p in CITE),
    'doubao_visible_douyin_links': douyin_visible_links,
    'doubao_visible_douyin_cited': douyin_visible_cited,
    'sites_total': len({r['site'] for r in links}),
    'companies': len({m['company'] for m in mentions}),
    'companies_with_later_weeks': len({m['company'] for m in mentions if m['week'] != '0'}),
    'doubao_visible_cited_links': sum(doubao_cited.values()),
}
TIER_CODE = {'A': 'A级', 'B': 'B级', 'E': '实体确权', 'C': 'C级', 'X': '其他'}
for code, t in TIER_CODE.items():
    got3[f'doubao_visible_links_{code}'] = doubao_links[t]
    got3[f'doubao_visible_cited_{code}'] = doubao_cited[t]
    got3[f'doubao_visible_cited_pct_{code}'] = f1(pct(doubao_cited[t], doubao_links[t]))
for p in PLATFORMS:
    got3[f'answers_{CODE[p]}'] = S[p]['all']
    got3[f'citation_visible_{CODE[p]}'] = S[p]['visible']
    got3[f'links_{CODE[p]}'] = S[p]['links']
    got3[f'avg_links_{CODE[p]}'] = f1(S[p]['links'] / S[p]['all'])
for p in CITE:
    got3[f'cited_links_{CODE[p]}'] = S[p]['cited']
print('\nsummary.csv：其他汇总数')
for row in read('tables/summary.csv'):
    metric = row['metric']
    named = re.fullmatch(r'(doubao|deepseek|qwen)_(.+)_(searched_pct_all|cited_pct_visible)', metric)
    if named:
        p, site, kind = NAME[named[1]], named[2], named[3]
        h = site_hits[(p, site)]
        value = f1(pct(h['hit'], S[p]['all'])) if kind == 'searched_pct_all' else f1(pct(h['cited'], h['vis']))
    elif metric in got3:
        value = got3[metric]
    else:
        print(f'  {metric}: {row["value"]}  {row["recomputable"]}')
        continue
    check(metric, value, row['value'])

# 网站分级清单：每个网站在各平台被几条回答搜到、在看得到引用标注的回答里被几条引用。
bad_sites = 0
for r in sites:
    for p in PLATFORMS:
        h = site_hits.get((p, r['site']), {'hit': 0, 'cited': 0})
        if str(h['hit']) != r[f'{CODE[p]}_searched'] or str(h['cited']) != r[f'{CODE[p]}_cited']:
            bad_sites += 1
if bad_sites or len(sites) != got3['sites_total']:
    mismatches.append('sites.csv')
print(f'\n网站分级清单：{len(sites)} 个网站，与明细对不上的格子 {bad_sites} 个')

if mismatches:
    print(f'\n有 {len(mismatches)} 处对不上：{"、".join(mismatches)}')
    sys.exit(1)
print('\n全部一致。')
