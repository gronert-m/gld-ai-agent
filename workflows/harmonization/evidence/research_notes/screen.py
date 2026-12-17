"""Screen GLD code, using the local sample path or a JSONL path passed as argv[1]."""
import json, re, sys
from collections import defaultdict, Counter
from pathlib import Path

default = Path(__file__).resolve().parents[4] / 'gld-ai-agent/gld_do_parser/data/corpus/gld_blocks_sample.jsonl'
records = list(map(json.loads, Path(sys.argv[1] if sys.argv[1:] else default).read_text().splitlines()))
assert {x['commit'] for x in records} == {'29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca'}
blocks = defaultdict(lambda: defaultdict(list))
for x in records:
    blocks[x['document_id']][x['name']].append(x)
series = defaultdict(dict)
for doc, entries in blocks.items():
    row = next(iter(entries.values()))[0]
    years = series[row['country'], row['survey'].upper()]
    rank = (int(row['study_version'][1:]), int(row['harmonization_version'][1:]), doc)
    years[row['year']] = max(rank,years.get(row['year'],()))
targets = """weight hhid pid urban age male marital school literacy educy educat7 educat_isced lstatus empstat industry_orig occup_orig wage_no_compen unitwage whours contract healthins socialsec union njobs""".split()
def classify(block, name):
    code = re.sub(r'/\*.*?\*/', '',block['raw_text'],flags=re.S)
    code = re.sub(r'^\s*\*.*|//.*', '',code,flags=re.M)
    values = re.findall(r'^\s*(?:gen(?:erate)?|replace)\s+(?:(?:byte|float|int|double|long|str\d+)\s+)?'+name+r'\s*=\s*(.+)$',code,flags=re.M)
    if not values:
        return 'other'
    if all(s.strip() in ('.','""') for s in values):
        return 'blank'
    return 'expression'
counts = Counter()
pairs = []
for key, years in sorted(series.items()):
    for y,z in zip(sorted(years), sorted(years)[1:]):
        pairs.append((key,y,z))
        left, right = [blocks[years[t][-1]] for t in (y,z)]
        changes = []
        for name in targets:
            if any(len(side[name]) != 1 or side[name][0]['parse_status']!='parsed' for side in (left,right)):
                counts['unpaired'] += 1
                continue
            a,b = left[name][0],right[name][0]
            kinds = classify(a,name),classify(b,name)
            label = 'identical' if a['raw_text']==b['raw_text'] else 'different'
            counts[label,kinds] += 1
            if set(kinds) == {'blank','expression'}:
                changes.append(('+' if kinds[0]=='blank' else '-')+name)
        print(key,y,z, *changes)
print(len(blocks),'files',len({k[0] for k in series}),'economies',len(series),'series',len(pairs),'pairs',len({k for k,y,z in pairs}),'repeated series',len({k[0] for k,y,z in pairs}),'repeated economies',sum(z==y+1 for k,y,z in pairs),'one-year gaps')
print(len(targets),'targets',counts)
