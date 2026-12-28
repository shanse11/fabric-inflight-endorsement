"""Static figures rendered entirely from the means in results_summary.csv."""
import csv
import os
from pathlib import Path

for k, name in [('MPLCONFIGDIR','.mpl'), ('XDG_CACHE_HOME','.cache'), ('TMPDIR','.')]:
    os.environ[k] = str(Path(name).resolve())
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

NAVY, GREY = '#152c43', '#556b7e'
plt.rcParams.update({'font.size':11, 'text.color':NAVY, 'axes.labelcolor':NAVY,
                     'axes.spines.top':False, 'axes.spines.right':False,
                     'axes.edgecolor':'#bbcad5', 'axes.titleweight':'bold',
                     'xtick.color':GREY,'ytick.color':GREY, 'axes.axisbelow':True,
                     'grid.color':'#dee6ed', 'grid.linewidth':.8})
P = ('FIFO', 'G_group', 'BG1', 'BG2', 'RG2', 'CG', 'BG2R')
colors = ['#65737f',NAVY,'#007c66','#1974c1','#b43946','#9547a2','#bd6005']
shapes = ['s','o','D','^','X','+','v']
D = (1, 2, 3, 5)
with open('results_summary.csv') as f:
    data = {(int(x['keys']), int(x['D']), x['policy']):
            (100*float(x['invalid_rate_mean']), float(x['p99_mean']))
            for x in csv.DictReader(f) if x['alpha']=='1.2' and x['rho_hot']=='0.7'}


def header(fig, title, extra):
    fig.text(.07,.93,title,fontsize=19,weight='bold')
    fig.text(.07,.875,'α = 1.2    /    ρ_hot = 0.7    /    acc = 0.85    /    '+extra, color=GREY)


def finish(fig, name, note):
    fig.text(.07,.035,'Means over 30 paired seeds.  '+note, color=GREY, fontsize=10)
    fig.savefig(name+'.png', dpi=200, metadata={'Title':name, 'Description':note})
    plt.close(fig)


def delay():
    fig, (ax, tab) = plt.subplots(1, 2, figsize=(12,6), gridspec_kw={'width_ratios':[1.3,1]})
    fig.subplots_adjust(top=.8,bottom=.18,left=.08,right=.98,wspace=.1)
    header(fig, 'Invalidation rises sharply between one and two blocks', '24 keys    /    write probability 0.5')
    ax.grid(axis='y')
    ax.set(xticks=D, ylim=(0,100), xlabel='Endorsement delay D (blocks)',
           ylabel='Invalid submissions (%)')
    tab.set(xlim=(-.6,5.8),ylim=(-.85,7.5))
    tab.axis('off')
    for x, txt in enumerate(D):
        tab.text(x+2,7,f'D = {txt}', ha='center', weight='bold')
    tab.text(-.4,7,'Rate (%)',weight='bold')
    for i,p in enumerate(P):
        vals = [data[24,d,p][0] for d in D]
        kw = dict(color=colors[i], marker=shapes[i], ms=7,
                  linestyle=[':', '-', '-', '--', '-.', '--', ':'][i], lw=2)
        ax.plot(D,vals,**kw)
        y = 6-i
        if i % 2 == 0:
            tab.axhspan(y-.46,y+.46,color='#f1f6f9')
        tab.plot([-.45,-.08,.29],[y]*3,markevery=[1], **kw)
        tab.text(.45,y,p,va='center',fontsize=10.5,weight='bold',color=colors[i])
        for x,v in enumerate(vals):
            tab.text(x+2,y,f'{v:.2f}',ha='center',va='center')
    finish(fig,'invalid_vs_delay','Invalid attempts / submitted attempts. Lines connect measured delays only.')


def tradeoff():
    fig, axes = plt.subplots(1,2,figsize=(12,6))
    fig.subplots_adjust(top=.76,bottom=.18,left=.085,right=.97,wspace=.21)
    header(fig,'Invalidation and tail latency', '24 keys    /    write probability 0.5')
    offsets = {1:[(-33,10),(8,8),(7,7),(-32,11),(9,0),(0,0),(9,-15)],
               3:[(-35,10),(10,15),(-4,-26),(-38,-4),(9,0),(8,5),(-51,-12)]}
    for ax,d in zip(axes,(1,3)):
        ax.set_title(f'D = {d} block'+('s' if d>1 else ''),loc='left',pad=12)
        ax.set(xlabel='Invalid submissions (%)', xlim=(5,46) if d==1 else (71,91),
               ylim=(5,25) if d==1 else (30,144))
        ax.grid()
        for i,p in enumerate(P):
            x,y = data[24,d,p]
            if d==1 and p=='CG':
                continue
            label = 'G_group = CG' if d==1 and p=='G_group' else p
            ax.plot(x,y,marker=shapes[i],ms=8,mew=1.8,color=colors[i])
            ax.annotate(label,(x,y),xytext=offsets[d][i],textcoords='offset points',
                        weight='bold',fontsize=10,color=colors[i])
    axes[0].set_ylabel('End-to-end P99 for successes (blocks)')
    finish(fig,'tradeoff','Lower left is better. Axes differ by panel. G_group and CG coincide at D = 1.')


def density():
    fig, axes = plt.subplots(2,2,figsize=(12,8))
    fig.subplots_adjust(top=.756,bottom=.135,left=.15,right=.96,wspace=.20,hspace=.56)
    header(fig,'Density sensitivity at fixed hot-key write load', 'Exploratory only')
    for i,d in enumerate((1,3)):
        for j,metric in enumerate(('Invalid submissions (%)','P99 for successes (blocks)')):
            ax = axes[i,j]
            ax.set_title(f'D = {d}     /     {metric}',loc='left',pad=9,fontsize=12)
            ax.set(yticks=range(7), yticklabels=P if j==0 else ['']*7,
                   ylim=(6.6,-.6),xlim=(0,((50,40),(100,150))[i][j]))
            ax.grid(axis='x')
            ax.tick_params(axis='y',length=0,pad=10)
            for y,p in enumerate(P):
                x1,x2 = (data[k,d,p][j] for k in (24,100))
                ax.plot([x1,x2],[y-.11,y+.11],lw=1.5,color='#a8b6c1')
                a, = ax.plot(x1,y-.11,'o',ms=7,color='#1764a4')
                b, = ax.plot(x2,y+.11,'D',ms=6,color='#bd6005')
    fig.legend([a,b],['24 keys, write probability 0.5','100 keys, write probability 0.3'],
               loc='center',bbox_to_anchor=(.49,.825),frameon=False,ncol=2)
    finish(fig,'density','Both key count and write probability change. Scales vary by panel.')


if __name__ == '__main__':
    delay()
    tradeoff()
    density()
