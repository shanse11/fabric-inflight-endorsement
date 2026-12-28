"""Render the V3.1 findings and full decision tables from the audited data."""
import csv
from itertools import product
from pathlib import Path
from statistics import fmean

P = ('FIFO','G_group','BG1','BG2','RG2','CG','BG2R')
D = (1,2,3,5)
AR = list(product((.8,1.2),(.4,.7)))


def load(name):
    with open(name+'.csv', newline='') as f:
        return list(csv.DictReader(f))


def key(r):
    return int(r['keys']), float(r['alpha']), int(r['D']), float(r['rho_hot'])


summary = {(*key(r), r['policy']):r for r in load('results_summary')}
pairs = {(*key(r), r['candidate']):r for r in load('paired_diffs')}
decisions = {(*key(r), r['candidate']):r for r in load('decisions')}
legacy = load('v3_b1')


def metric(p, field, d=3, n=24):
    return float(summary[n,1.2,d,.7,p][field+'_mean'])


def ci(r, field, scale=1, precision=2):
    m,l,h = (float(r[field+'_'+s])*scale for s in ('mean','lo','hi'))
    return f'{m:.{precision}f} [{l:.{precision}f}, {h:.{precision}f}]'


out = []
def prose(s):
    out.extend((s.strip(),''))


def row(*items):
    out.append('|'+'|'.join(map(str,items))+'|')


def table(head):
    row(*head.split('|'))
    row(*['---']*(head.count('|')+1))


def end():
    out.append('')


prose(f"""
# Fabric V3.1｜仅一个区块的窗口通过，长窗口维持 NO-GO

## 一页结论

**问题。** 交易先读版本，再等背书、排序和提交。等候期间若别的交易抢先改写同一键，读到的版本就会过期。能否在背书前错开热点交易，既少做无用功，又让最慢的交易及时完成？

**做法。** 保留 V3 的分组提交 G，分别叠加两档热点写准入、读者准入、快照刷新和重试放行。用相同到达轨迹比较 30 个配对种子，主网格 3,360 次运行，另做 420 次密度敏感性运行。FIFO 只作参照。每个候选都与同格 G 比，作废率相对下降至少 30%、成功交易 P99 上升不超过 20%、有效吞吐不降才通过。

**结果。** 只有 BG1 在 D=1 通过。此时每个预测热点键通常只有一笔写在途，下一次背书就能读到上一块的新版本。四格作废率相对下降 51.60%–65.13%，P99 均下降。以 α=1.2、ρ=0.7 为例，作废率从 {metric('G_group','invalid_rate',1):.2%} 降至 {metric('BG1','invalid_rate',1):.2%}，P99 从 12.0 降到 8.0 块，吞吐从 3.1406 升至 3.1672 笔/块。

**适用域。** 联合达标的分界落在 D=1 与 D=2 之间。D=2 已有中间块能改写读集，限流累积的等待还会随重试重复。相同代表格下 BG1 的 P99 从 G 的 29.0 块升至 108.5 块。D=3、5 在本轮覆盖的 V3 范围内合计 **0/8 格**通过。D≤2 在 V3 原继续线范围外，短窗口结果不能推翻 V3 的 NO-GO。建议只在可把窗口稳定压至一块时进一步验证 BG1，长窗口转向减少重复背书、抑制同步重试或缩短背书本身。

|D（块）|范围|通过场景|通过候选×格|作废率最大相对降幅|取得最大降幅的策略（α，ρ）|
|---|---|---|---|---|---|
""")
out.pop()
for d in D:
    group = [r for k,r in decisions.items() if k[2] == d]
    passed = [r for r in group if r['passed']=='True']
    best = max(group,key=lambda r:float(r['invalid_reduction']))
    row(d,'短窗口探索' if d<=2 else 'V3 原范围',
        f'{len(set(map(key,passed)))}/4',f'{len(passed)}/20',
        f"{float(best['invalid_reduction']):.2%}",f"{best['candidate']}（{best['alpha']}，{best['rho_hot']}）")
