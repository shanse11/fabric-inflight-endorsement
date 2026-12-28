"""Chinese research brief and tables built entirely from the public CSVs."""
from pathlib import Path
from views_v32 import select, value

lines=[]
def say(text):
    lines.append(text.strip()+'\n')


def table(header,rows):
    def row(cols):
        return '|'+'|'.join(map(str,cols))+'|'
    lines.extend([row(header),row(['---']*len(header))])
    lines.extend(map(row,rows))
    lines.append('')


def first(e,**kw):
    r,=select(e,**kw)
    return r


def result(r):
    return '通过' if r['ok'] else '未过'


def pct(r,k):
    return f'{float(r[k]):.2%}'


def comparison(r):
    return [pct(r,'g_invalid'),pct(r,'candidate_invalid'),pct(r,'invalid_reduction'),
            f"{float(r['g_p99']):.2f} → {float(r['candidate_p99']):.2f}",
            f"{float(r['p99_change']):+.2%}",f"{float(r['throughput_diff']):+.5f}",result(r)]


def count(rows):
    return f"{sum(r['ok'] for r in rows)}/{len(rows)}"


def ci(r,k,factor,digits):
    x,l,h=[value(r,k,'pair',s)*factor for s in ('mean','lo','hi')]
    return f'{x:+.{digits}f} [{l:+.{digits}f}, {h:+.{digits}f}]'


def pair(label,r):
    return [label,ci(r,'invalid_rate',100,2),ci(r,'p99',1,2),ci(r,'throughput',1,5)]


def coords(rows):
    return '、'.join(f"({r['alpha']}, {r['rho']})" for r in rows if r['ok']) or '无'


def fig(e,alt):
    say(f'![{alt}]({e}.png)')


hdr=['G 作废','候选作废','相对降幅','P99 块，G → 候选','P99 变化','吞吐差','判定']
tick=first('E1',arm='tick',D=1)
aligned=first('E1',arm='aligned',D=1)
cross=first('E1',arm='tick',D=1.25)
acc=next(r for r in select('E3') if r['ok'])
d2=[r for r in select('E4',D=2) if not (r['arm']=='aging' and r['age']=='8')]
plateau=first('E4',arm='aging',D=1,age=16)
best=max(d2,key=lambda r:float(r['invalid_reduction']))
retry=max(select('E5'),key=lambda r:float(r['invalid_reduction']))
stress=select('E6',arm='stress')
nom=select('E6',arm='nominal')
loads=[value(r,'invalid_rate') for r in stress]
example=first('E6',arm='stress',alpha=.8,rho=.7,D=1)
say(f"""# Fabric V3.2｜热点写准入的适用边界

## 一页结论

**建议只在短背书窗口、热点集中且资源有余量的条件下验证 BG1。** 每格都要求相对同格 G 的作废率下降至少 30%、成功交易 P99 增幅至多 20%、含排空的有效吞吐不降。三项用未舍入均值同时判定。

- **E1 · 窗口**　两种到达时序均在 D=1.00 通过、1.25 失效，逐 tick 到达时降幅从 {pct(tick,'invalid_reduction')} 缩至 {pct(cross,'invalid_reduction')}，对齐到达复现 V3.1 的 {pct(aligned,'g_invalid')} → {pct(aligned,'candidate_invalid')}。
- **E2 · 负载和热点**　D=1 通过 {count(select('E2',D=1))}，D=2 通过 {count(select('E2',D=2))}，均匀分布和 ρ=0.95 均无通过格，长窗口的通过域收缩到低负载。
- **E3 · 准确率**　网格最低通过准确率为 {acc['acc']}，该点作废率相对下降 {pct(acc,'invalid_reduction')}，P99 变化 {float(acc['p99_change']):+.2%}。
- **E4 · 准入**　D=1 优选 k=1、老化 8 块及以上或关闭强放，D=2 的完整交叉组合通过 {count(d2)}，即使最大降幅达 {pct(best,'invalid_reduction')} 也受尾延迟制约。
- **E5 · 重试**　同退避配对通过 {count(select('E5'))}，最大降幅仅 {pct(retry,'invalid_reduction')}，指数退避和抖动都无法挽救代表格的长窗口。
- **E6 · 资源**　压力网格通过 {count(stress)}，BG1 作废率为 {min(loads):.2%}–{max(loads):.2%}，原热点负载标定对照通过 {count(nom)}，压力下仅 α=0.8、40 笔/块、D=1 通过，其吞吐差区间跨零，基座的短窗口收益无法直接外推。

## 共同设置与统计

默认 α=1.2、ρ=0.7、acc=0.85。每格使用 3000–3029 共 30 个配对种子，生成 300 块外部到达后排空。24 键按 Zipf 权重 i⁻ᵅ 抽取，读集先均匀取长度 1–3，再有放回抽样去重。写概率 0.5，写集取随机非空前缀去重。令 Q₁ 为排名第一的键被写入的概率，外部到达服从每块 λ=ρ/Q₁ 的泊松过程，每 tick 期望 λ/4 笔。ρ 不含重试。E6 另列压力标定。

每块 4 tick，背书用 4D tick，每 tick 先释放已到期的槽，逢第 4 tick 才提交至多 64 笔。先提交再取新快照，旧等待者、到期重试、新到达依次排队。背书并发 192。G 按入池等待每满 12 tick 提一级、只读优先、预测读集较小优先、入池顺序稳定分组，每组贪心取预测无冲突交易。按组序用真实读写集逐笔校验，块前已失效优先归为在途，其余冲突归为同块。无刷新。BGk 在 G 前限制每个预测热点写键从背书到提交的在途数，达到 k 即跳过，等满 32 tick 且有槽才强放。G 不使用 k 和老化，CSV 中这两列标识配对条件。

写交易按写集、只读按读集是否触及前五键划分冷热。预测正确时用真实集合，漏报时以冷键替换热点，误报时加入热点。标签流独立，重试沿用标签。失败后默认退避 4 tick 再排队，最多重试 10 次。总、同块、在途作废率均除以提交次数，浪费比除以背书次数。吞吐为成功数除以含排空的经过块数，至少计 300 块。总、热、冷 P50/P99 均从首次到达到成功按最近秩取值，单位为块。放弃和成功耗时超过 80 tick 计违约，放弃率、违约率分母为原始到达。强放为每种子累计次数。时长字段以块计，mean_slot_ticks 保留 tick。

按种子等权。相对降幅为 1−候选均值/G 均值，P99 变化为候选均值/G 均值−1，吞吐差为候选减 G（笔/块）。每项均值及逐种子配对差的 95% CI 为均值 ± 2.04523 × 样本标准差/√30。区间不另作判定门槛，未校正多重比较。""")

