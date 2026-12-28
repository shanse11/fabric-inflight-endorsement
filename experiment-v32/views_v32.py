"""Read the published tables by named factors, with no simulator dependency."""
import csv


def read(name):
    with open(name+'.csv') as f:
        return list(csv.DictReader(f))


decisions=read('decisions')
stats=read('results_summary')
pairs=read('paired_diffs')
for i,row in enumerate(decisions):
    row.update(g=stats[2*i],b=stats[2*i+1],pair=pairs[i],ok=row['passed']=='True')


def select(experiment, **kw):
    return [r for r in decisions if r['experiment']==experiment
            and all(r[k]==str(v) for k,v in kw.items())]


def value(row, metric, who='b', stat='mean'):
    return float(row[who][metric+'_'+stat])