end()
prose("""
**淘汰线核对。** V3 的严格淘汰条件要求所有非过载场景改善均低于 10%，或只有过载场景改善。本轮非过载格已有超过 10% 的改善，连 D=3 的 CG 也有一格达到 12.80%。因此本轮未重新触发这条全局淘汰线。长窗口停止推进的依据是三项联合判定全败和本轮预定的适用域规则。

## D=2 的分界（crossover）

四组 α、ρ 在 D=1 都由 BG1 通过，到 D=2 全部失去联合达标资格。低负载下，α=1.2、ρ=0.4 的 BG1 作废率下降 35.52%，吞吐增加 0.0194 笔/块，但 P99 上升 35.44%，单独这一项就超过上限。其余三格在 D=2 连 30% 的降幅也未达到。只测整数块，无法定位更细的临界时长。

下表固定 α=1.2、ρ=0.7。各作废率都除以提交尝试数，P99 单位为块，强放为每种子累计次数的均值。
""")
table('D|策略|同块|在途|总作废|P99|准入等待占比|强放|平均重试|吞吐')
for d,p in product(D,('G_group','BG1')):
    row(d,p,*(f'{metric(p,m,d):.2%}' for m in ('same_rate','expiry_rate','invalid_rate')),
        f"{metric(p,'p99',d):.1f}",f"{metric(p,'admission_share',d):.2%}",
        f"{metric(p,'forced',d):.1f}",f"{metric(p,'avg_retries',d):.3f}",f"{metric(p,'throughput',d):.4f}")
end()
prose("""
D=1 的主网格没有在途过期，BG1 的收益全部来自减少同块冲突。代表格到 D=2 时，BG1 的在途过期率已达 40.33%，强放从每轮 0.5 次升到 1074.8 次。阈值只限制预测热点写，读者、次要读键和漏判仍能过期。以上是机制与计数的对应关系，各因素的独立因果贡献尚未识别。

![主网格作废率随背书延迟变化](invalid_vs_delay.png)

## 与 V3 对照及机制诊断

以下固定 α=1.2、D=3、ρ=0.7。在同一批轨迹上额外复现原版 B1，只用于复核，详见 [B1 逐种子数据](v3_b1.csv)。G 和 B1 均复现 V3 报告中的作废率，容差各为 0.1 个百分点。
""")
table('策略|作废率|在途|同块|含刷新浪费|P99|吞吐|放弃率|准入等待占比|强放|20 块违约率')
for p in ('B1',)+P:
    def value(m):
        return fmean(float(r[m]) for r in legacy) if p=='B1' else metric(p,m)
    row(p,*(f'{value(m):.2%}' for m in ('invalid_rate','expiry_rate','same_rate','waste_incl_refresh')),
        f"{value('p99'):.1f}",f"{value('throughput'):.4f}",f"{value('abandonment'):.2%}",
        f"{value('admission_share'):.2%}",f"{value('forced'):.1f}",f"{value('deadline_rate'):.2%}")