say(f"""## E1　细化背书窗口

同一连续到达流分别按 floor(4t) 分到 tick、按 4 floor(t) 对齐到整块。后者保留 V3.1 分箱。两种时序的最后通过点都是 1.00，首个失败点都是 1.25，未测两点之间。""")
table(['到达','D']+hdr,([arm,r['D']]+comparison(r) for arm in ['tick','aligned'] for r in select('E1',arm=arm)))
say(f"""**复现检查。** D=1 的 aligned 与 V3.1 报告值 G 25.70%、BG1 8.96% 的绝对偏差均小于 0.01 个百分点，满足 1 个百分点容差。逐 tick 到达时分别为 {pct(tick,'g_invalid')} 和 {pct(tick,'candidate_invalid')}，与旧值相差 {(value(tick,'invalid_rate','g')-value(aligned,'invalid_rate','g'))*100:+.2f} 和 {(value(tick,'invalid_rate')-value(aligned,'invalid_rate'))*100:+.2f} 个百分点，**超出容差**。块内第 1–3 tick 开始的背书会跨过下一次提交，到再下一块才能校验，G 和 BG1 的在途作废率分别达到 {value(tick,'expiry_rate','g'):.2%} 和 {value(tick,'expiry_rate'):.2%}。对齐时 D≤1 都赶上下一块，故曲线呈阶梯。E2–E5 保留整块到达，E6 采用逐 tick 到达。""")
fig('E1','两种到达时序的作废率与 P99')

say('''## E2　负载与热点集中度

每格为作废率相对降幅 / P99 变化 / 联合判定。判定含吞吐，详细差值见 decisions.csv。''')
for d in (1,2):
    rows=select('E2',D=d)
    say(f"**D={d}，通过 {count(rows)}。** 通过坐标 (α, ρ) 为 {coords(rows)}。")
    table(['α ＼ ρ',.2,.4,.7,.95],([a]+[f"{float(r['invalid_reduction']):.1%} / {float(r['p99_change']):+.1%} / {result(r)}"
                     for r in select('E2',D=d,alpha=a)] for a in (0,.8,1.2,1.6)))
