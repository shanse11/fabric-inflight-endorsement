"""Six annotated figures using the CSVs only."""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap
from views_v32 import select, value

ink,teal,blue,red='#18334a','#007967','#355fa1','#b25025'
plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                     'axes.spines.left':False,'axes.spines.bottom':False,
                     'axes.labelcolor':ink,'text.color':ink,'ytick.color':ink,'xtick.color':ink,
                     'axes.titleweight':'bold','axes.titlepad':12,'axes.axisbelow':True})


def frame(rows,cols,width=12,height=5):
    f,axes=plt.subplots(rows,cols,figsize=(width,height),squeeze=False)
    f.subplots_adjust(left=.075,right=.97,bottom=1.0/height,top=1-.99/height,wspace=.28,hspace=.57)
    for ax in axes.flat:
        ax.grid(axis='y',color='#dce4eb')
        ax.tick_params(length=0,pad=6)
        ax.margins(x=.08,y=.14)
    return f,axes


def save(f,code,title,note):
    f.text(.04,.955,code+'   /   '+title,fontsize=16,weight='bold',va='top')
    caption='30 paired seeds   •   '+note
    f.text(.04,.035,caption,fontsize=9,color='#455d73')
    f.savefig(code+'.png',dpi=180,metadata={'Title':code+' '+title,'Description':caption})
    plt.close(f)


def curves(ax,rows,field,metric,title,xlabel,scale=1,labels=None):
    x=np.arange(len(rows)) if labels else np.array([float(r[field]) for r in rows])
    for p,color,name,marker in [('g',blue,'G','o'),('b',teal,'BG1','s')]:
        y,lo,hi=[np.array([value(r,metric,p,s)*scale for r in rows]) for s in ('mean','lo','hi')]
        ax.fill_between(x,lo,hi,color=color,alpha=.16)
        ax.errorbar(x,y,yerr=hi-y,color=color,marker=marker,label=name,capsize=3,lw=1.8,ms=5)
    ax.set(title=title,xlabel=xlabel)
    ax.set_xticks(x,labels or [f'{i:g}' for i in x])
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False,loc='best',ncol=2)


f,axes=frame(2,2,height=8)
for row,(arm,name) in enumerate([('tick','Quarter-block arrivals'),('aligned','Block-aligned arrivals')]):
    rows=select('E1',arm=arm)
    for j,(metric,unit,factor) in enumerate([('invalid_rate','Invalid attempts (%)',100),('p99','P99 (blocks)',1)]):
        curves(axes[row,j],rows,'D',metric,name+'   /   '+unit,'Endorsement delay D (blocks)',factor)
save(f,'E1','Arrival timing changes invalid rates at the same pass boundary',
     'Mean and 95% t CI   •   P99 for successes only   •   α = 1.2, ρ = 0.7, accuracy = 0.85')