end()
prose(f"""
- **叠加 G。** B1 的作废率为 88.22%，叠加 G 后 BG1 降到 74.17%，相对 G 的 76.26% 只降 2.74%。强放仍有 1743.9 次，P99 比 G 高 200.55%。
- **读者准入。** RG2 相比 BG2 把同块率从 13.32% 降到 11.76%，在途率却从 60.66% 升到 66.11%。读者也占配额，准入等待占比达到 64.46%，总作废超过 G。
- **放行重试。** BG2R 相比 BG2 将强放从 1577.2 次降至 194.7 次，P99 从 125.8 缩到 43.7 块。每轮放行 {metric('BG2R','retry_pass'):.1f} 次重试，其中 {metric('BG2R','retry_hot'):.1f} 次触及预测热点写，{metric('BG2R','retry_over_limit'):.1f} 次放行时已达阈值。相对 G 的 P99 仅升 3.23%，但作废率只降 1.10%，吞吐少 {metric('G_group','throughput')-metric('BG2R','throughput'):.4f} 笔/块。尾延迟恢复并未带来足够的重试收敛。
- **快照刷新。** CG 每轮额外背书 {metric('CG','refreshes'):.1f} 次。已提交尝试的作废率降至 73.30%，把被替代背书计入浪费后却达到 83.60%，高于 G。D=1 入池前没有更早的冲突块，CG 与 G 完全重合。

![两个窗口下的作废率与成功交易 P99](tradeoff.png)

## 逐格判定

以下各表按固定候选分别列出，避免事后挑选掩盖失败。作废降幅为 1−候选均值/G 均值，负值表示作废更多。P99 变化为候选均值/G 均值−1，Δ吞吐为候选减 G（成功笔/块）。末列 I、L、T 分别指作废率、P99、吞吐未过线。D=1、2 仅按同样门槛探索，独立于 V3 原范围。
""")
for d in D:
    prose(f"### D={d}｜"+('短窗口探索，V3 原判定范围外' if d<=2 else 'V3 原判定范围内'))
    table('α|ρ|候选|G 作废|候选作废|相对降幅|G P99|候选 P99|P99 变化|Δ吞吐|判定或未过项')
    for (a,r),p in product(AR,P[2:]):
        v = decisions[24,a,d,r,p]
        fail = ' '.join(t for t,k in zip('ILT',('invalid_ok','p99_ok','throughput_ok')) if v[k]=='False')
        row(a,r,p,*(f'{float(v[m]):.2%}' for m in ('g_invalid','candidate_invalid','invalid_reduction')),
            *(f'{float(v[m]):.1f}' for m in ('g_p99','candidate_p99')),
            f"{float(v['p99_change']):+.2%}",f"{float(v['throughput_diff']):+.4f}",fail or '**通过**')
    end()
prose("""
### BG1 − G 配对差与 95% CI

配对差使用绝对差，作废率单位为百分点。所有候选及密度敏感性的完整结果见 [配对差](paired_diffs.csv)。α=0.8、ρ=0.4、D=1 的吞吐差区间跨零。按预注册点估计仍通过，不能据此断言该格吞吐有显著提升。
""")
table('D|α|ρ|作废率差（百分点）|P99 差（块）|吞吐差（笔/块）')
for d,(a,r) in product(D,AR):
    x = pairs[24,a,d,r,'BG1']
    row(d,a,r,ci(x,'invalid_rate',100),ci(x,'p99'),ci(x,'throughput',1,4))
end()
prose("""
## 密度敏感性｜单列，不参与判定

固定 α=1.2、ρ=0.7。下表为作废率 / P99（块）。当键数从 24 变为 100、写概率从 0.5 降到 0.3，D=3 的 G 作废率下降，但 BG1 的 P99 仍约为 G 的三倍。减少冲突密度后，长窗口的成本仍然明显。维持同一热点写负载需要同时增加外部到达强度，无法把变化单独归因于键数或写概率。
""")
table('策略|D=1，24 键|D=1，100 键|D=3，24 键|D=3，100 键')
for p in P:
    row(p,*(f"{metric(p,'invalid_rate',d,n):.2%} / {metric(p,'p99',d,n):.1f}"
            for d,n in product((1,3),(24,100))))
end()
prose("""
![密度对照，固定最热键外部写负载](density.png)

## 模型、负载与统计

**负载。** 模拟器按 ../experiment/sim_v3.py 扩展。每种子生成 300 块泊松到达后排空。键按排名 i 取 Zipf 概率 pᵢ∝i⁻ᵅ，均匀取 m∈{1,2,3}，独立有放回抽 m 次，去重成读集。以概率 w 写入，从 1 到 m 均匀选前缀长度 j，前 j 次抽取去重为写集。最热键被写概率为 Q₁=(w/3)Σₘ(1/m)Σⱼ₌₁ᵐ[1−(1−p₁)ʲ]，外部强度 λ=ρ/Q₁。实测 ρ 仅统计第一键外部写次数除以 300，重试不计。按设计负载分格。
""")
table('键数|w|α|目标 ρ|λ（笔/块）|实测 ρ [95% CI]')
for n,a,r in [(24,a,r) for a,r in AR]+[(100,1.2,.7)]:
    v = summary[n,a,1,r,'G_group']
    row(n,v['write_prob'],a,r,f"{float(v['arrival_rate']):.3f}",ci(v,'observed_rho',1,3))
