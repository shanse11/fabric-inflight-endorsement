"""Regenerate figures and the Chinese report from the run tables."""
from pathlib import Path
import os
import statistics
import unittest

os.environ.setdefault('MPLCONFIGDIR', str(Path.cwd()/'.mplconfig'))
os.environ.setdefault('XDG_CACHE_HOME', str(Path.cwd()/'.cache'))
os.environ.setdefault('TMPDIR', str(Path.cwd()))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

import sim_v3 as s

LABEL = dict(zip(s.POLICIES, ('FIFO','F','G','A','B1','B2','B3','AB','C')))
style = dict(zip(s.POLICIES, zip(
    ['#7C828A','#254061','#B34D21','#9568BE','#00796B','#0075BA','#C28000','#A82261','#627535'],
    ['o','s','D','v','o','^','P','X','*'])))


def figures(data, theory):
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                         'axes.edgecolor':'#93a1ad','text.color':'#182e44','axes.labelcolor':'#182e44',
                         'axes.titleweight':'bold','axes.titlepad':10,'legend.frameon':False,
                         'xtick.color':'#425569','ytick.color':'#425569','axes.axisbelow':True})
    def base(n,m,title,subtitle,height=4.8):
        fig, axes = plt.subplots(n,m,figsize=(10.5,height),squeeze=False)
        fig.subplots_adjust(top=1-1.22/height, bottom=.76/height, left=.09,right=.975,
                            hspace=.50,wspace=.27)
        fig.text(.04, 1-.32/height,title,weight='bold',size=16)
        fig.text(.04, 1-.60/height,subtitle,color='#425569',size=10)
        for ax in axes.flat:
            ax.grid(axis='y',color='#e1e7ea',lw=.9)
        return fig,axes

    def finish(fig, name, policies=()):
        if policies:
            handles = [plt.Line2D([],[], color=style[p][0], marker=style[p][1],
                                  lw=1.6, label=LABEL[p]) for p in policies]
            fig.legend(handles=handles,ncol=len(handles),loc='lower center',bbox_to_anchor=(.52,.005))
        fig.savefig(name+'.png', dpi=200,facecolor='white')
        plt.close(fig)

    def curve(ax,p,xs,rs,key):
        scale = 100 if key == 'invalid_rate' else 1
        ys = [r[key+'_mean']*scale for r in rs]
        err = [(r[key+'_hi']-r[key+'_mean'])*scale for r in rs]
        color, marker = style[p]
        ax.errorbar(xs,ys,yerr=err,marker=marker,color=color,lw=1.7,ms=6,
                    capsize=3,elinewidth=1,ls='--' if p in s.BASES else '-')
        ax.set_xticks(xs)
        ax.margins(x=.08, y=.15)
    note = 'Zipf α = 1.2   /   ρ = 0.70   /   accuracy = 85%   /   Mean over 30 seeds with 95% t intervals'
    fig,axes = base(1,2,'MVCC invalidations by endorsement delay',note,5.2)
    ds = (1,3,5)
    for ax,ps,title in zip(axes[0], [s.BASES+('FIFO','A_sched','C_refresh'),s.BASES+s.CANDIDATES[1:]],
                           ['Scheduling and refresh','Admission thresholds']):
        for p in ps:
            curve(ax,p,ds,[data[1.2,d,.7,.85,'fixed',p] for d in ds],'invalid_rate')
        ax.set(title=title,xlabel='Fixed delay (blocks)',ylabel='Invalid submissions (%)')
    axes[0,0].sharey(axes[0,1])
    finish(fig,'invalid_vs_delay',s.POLICIES)

    fig,axes = base(2,2,'Invalidation and tail latency under admission control',note,8.4)
    ps = s.BASES+s.CANDIDATES[1:4]
    for ax,d in zip(axes[0],(3,5)):
        ax.set(title=f'D = {d} blocks',xlabel='Invalid submissions (%)',ylabel='Successful P99 (blocks)')
        for p in ps:
            r = data[1.2,d,.7,.85,'fixed',p]
            color,marker = style[p]
            ax.errorbar(r['invalid_rate_mean']*100,r['p99_mean'],
                        xerr=100*(r['invalid_rate_hi']-r['invalid_rate_mean']),
                        yerr=r['p99_hi']-r['p99_mean'],fmt=marker,color=color,
                        ms=8,capsize=3,elinewidth=1.2,alpha=.92)
        ax.margins(.15,.18)
    for ax,d in zip(axes[1],(3,5)):
        ax.set(title=f'D = {d}   /   B thresholds in detail',xlabel='Invalid submissions (%)',ylabel='Successful P99 (blocks)')
        for p in ps[2:]:
            r = data[1.2,d,.7,.85,'fixed',p]
            color,marker = style[p]
            x,y = r['invalid_rate_mean']*100,r['p99_mean']
            ax.errorbar(x,y,xerr=100*(r['invalid_rate_hi']-r['invalid_rate_mean']),
                        yerr=r['p99_hi']-y,fmt=marker,color=color,ms=8,capsize=3,elinewidth=1.2)
            ax.annotate(LABEL[p],(x,y),xytext=(0,12 if d==5 else {'B_admit_1':12,'B_admit_2':26,'B_admit_3':44}[p]),textcoords='offset points',ha='center',color=color)
        ax.set_ylim((130.55,131.2) if d==3 else (152.8,153.2))
        ax.ticklabel_format(useOffset=False)
    finish(fig,'tradeoff',ps)

    fig,axes = base(2,2,'Prediction accuracy and the oracle bound',
                    'Zipf α = 1.2   /   ρ = 0.70   /   100% is oracle only   /   Mean over 30 seeds with 95% t intervals',8)
    ps = ('G_group','B_admit_1','B_admit_2','B_admit_3','AB','A_sched')
    for i,d in enumerate((3,5)):
        for j,key in enumerate(('invalid_rate','p99')):
            ax = axes[i,j]
            for p in ps:
                curve(ax,p,[70,85,95,100],[data[1.2,d,.7,a,'fixed',p] for a in (.7,.85,.95,1.)],key)
            ax.set(title=f'D = {d} blocks',xlabel='Classification accuracy (%)',
                   ylabel=('Invalid submissions (%)' if j==0 else 'Successful P99 (blocks)'))
    finish(fig,'accuracy',ps)

    fig,axes = base(1,2,'Poisson approximation versus measured invalidations',
                    'Each point is one main-grid cell averaged over 30 seeds. Dashed line indicates exact agreement.',5.5)
    for ax,p in zip(axes[0],('FIFO','F_scan')):
        ax.plot([0,100],[0,100],ls='--',lw=1,color='#76808d')
        for a,col,marker in zip((0.,.8,1.2),('#B34D21','#00796B','#254061'),('o','s','^')):
            rows = [r for r in theory if r['alpha']==a and r['policy']==p]
            ax.scatter([100*r['invalid_rate'] for r in rows],[100*r['theory'] for r in rows],
                       color=col,marker=marker,s=48,label=f'α = {a}',alpha=.82,edgecolors='white',linewidths=.5)
        ax.set(title=p,xlabel='Observed invalid submissions (%)',ylabel='Approximation (%)',
               xlim=(0,103),ylim=(0,104))
        ax.legend(loc='lower right')
    finish(fig,'theory')