f,axes=frame(1,2,13,6)
for ax,d in zip(axes.flat,(1,2)):
    rows=select('E2',D=d)
    a=np.array([r['ok'] for r in rows]).reshape(4,4)
    ax.grid(False)
    ax.imshow(a,cmap=ListedColormap(['#f9e7d9','#c3e8dd']),vmin=0,vmax=1,aspect='auto')
    ax.set_xticks(range(4),[.2,.4,.7,.95])
    ax.set_yticks(range(4),[0,.8,1.2,1.6])
    ax.set(xlabel='Top-key write load ρ',ylabel='Zipf α',title=f'D = {d} block'+('s' if d>1 else '')+f'    /    {a.sum()} of 16 pass')
    for i,r in enumerate(rows):
        text=f"{float(r['invalid_reduction']):.1%} / {float(r['p99_change']):+.1%}"
        ax.text(i%4,i//4-.12,text,ha='center',va='center',fontsize=8.8)
        ax.text(i%4,i//4+.16,'PASS' if r['ok'] else 'FAIL',ha='center',va='center',
                weight='bold',fontsize=9,color=teal if r['ok'] else red)
save(f,'E2','BG1 vs G    /    Invalid reduction and P99 change',
     'Ratios of means   •   Pass requires ≥30% reduction, ≤20% P99 increase and no throughput loss')

f,axes=frame(1,2)
rows=select('E3')
for ax,(metric,title,factor) in zip(axes.flat,[('invalid_rate','Invalid attempts (%)',100),('p99','P99 (blocks)',1)]):
    curves(ax,rows,'acc',metric,title,'Prediction accuracy',factor)
save(f,'E3','Prediction accuracy at D = 1 block',
     'Mean and 95% t CI   •   P99 for successes only   •   α = 1.2, ρ = 0.7, block-aligned arrivals')

f,axes=frame(2,2,height=8)
for col,(arm,field,label) in enumerate([('threshold','k','Threshold k   /   age = 8 blocks'),
                                        ('aging','age','Force age (blocks)   /   k = 1')]):
    for ax,(key,title,target) in zip(axes[:,col],[('invalid_reduction','Invalid reduction (%)',30),('p99_change','P99 change (%)',20)]):
        ax.axhline(target,color=red,ls='--',lw=1.2,label='Limit')
        for d,c in [(1,teal),(2,blue)]:
            rows=select('E4',arm=arm,D=d)
            x=np.arange(len(rows))
            y=[100*float(r[key]) for r in rows]
            ax.plot(x,y,'o-',label=f'D = {d}',color=c,ms=5)
            ax.set_xticks(x,[r[field] for r in rows])
        ax.set(title=title,xlabel=label)
        ax.set_ylim(top=ax.get_ylim()[1]*1.18)
        ax.legend(loc='upper center',frameon=False,ncol=3,fontsize=9)
save(f,'E4','Admission threshold and forced release    /    BGk vs G',
     'Ratios of means   •   D in blocks   •   Off disables forced release   •   Throughput checked separately')

f,axes=frame(1,2,width=13)
for ax,(metric,unit,scale) in zip(axes.flat,[('invalid_rate','Invalid attempts (%)',100),('p99','P99 (blocks)',1)]):
    rows=select('E5')
    x=np.arange(6)
    for p,c,name,dx in [('g',blue,'G',-.19),('b',teal,'BG1',.19)]:
        y=np.array([value(r,metric,p)*scale for r in rows])
        e=np.array([value(r,metric,p,'hi')*scale for r in rows])-y
        ax.bar(x+dx,y,width=.36,yerr=e,capsize=2,color=c,label=name)
    ax.set_xticks(x,['Fixed','Exp','Jitter']*2)
    ax.axvline(2.5,color='#becad5')
    ax.set_title(unit)
    ax.set_xlabel('D = 2 blocks                         D = 3 blocks')
    ax.legend(ncol=2,frameon=False,loc='upper left')
    ax.set_ylim(top=ax.get_ylim()[1]*1.18)
save(f,'E5','Matched retry schedules at longer endorsement delays',
     'Mean and 95% t CI   •   Jitter is ±50% around capped exponential backoff   •   P99 excludes abandoned clients')

f,axes=frame(2,2,width=13,height=8)
for i,a in enumerate((.8,1.2)):
    for j,rho in enumerate((.4,.7)):
        rows=select('E6',arm='stress',alpha=a,rho=rho)
        ax=axes[i,j]
        x=np.arange(3)
        for p,c,name,dx in [('g',blue,'G',-.18),('b',teal,'BG1',.18)]:
            y=np.array([value(r,'invalid_rate',p)*100 for r in rows])
            e=np.array([value(r,'invalid_rate',p,'hi')*100 for r in rows])-y
            ax.bar(x+dx,y,width=.34,yerr=e,capsize=3,color=c,label=name)
            for u,v,err in zip(x+dx,y,e):
                ax.text(u,v+err+1.6,f'{v:.1f}',ha='center',fontsize=9)
        ax.set_xticks(x,['0.5','1','2'])
        ax.set(title=f'α = {a}   /   {int(100*rho)} arrivals per block',xlabel='D (blocks)',ylabel='Invalid attempts (%)',ylim=(0,120))
        ax.legend(frameon=False,ncol=2,loc='upper center',fontsize=9)
save(f,'E6','Resource stress with 1,000 keys and 64 endorsement slots',
     'Mean and 95% t CI   •   Tick arrivals   •   Block capacity 50   •   Stress rate = 100ρ   •   20% writers')