say('本次网格中 D=1 的通过域恰为 α≥0.8 且 ρ≤0.7。D=2 收缩至 α≥0.8 且 ρ=0.2，另有 α=1.6、ρ=0.4 一格。地图只对采样坐标作判定。')
fig('E2','作废率降幅、P99 变化和通过域')

say('## E3　预测准确率\n\n固定 D=1。预测随机数相同，仅修改判为正确的阈值。两种策略都使用预测集合。')
table(['acc']+hdr,([r['acc']]+comparison(r) for r in select('E3')))
say(f"最低实测通过点为 {acc['acc']}。在 acc=0.5 时降幅为 {pct(select('E3')[0],'invalid_reduction')}。网格之外的最低值无法由本次扫描确定。")
fig('E3','准确率与作废率、P99')

say('''## E4　阈值和老化

分别固定老化 8 块或 k=1。两条切片保留公共点，D=2 再补 25 个交叉点。以下按先过三线、再看低作废率和低 P99 解释优选范围。off 关闭强放。''')
table(['D','k','老化','强放']+hdr,([r['D'],r['k'],r['age'],f"{value(r,'forced'):.2f}"]+comparison(r)
                                   for r in select('E4') if r['arm']!='interaction'))
say(f"""D=1 只有 k=1 在固定老化切片通过。老化 8 块起收益接近平台，16、32 块及关闭强放并列作废率最低，均为 {pct(plateau,'candidate_invalid')}，P99 为 {float(plateau['candidate_p99']):.2f} 块。D=2 去重后 {count(d2)} 达标，降幅最大点 k={best['k']}、老化={best['age']}，P99 增加 {pct(best,'p99_change')}，吞吐差 {float(best['throughput_diff']):+.5f}。下表为 D=2 全交叉作废率相对降幅。

关闭强放仍可排空。等待者不持有键配额，拦截只可能来自有确定完成时间的背书或待提交交易。每个非空提交块至少处理一笔并释放其名额，有限到达及重试上限保证总尝试次数有限。模拟逐 tick 检查有等待者时必有在途持有者，没有隐含超时放行。""")
table(['k ＼ 老化',2,4,8,16,32,'off'],([k]+[pct(next(r for r in d2 if r['k']==str(k) and r['age']==str(age)),'invalid_reduction')
                                           for age in (2,4,8,16,32,'off')] for k in (1,2,3,4,6,10)))
fig('E4','阈值和老化对作废及尾延迟的影响')

say('''## E5　长窗口的重试补救

G 与 BG1 分别应用同一退避。fixed 固定 1 块，exp 为 1、2、4、8、16 块后保持 16，jitter 在封顶后的基数上加离散均匀 ±50% 抖动，最小单位 1 tick。按种子、交易号和重试序号配对，抖动可以令重试错开块边界。''')
table(['D','退避','BG1 平均重试','BG1 违约']+hdr,([r['D'],r['retry'],f"{value(r,'avg_retries'):.2f}",f"{value(r,'deadline_rate'):.2%}"]+comparison(r) for r in select('E5')))
say(f"六格最大降幅来自 D={retry['D']}、{retry['retry']}，仅 {pct(retry,'invalid_reduction')}。P99 相对差缩小也可能源于 G 自身变慢，不能据此判定补救成功。")
fig('E5','三种配对退避的作废率与 P99')

say('''## E6　千键与资源限制

1000 键、写概率 0.2、读集 1–2、块容量 50、背书并发 64。逐 tick 到达。原标定 λ=ρ/Q₁ 随 α 改变总量，无法在每种 α 下都覆盖资源饱和。故同时保留两臂。nominal 保持原热点 ρ，stress 以 2 倍块容量为单位，λ=100ρ，40、70 笔/块分别位于容量两侧。压力臂的 ρ 是负载档位，真实第一键写入强度另报。两臂均不按结果更换强度。''')
for arm,rows in [('stress',stress),('nominal',nom)]:
    say(f"**{arm}，通过 {count(rows)}。** 表中 λ 和实测第一键写入量以每块计。")
    table(['α','ρ','D','λ','实测热写']+hdr,([r['alpha'],r['rho'],r['D'],f"{float(r['arrival_rate']):.2f}",f"{value(r,'observed_rho'):.3f}"]+comparison(r) for r in rows))