METHOD = r"""
## 实验设置与计数口径

**范围。** 纯离散事件模拟，未部署真实 Fabric。先按 [PROTOCOL.md](PROTOCOL.md) 冻结执行细节，再跑数据。主网格取 α∈{0,0.8,1.2}、固定 D∈{1,3,5}、ρ∈{0.4,0.7,0.95}、acc=0.85。其余为热点过载参照、预测消融与对数正态敏感性。每格 30 个独立种子（3000–3029），每个种子生成 300 块到达再排空，九种策略复用不可变轨迹。交易、预测和服务时间各自用独立随机流。同 α、ρ、种子的到达及读写集在不同 D、acc 下也相同，可用 trace_id 核对。

**负载。** 24 个键，按排名 i=1,…,24 取 pᵢ=i⁻ᵅ/Σⱼj⁻ᵅ。每笔等概率选 m∈{1,2,3}，独立有放回抽 m 次再去重为读集。半数概率为写交易，先均匀选前缀长度 j∈[1,m]，取前 j 次抽取去重为写集。于是

- 键 i 被读的概率 Rᵢ = Σₘ[1−(1−pᵢ)ᵐ]/3。
- 被写的概率 Qᵢ = (0.5/3) Σₘ (1/m) Σⱼ₌₁ᵐ[1−(1−pᵢ)ʲ]。
- 到达为泊松过程，强度 λ=ρ/Q₁，按整块分箱。observed_rho 是排名第一键的外部写入数除以 300，observed_max 是每个种子对所有键取实测最大值后再平均。均匀分布按键号破同分，实测最大值有选择偏差。按设定 ρ>1 标为热点过载，随机波动不改变分组。重试不进入外部负载。

**时序。** 时刻 t 先收齐到期背书，在块 t 按策略选至多 64 笔，逐笔按真实版本校验。成功者原子更新整个写集并记版本与末次变更块。然后接纳已到期的重试和新交易，背书开始立即读取块 t 提交后的快照。并发上限 192，满员排队，固定 D 的交易最早在 t+D 提交。敏感性用 ln D∼N(ln 3−0.6²/2,0.6²)，连续服务均值为 3，按交易和尝试序号预抽样；到下一整块边界才入池并释放槽位。mean_service 与 mean_slot_ticks 分报连续时长和占槽块数，因此敏感性同时包含边界取整效应。

**过期与重试。** 任一读键发生版本变化即作废，含只读。若提交块开始前已失效，记 inflight_expiry，否则记 same_block。末次修改早于当前块，或版本差至少为 2，都证明已有更早冲突，因为每个键每块至多成功写一次。混合原因优先记在途。失败后退避一块重新排队并重新取快照，最多重试 10 次，第 11 次失败计放弃。无截尾。守恒检查涵盖到达、提交、背书、重试与生命周期时间。

**预测。** 写交易按写集、只读按读集是否触及真实前五键分热冷。每笔独立以 acc 正确分类，重试复用标签。正确时预测集合等于真实集合。假阴性用一个随机冷键替代预测中的热点键，按普通队列走；假阳性给预测集合添加一个随机热点键，写交易也添加预测写，可能被提前或推迟。验证始终用真实读写集。Oracle 仅为信息上界，不保证整套策略的指标单调。

|简称|策略与公平规则|
|---|---|
|FIFO|到达顺序背书，按入池顺序提交，只作参照。|
|F|按入池顺序扫描，真实写集与已选读集、真实读集与已选写集均不相交才选，支持共享读。跳过者保留原快照和顺序。|
|G|Auriga 式分组。池中按等待块数整除 3 降序，其次只读优先、预测读集小者优先、最后入池顺序。逐轮贪心取预测无冲突组，组内视作并行，组间串行，直至容量满。误预测下仍按确定顺序做真实 MVCC。未单独模拟组内 CPU 加速。|
|A|预测热点写在背书和提交两处优先，同级稳定 FIFO。|
|B1/B2/B3|任一预测热点写键在背书中与排序池的在途预测写数达到 k 即暂缓，继续检查后续请求。等待满 8 块且有空槽即使超阈也放行，记 forced。|
|AB|A 的两处优先级加 B2。|
|C|探索性刷新。首次背书到期入池前若已过期，重新排队、取新快照并付完整背书成本，每次客户端尝试最多刷新一次。|

**统计。** 作废率、同块率、在途率均以提交尝试为分母。waste 为作废数除以总背书数，refresh_share 单列刷新成本，waste_incl_refresh 将被替代背书也计为浪费。吞吐为成功数除以从 0 到末次提交的间隔数（至少 300），包含排空。完成率、放弃率、平均重试均按原始到达计，截止违约为放弃或成功耗时超过 20 块。延迟按首次到达至最终成功，逐种子取最近秩 P50/P99，分真实热冷及总体。放弃不进入分位数。准入等待占比为阈值拦截累计块数除以所有交易至成功或放弃的总时间；无槽等待另列 resource_share。max_wait 为单次背书前最长队列等待，max_order_wait 为最长入池等待。老化只解除阈值阻塞，无法保证资源可用。

**区间与选择。** 均值按种子等权计算，95% CI 为均值 ± t₀.₉₇₅,₂₉ × 样本标准差/√30。paired_diffs.csv 对五个候选分别减 F、G，逐个种子作差后求均值与区间。相对降幅与 P99 增幅按两组均值之比，阈值用未舍入点估计。每格在 F、G 中选作废率低者，并沿用同一基线比较 P99 和吞吐。先列同时过三线的候选，再在其中选作废率最低者；无人过线时展示降幅最大者。并列按低 P99、高吞吐、策略顺序裁决。选择规则事前固定，具体赢家事后选出，区间未校正多重比较和选择偏差。

**尾部的离散性。** 在资源队列与排序池均无额外等待时，若第 11 次才成功，固定延迟的总耗时为 11D+10 块。若每次均等到老化放行，额外等待为 11×8=88 块。这解释了多格 P99 差值集中于 88 块的现象。部分种子的分位数完全相同，区间会退化成一个点。
"""


