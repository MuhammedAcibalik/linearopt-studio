"""Summarize matched D/E JSONL files; never count missing/invalid pairs as success."""
import argparse,csv,json,statistics
from collections import defaultdict
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('files',nargs='+',type=Path);p.add_argument('--csv',type=Path,required=True);p.add_argument('--json',type=Path,required=True);a=p.parse_args()
    by=defaultdict(dict); groups=defaultdict(list);pairs=[]
    for f in a.files:
        for line in f.read_text().splitlines():
            r=json.loads(line);key=(f.name,r['case'],r.get('budget_s'),r['repeat'])
            if r['variant'] in by[key]:raise ValueError('duplicate pair arm')
            by[key][r['variant']]=r
    for (file,case,budget,repeat),pair in sorted(by.items(),key=lambda x:str(x[0])):
        d,e=pair.get('D',{}),pair.get('E',{})
        valid_input=(d.get('hash') is not None and d.get('hash')==e.get('hash') and d.get('budget_s')==e.get('budget_s') and d.get('cpu')==e.get('cpu') and d.get('as_limit')==e.get('as_limit') and d.get('python')==e.get('python'))
        if not valid_input or 'error' in d or 'error' in e:status='incomplete'
        elif d.get('valid') and e.get('valid'):status='improved' if e['key']<d['key'] else 'regressed' if e['key']>d['key'] else 'equal'
        elif e.get('valid'):status='new_plan'
        elif d.get('valid'):status='lost_plan'
        else:status='both_no_plan'
        row=dict(file=file,case=case,budget_s=budget,repeat=repeat,status=status,hash=d.get('hash'),old_key=d.get('key'),new_key=e.get('key'),same_plan=bool(d.get('plan_sha256') and d.get('plan_sha256')==e.get('plan_sha256')),same_all_kpis=bool(d.get('values') and d.get('values')==e.get('values')))
        for field in ('wall_s','cpu_s','rss_mib','product_geometry_s','plan_json_bytes','patterns'):
            row['old_'+field]=d.get(field);row['new_'+field]=e.get(field)
        pairs.append(row);groups[(case,budget)].append(row)
    summary=[]
    for (case,budget),rows in groups.items():
        s=dict(case=case,budget_s=budget,pairs=len(rows),statuses={k:sum(r['status']==k for r in rows) for k in sorted({r['status'] for r in rows})})
        valid=[r for r in rows if r['status'] in ('improved','equal','regressed')]
        for field in ('wall_s','cpu_s','rss_mib','product_geometry_s','plan_json_bytes','patterns'):
            matched=[r for r in valid if r['old_'+field] is not None and r['new_'+field] is not None]
            if matched:
                old=statistics.median(r['old_'+field] for r in matched);new=statistics.median(r['new_'+field] for r in matched)
                s['old_'+field]=old;s['new_'+field]=new;s[field+'_change_pct']=(new/old-1)*100 if old else None
        summary.append(s)
    counts={k:sum(r['status']==k for r in pairs) for k in sorted({r['status'] for r in pairs})}
    paired=[r for r in pairs if r['status'] in ('improved','equal','regressed')]
    total={field:{'old':sum(r['old_'+field] for r in paired),'new':sum(r['new_'+field] for r in paired)} for field in ('wall_s','cpu_s')}
    out=dict(pair_count=len(pairs),counts=counts,same_plan=sum(r['same_plan'] for r in pairs),same_all_kpis=sum(r['same_all_kpis'] for r in pairs),totals=total,groups=summary)
    with a.csv.open('x',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(pairs[0]));w.writeheader();w.writerows(pairs)
    a.json.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