end()
prose("""
**时序。** 每块先释放到期背书槽，CG 在本块提交前检查到期快照，若过期则回队列重新背书，每次客户端尝试最多刷新一次，完整再付 D 块。排序池每块取至多 64 笔，按真实读集校验，包括只读交易。若在本块开始前已失效则归在途，否则归同块。记录版本与末次写块，同键版本差至少为二或存在更早的过期键都优先归在途。成功写入后才开始新背书，立即读取快照，占用 192 个槽之一，D 块后到期。作废退避一块，最多重试 10 次，第 11 次失败放弃。到期重试先于同块新到达入队，已有等待者保留顺序。

**预测与分组。** 写交易以真实写集、只读以真实读集是否触及前五键划分热冷，供延迟分层。独立随机流按 acc=0.85 生成标签，重试复用。漏判用冷键替代预测热点，误报加入热点，验证仍用真实版本。G 按入池等待每满三块优先级提高一级，其次只读优先、预测读集小者优先，余者稳定排序。逐轮贪心构建预测无冲突组，组间串行，组内按确定顺序验证，不另计 CPU 加速。FIFO 按入池顺序提交。

**准入。** 五个候选都使用 G。BG1、BG2 分别限制每个预测热点写键在途数为 1、2，RG2 对预测读集中的所有热点键计数，含只读和写交易的非写入读键。计数从开始背书持续至提交校验。任一受限键达阈即暂缓，继续检查后续交易。等满 8 块且有槽时越阈放行计 forced。BG2R 仅首次尝试受 BG2 限制，重试不受阈值和老化限制，仍占槽且计入首次尝试看到的在途数。retry_pass 计全部豁免重试，retry_hot 与 retry_over_limit 分别计其中预测热点写和实际触及饱和阈值的子集。CG 无准入阈值。

**分母。** 总、同块、在途作废率都除以提交尝试数。waste 为作废数除以总背书，refresh_share 单列刷新，waste_incl_refresh 把被刷新替代的背书也计为浪费。吞吐为成功数除以含排空的经过块间隔数，最少 300。完成、放弃、重试均以原到达数为分母，违约含放弃及成功耗时超过 20 块。逐种子按首次到达到最终成功取最近秩 P50/P99，分总体、热、冷。准入占比为阈值拦截块数除以全体至成功或放弃的累计耗时。无槽、排序等待另列。

**统计。** 主网格 2×4×2 格，敏感性 2 格，每格 7 策略、种子 3000–3029。同键数、写概率、α、ρ 和种子的各 D 及策略共用不可变轨迹，可用 trace_id 审核。各指标先逐种子计算，等权均值的 95% CI 为均值 ± t₀.₉₇₅,₂₉ × 样本标准差/√30。配对区间先逐种子相减。判定用未舍入均值，固定 G 为唯一基线，不对区间作多重比较校正，也不把区间当作额外门槛。

## 局限与复现

纯模拟，未部署真实 Fabric。固定窗口、静态热点、标签误差、有限到达期和排空规则都可能影响结果。吞吐不等价于稳态容量。P99 排除放弃者，应结合完成率与违约率阅读。网格没有覆盖 V3 的 ρ=0.95 或过载点，结论限于实测条件。

在本目录执行 `./reproduce.sh`。14 项单元测试全部通过，再运行全网格、制图、生成报告和独立复核。测试开发时修正一次 CG 测例的写入时刻，使写入发生在刷新检查前的块，模拟语义没有调整。未按结果调参。模拟与统计只依赖 Python 标准库，绘图使用 Matplotlib 3.6.3，PNG 检查使用 Pillow。离线从已有原始数据重建可执行 `./reproduce.sh --analyze`，单独复核用 `python3 -B verify_v31.py`。

[原始数据](results_raw.csv) 共 3,780 行。[逐格汇总](results_summary.csv) 共 126 行，[配对差](paired_diffs.csv) 共 90 行，字段后缀 mean、lo、hi 为均值与 95% 区间两端。[逐候选判定](decisions.csv) 共 80 行，scope 区分短窗口与 V3 范围。B1 复现数据单列，不混入主网格。
""")
Path('REPORT_V31.md').write_text('\n'.join(out),encoding='utf-8')