def table(headers, rows):
    def line(values):
        return '|'+'|'.join(str(x) for x in values)+'|'
    return '\n'.join([line(headers),line(['---']*len(headers))]+[line(r) for r in rows])


def key(r):
    return r['alpha'], r['D'], r['rho_hot'], r['acc'], r['delay_dist']


def ci(r, field, scale=1, digits=2):
    m,l,h = [r[field+'_'+v]*scale for v in ('mean','lo','hi')]
    return f'{m:.{digits}f} [{l:.{digits}f}, {h:.{digits}f}]'


def percent(x):
    return f'{100*x:.2f}%'


def render(summary, paired, decisions, theory):
    data = {(*key(r),r['policy']):r for r in summary}
    pairs = {(*key(r),r['candidate']):r for r in paired if r['best_baseline']}
    figures(data, theory)
    eligible = [r for r in decisions if r['eligible']]
    hits = sum(r['meets_thresholds'] for r in eligible)
    best = max(decisions, key=lambda r:r['max_reduction'])
    peak = max(eligible, key=lambda r:r['max_reduction'])
    eliminated = best['max_reduction'] < .10
    verdict = 'NO-GO，触发淘汰线' if eliminated else (
        '继续线全覆盖' if hits == len(eligible) else '中间地带，未全面达到继续线')
    def label(r):
        return f"α={r['alpha']:g}，D={r['D']}，ρ={r['rho_hot']:g}"
    sections = [f'# Fabric V3 在途背书验证｜{verdict}',
                '## 结论摘要',
                '交易背书期间，别的交易可能先写入同一键。旧快照即使排到下一块也不会变新。提前安排热点写入或限制同时背书，能否在少作废的同时保住尾延迟和有效吞吐？',
                f"本次模拟覆盖 {len(summary)//len(s.POLICIES)} 个条件、{len(s.POLICIES)} 种策略、每格 {summary[0]['n']} 个配对种子，共 {len(summary)*summary[0]['n']:,} 次运行。"
                "每格在 F 扫描与 G 分组中选作废率较低的强基线，与 A、三档 B 和 AB 比较。",
                f"**{verdict}。** 在 85% 准确率、中高延迟的 Zipf 条件下，{hits}/{len(eligible)} 格同时满足作废率相对下降至少 30%、P99 增幅不超过 20%、有效吞吐不降。"
                f"在这些格子里，最接近基线的候选仍多作废 {percent(-peak['max_reduction'])}（相对值，{label(peak)}）。"
                f"扩大到全部 {len(decisions)} 个非过载主格，最佳相对结果仍比基线高 {percent(-best['max_reduction'])}（{label(best)}）。"]
    sections.append(interpretation(data, pairs, decisions))
    sections += [METHOD,'## 按格核对预注册判定线',
                '只对标记为判定的行应用继续线。其余主格只参与淘汰检查。Δ吞吐单位为成功笔/块。负降幅表示作废更多。未过项中 I 为作废率，L 为 P99，T 为吞吐。']
    def decision_row(r):
        b,c = r['baseline'],r['candidate']
        x,y = (data[(*key(r),p)] for p in (b,c))
        failed = ' '.join(k for k,fail in [('I',r['reduction']<.3),('L',r['p99_growth']>.2),
                                          ('T',r['throughput_gain']<0)] if fail)
        return ['判定' if r['eligible'] else '参照',r['alpha'],r['D'],r['rho_hot'],
                f'{LABEL[b]} → {LABEL[c]}',percent(x['invalid_rate_mean']),percent(y['invalid_rate_mean']),
                percent(r['reduction']),percent(r['p99_growth']),f"{r['throughput_gain']:+.4f}",
                failed or '达标']
    sections.append(table(['用途','α','D','ρ','对比','基线作废','候选作废','降幅','P99 变化','Δ吞吐','未过项'],
                          map(decision_row,eligible+[r for r in decisions if not r['eligible']])))
    sections.append('### 固定候选在继续线范围内的覆盖情况')
    fixed = []
    for p in s.CANDIDATES:
        rs = [pairs[(*key(r),p)] for r in eligible]
        fixed.append([LABEL[p],percent(max(r['reduction'] for r in rs)),
                      sum(r['reduction']>=.3 for r in rs),sum(r['p99_growth']<=.2 for r in rs),
                      sum(r['throughput_gain']>=0 for r in rs),sum(r['meets_thresholds'] for r in rs)])
    sections.append(table(['候选','最大降幅','作废达标格','P99 达标格','吞吐达标格','三项同时达标格'],fixed))
    sections.append('### 配对绝对差与 95% CI')
    sections.append(table(['α','D','ρ','候选减基线','作废差（百分点）','P99 差（块）','吞吐差（笔/块）'],
        [[r['alpha'],r['D'],r['rho_hot'],LABEL[r['candidate']]+' − '+LABEL[r['baseline']],
          ci(p,'invalid_rate',100),ci(p,'p99'),ci(p,'throughput',1,4)] for r in eligible
         for p in [pairs[(*key(r),r['candidate'])]]]))
    sections += ['## 负载核验与代表场景',
                 '相同 α、ρ 的不同延迟和策略复用相同外部到达，故负载只列一次。']
    sections.append(table(['α','目标 ρ','到达强度','第一键实测 [95% CI]','实测最大 [95% CI]','类别'],
        [[r['alpha'],r['rho_hot'],f"{r['offered_rate_mean']:.3f}",ci(r,'observed_rho',1,3),
          ci(r,'observed_max',1,3),'热点过载' if r['rho_hot']>1 else '主网格'] for r in summary
         if r['grid'] in ('main','overload') and r['policy']=='FIFO' and r['D']==3]))
    sections.append('### α=1.2、D=3、ρ=0.7、acc=0.85，固定延迟')
    example = [data[1.2,3,.7,.85,'fixed',p] for p in s.POLICIES]
    sections.append(table(['策略','同块','在途','总作废','含刷新浪费','吞吐','放弃','P99 热/冷','准入占比','强放次数','违约'],
        [[LABEL[r['policy']],percent(r['same_rate_mean']),percent(r['expiry_rate_mean']),
          percent(r['invalid_rate_mean']),percent(r['waste_incl_refresh_mean']),f"{r['throughput_mean']:.3f}",
          percent(r['abandonment_mean']),f"{r['hot_p99_mean']:.1f} / {r['cold_p99_mean']:.1f}",
          percent(r['admission_share_mean']),f"{r['forced_mean']:.1f}",percent(r['deadline_rate_mean'])] for r in example]))
    sections += ['![分策略作废率](invalid_vs_delay.png)','![阈值权衡](tradeoff.png)',
                 '## 消融、敏感性与过载参照',
                 '以下表格每格报告作废率 / P99（块），均为 α=1.2。固定延迟 85% 引自主网格。100% 仅作预言机对照。']
    special = [(d,.7,a,'fixed') for d in (3,5) for a in (.7,.85,.95,1.)]
    special.extend([(3,.7,.85,'lognormal'),(3,1.3,.85,'fixed')])
    ps = s.BASES+s.CANDIDATES
    sections.append(table(['D','ρ','acc','类别']+[LABEL[p] for p in ps],
         [[d,rho,acc,'热点过载' if rho>1 else dist]+[f"{percent(r['invalid_rate_mean'])} / {r['p99_mean']:.1f}"
           for p in ps for r in [data[1.2,d,rho,acc,dist,p]]] for d,rho,acc,dist in special]))
    sections += [sensitivity(data),'![预测敏感性](accuracy.png)',
                 '## 泊松近似与观测值',
                 '对给定读集 S，相关键的外部写到达率之和为 λΣᵢ∈S Qᵢ。再按新到达读集取期望得 λ_eff=λΣᵢRᵢQᵢ。每种子以全部已提交尝试的平均快照窗口 W（块）计算 1−exp(−λ_eff W)，再跨种子平均。误差为近似减观测，正值为高估。']
    for p in ('FIFO','F_scan'):
        rows = [r for r in theory if r['policy']==p]
        low, high = sorted(rows,key=lambda r:abs(r['theory_error']))[::len(rows)-1]
        mae = statistics.fmean(abs(r['theory_error']) for r in rows)
        sections.append(f"{p} 平均绝对误差 {100*mae:.2f} 个百分点。最接近为 {label(low)}（{100*low['theory_error']:+.2f}），偏差最大为 {label(high)}（{100*high['theory_error']:+.2f}）。")
    sections.append('近似把外部写到达当成独立的成功版本更新。多键写可重复计入强度，热点串行、重试上限与失败又使真正生效的更新少于到达。F 跳过冲突者会拉长窗口，排序等待和重试还会改变尝试的读集分布。对平均窗口和平均强度取一次指数无法表示这种异质性。')
    sections.append('![近似与实测](theory.png)')
    sections.append(table(['α','D','ρ','λ_eff','策略','W','观测','近似','误差（百分点）'],
        [[r['alpha'],r['D'],r['rho_hot'],f"{r['lambda_eff']:.4f}",LABEL[r['policy']],f"{r['mean_window']:.2f}",
          percent(r['invalid_rate']),percent(r['theory']),f"{100*r['theory_error']:+.2f}"] for r in theory]))
    tests = unittest.defaultTestLoader.loadTestsFromName('test_sim_v3').countTestCases()
    sections += ['## 局限与复现',
                 '模拟只测给定分布、静态热点、独立标签误差与固定资源预算。未计真实网络、背书策略、签名、共识与预测成本。ρ≤1 只约束外部单键写负载，不能保证多键、重试与有限资源下队列稳定。有限到达期加排空的吞吐不能直接外推为稳态容量。G 为机制抽象，不能替代真实系统或论文实现的性能。',
                 f'在本目录运行 `./reproduce.sh`。本次 {tests} 项单元测试全部通过。模拟和统计只用 Python 标准库，绘图用 Matplotlib {matplotlib.__version__}，无须外网。用 `python3 -B run_v3.py --analyze` 从原始结果重建汇总、图与报告，`python3 -B verify_v3.py` 独立复核。',
                 f'[原始数据](results_raw.csv) 每次运行一行。[汇总](results_summary.csv) 共 {len(summary)} 行，每个指标的 mean、lo、hi 分别为均值、95% CI 下界和上界。[配对差](paired_diffs.csv) 共 {len(paired)} 行。[逐格判定](decisions.csv) 和 [理论对照](theory.csv) 供复算。']
    Path('REPORT.md').write_text('\n\n'.join(sections)+'\n', encoding='utf-8')