say(f"""**压力臂资源核对。** 下表每项为 G / BG1。块利用率以到达期第 1–300 块提交尝试数除以 15000，槽利用率以同期占用槽 tick 除以 76800。容量阻塞为提交前排序池超过 50 的块占比，槽阻塞为满槽且仍有未检查排队者的 tick 占比。排空不进利用率，仍计入主指标。

α=0.8、ρ=0.7、D=1 时，BG1 块利用率 {value(example,'block_util'):.2%}、槽利用率 {value(example,'slot_util'):.2%}，容量和槽阻塞分别为 {value(example,'cap_bound'):.2%} 和 {value(example,'slot_bound'):.2%}，两项限制均实际生效。D=2 时仅背书端每块就至多长期处理 64/2=32 笔，难以持续填满 50 笔的块。各格瓶颈不同。""")
def both(r,m):
    return ' / '.join(f"{value(r,m,p):.1%}" for p in ('g','b'))
table(['α','ρ','D','块利用','槽利用','容量阻塞','槽阻塞','放弃率','违约率'],
      ([r['alpha'],r['rho'],r['D']]+[both(r,m) for m in ['block_util','slot_util','cap_bound','slot_bound','abandonment','deadline_rate']] for r in stress))
fig('E6','千键压力网格对照')

say('## 关键配对差及 95% CI\n\n每项为候选减 G，作废率差以百分点计。全格配对差、两端区间及冷热分列均在 CSV 中。')
table(['比较','作废率差（百分点）','P99 差（块）','吞吐差（笔/块）'],
      [pair('E1 对齐 D=1',aligned),pair('E1 tick D=1',tick),pair('E1 tick D=1.25',cross),
       pair('E2 D=2 α=1.2 ρ=0.2',first('E2',D=2,alpha=1.2,rho=.2)),
       pair('E3 acc=0.5',select('E3')[0]),pair('E3 acc='+acc['acc'],acc),pair('E4 D=2 最大降幅',best),
       pair('E5 最大降幅',retry),pair('E6 压力 α=0.8 ρ=0.4 D=1',first('E6',arm='stress',alpha=.8,rho=.4,D=1)),
       pair('E6 压力 α=0.8 ρ=0.7 D=1',example)])

say('''## 局限、行数与复现

这是离散事件模拟，未测 Fabric 实网、共识开销、热点漂移或组内 CPU 加速。有限到达后排空的有效吞吐受最后一批重试影响，不能当作稳态容量。重载时放弃者被排除在 P99 之外，需结合放弃率和违约率阅读。高压力臂还会提高热点写负载，不能把变化全部归因于资源限制。扫描优选是样本内描述，不代表未测参数或显著性保证。

|组|派活书比较格|附加比较格|原始行|汇总行|
|---|---|---|---|---|
|E1|7|7 个对齐复现|840|28|
|E2|32|0|1920|64|
|E3|8|0|480|16|
|E4|24|25 个 D=2 交叉点|2940|98|
|E5|6|0|360|12|
|E6|12|12 个原标定对照|1440|48|
|合计|89|44|7980|266|

每个比较格对应两策略 × 30 种子，含跨组重复和 E4 公共点。相同配置复用同一模拟结果，重复行不增加样本数。experiment、arm 和各参数定位格，trace_id 验证配对。主网格按 E1 tick、E2 map、E3 accuracy、E4 threshold 与 aging、E5 retry、E6 stress 筛选，共 5340 行。

本目录执行 `./reproduce.sh`，用 g++（C++17）编译排序模块，运行 13 项单元测试，再用 Python 3 跑四个工作进程、汇总、制图、写报告和独立复核。依赖 NumPy、Matplotlib、Pillow，无需联网。排序模块逐笔选择最早兼容组，与 Python 逐轮扫描做对照测试。可用 `./reproduce.sh --analyze` 从原始 CSV 重建，或用 `python3 -B verify_v32.py` 单独复核。

[原始结果](results_raw.csv) · [均值及区间](results_summary.csv) · [配对差及区间](paired_diffs.csv) · [逐格判定](decisions.csv)''')
Path('REPORT_V32.md').write_text('\n'.join(lines),encoding='utf-8')