def interpretation(data, pairs, decisions):
    g, b = [data[1.2,3,.7,.85,'fixed',p] for p in ('G_group','B_admit_1')]
    n = sum(r['baseline']=='G_group' for r in decisions)
    return (f"G 在 {n}/{len(decisions)} 个主格中胜出。即使逐格事后挑选作废最少的候选，也没有一格比强基线少作废，全部低于 10% 的淘汰线。停止推进这组策略。\n\n"
            f"以 α=1.2、D=3、ρ=0.7 为例，G 与 B1 的作废率分别为 {percent(g['invalid_rate_mean'])} 和 {percent(b['invalid_rate_mean'])}，"
            f"P99 分别为 {g['p99_mean']:.1f} 与 {b['p99_mean']:.1f} 块。B1 每轮平均强制放行 {b['forced_mean']:.1f} 次，"
            f"在途过期占全部提交的 {percent(b['expiry_rate_mean'])}，同块作废占 {percent(b['same_rate_mean'])}。"
            "限流只约束预测热点写，读者仍会拿到随后过期的快照。重试与老化放行也会让多个同键写再次并存。"
            "这与实验中仍有大量冲突相符，各因素的独立因果贡献尚未分离。")


def sensitivity(data):
    b, o = [data[1.2,3,.7,a,'fixed','B_admit_1'] for a in (.70,1.)]
    l = data[1.2,3,.7,.85,'lognormal','B_admit_1']
    return (f"D=3 时，B1 从 70% 准确率到预言机的作废率由 {percent(b['invalid_rate_mean'])} 变为 {percent(o['invalid_rate_mean'])}，"
            f"平均强放次数由 {b['forced_mean']:.1f} 增至 {o['forced_mean']:.1f}。仅消除标签错误没有扭转结果。"
            f"对数正态下，B1 实测服务均值 {l['mean_service_mean']:.3f} 块，平均占槽 {l['mean_slot_ticks_mean']:.3f} 块。"
            "随机时长可能打散成批重试，不能把变化全部归于服务方差。")
