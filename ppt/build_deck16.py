"""Run ~/workspace/pptx-venv/bin/python3 build_deck16.py to rebuild the PPTX, PDF and PNG proofs."""
import os, sys, re, subprocess, tempfile, zipfile, ctypes as ct
from copy import deepcopy
from pathlib import Path
from itertools import combinations
from lxml import etree as ET
from pptx import Presentation
from pptx.util import Inches as I, Pt
from pptx.oxml.ns import qn
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.dml.color import RGBColor

BASE=Path(__file__).resolve().parent
WS=BASE.parents[1]
TEMPLATE=WS/'user/files/26_1222________-.pptx'
PRIMARY=BASE.parent/'experiment'
CONTROLS=BASE.parent/'experiment-v31'
BOUNDARY=BASE.parent/'experiment-v32'
IMAGES={7:PRIMARY/'invalid_vs_delay.png',9:BOUNDARY/'E1.png',10:BOUNDARY/'E2.png'}
PROOFS=BASE/'rendered'
NAVY,RED,INK,GRAY,TINT,GRID,WHITE='14284B','C00000','24364D','52647A','EAF0F5','D8E0E9','FFFFFF'
FONT='Noto Sans CJK SC'
TITLES=['第十六周组会汇报','本周工作总览','研究问题与目的','现有工作与研究定位',
        '窗口越长，交易越容易作废','实验设计与判定标准','长窗口下，单靠写入限流未达标',
        '为什么长窗口下限流仍会失败？','窗口多长时，分组加限流还能达标？','达标条件地图',
        '适用范围与创新定位','下周工作']
SUB=['Fabric 在途背书冲突控制与限流的适用边界',
     '背书前让热点写入错开，在哪些条件下能少作废，又不拖慢交易？',
     '两笔交易读到同一份数据时，先提交的一笔写入新版本，另一笔就可能作废。',
     '区分块内与跨块冲突、提前检测、分组和锁定都有先例。区别在于何时、如何干预。',
     '从读取版本到提交校验，等得越久，其他交易就越有机会改写同一份数据。',
     '让不同策略处理同一批交易，比较作废率、尾延迟和有效吞吐。',
     '窗口为 3 或 5 个区块时，12 组判定场景中没有一组达标（0/12）。',
     '窗口越长，读到的数据越容易过期。重试时再次排队，等待时间还会累加。',
     '按四分之一个区块细测，代表场景中两种到达方式都在 1.00 个区块时达标，1.25 个区块时失效。',
     '窗口从一个区块延长至两个区块，达标场景从 9/16 减至 4/16，且仅限低负载。',
     '在真实 Fabric 网络中验证限流前，需要先确认窗口、热点分布和资源余量。',
     '下周从两条路线中选一条，关键看真实 Fabric 能否把窗口稳定压到一个区块。']
OUT=BASE/(TITLES[0]+'.pptx')
N=len(TITLES)
RUN_COUNTS=(9450,3780,7980)
TOTAL=f'{sum(RUN_COUNTS):,}'
KEYS={2:[TOTAL],6:[TOTAL,'30%','20%'],7:['76.26%','88.22%','42.3','131.0','27/27'],
      8:['77.87%','83.60%','1.10%','8.83%','0/6','0/36'],
      9:['1.00','1.25','38.52%','7.25%','51.60%','65.13%'],
      10:['9/16','4/16','0.7','60%','k=1'],11:['1/12','40']}
FORBIDDEN=re.compile(r'V3(?:[.][12])?|NO-GO|请老师|拍板|第十五周|指定|CLTA|TODO|lorem|ipsum|\[insert',re.I)
rgb=RGBColor.from_string

def fill(o,color):
    o.fill.solid()
    o.fill.fore_color.rgb=rgb(color)

def rect(s,x,y,w,h,color):
    o=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,*map(I,(x,y,w,h)))
    fill(o,color)
    o.line.fill.background()
    for style in o._element.xpath('./p:style'):
        o._element.remove(style)

def write(tf,msg,size,color=INK,bold=False,align=PP_ALIGN.LEFT,spacing=1.35):
    tf.clear()
    tf.word_wrap=False
    tf.auto_size=MSO_AUTO_SIZE.NONE
    tf.vertical_anchor=MSO_ANCHOR.MIDDLE
    tf.margin_top=tf.margin_bottom=tf.margin_left=tf.margin_right=0
    for i,line in enumerate(msg.split('\n')):
        p=tf.add_paragraph() if i else tf.paragraphs[0]
        p.alignment=align
        p.space_before=p.space_after=Pt(0)
        p.line_spacing=Pt(size*spacing)
        r=p.add_run()
        r.text=line
        r.font.name=FONT
        r.font.size=Pt(size)
        r.font.bold=bold
        r.font.color.rgb=rgb(color)
        rp=r._r.get_or_add_rPr()
        rp.set('lang','zh-CN')
        for k in ('ea','cs'):
            ET.SubElement(rp,qn('a:'+k),typeface=FONT)

def text(s,x,y,w,h,msg,size=17,color=INK,bold=False,align=PP_ALIGN.LEFT):
    a=s.shapes.add_textbox(*map(I,(x,y,w,h)))
    a.name=msg.splitlines()[0][:35]
    write(a.text_frame,msg,size,color,bold,align)
    return a

def heading(s,x,y,w,msg):
    text(s,x,y,w,.40,msg,18,NAVY,True)
    rect(s,x,y+.45,w,.018,GRID)

def conclusion(s,main,detail=None):
    y=5.88 if detail else 6.04
    rect(s,.58,y,12.17,6.73-y,TINT)
    rect(s,.58,y,.05,6.73-y,RED)
    text(s,.80,y+.02,11.82,.40 if detail else .63,main,17,NAVY,True)
    if detail:
        text(s,.80,y+.43,11.82,.36,detail,14.5,INK)

def figure(s,n,y,width,top,bottom):
    # Native cropping preserves the original PNG and lets PowerPoint restore it.
    pic=s.shapes.add_picture(str(IMAGES[n]),I((13.33333-width)/2),I(y),width=I(width))
    pic.height=round(pic.height*(1-top-bottom))
    pic.crop_top,pic.crop_bottom=top,bottom

def rows(s,items,y=1.99,step=1.25,split=4.05,tags=None):
    for i,(label,desc) in enumerate(items):
        top=y+step*i
        h=step-.13
        if i%2==0: rect(s,.58,top,12.17,h,TINT)
        text(s,.78,top,.82,h,tags[i] if tags else f'{i+1:02d}',26,RED,True)
        text(s,1.75,top,split-1.85,h,label,21,NAVY,True)
        text(s,split,top,12.63-split,h,desc,16.5)

def table(s,x,y,widths,heights,data,size=16,numbers=False):
    tab=s.shapes.add_table(len(data),len(widths),*map(I,(x,y,sum(widths),sum(heights)))).table
    tab.first_row=tab.horz_banding=False
    for c,w in zip(tab.columns,widths): c.width=I(w)
    for i,row in enumerate(data):
        tab.rows[i].height=I(heights[i])
        for j,value in enumerate(row):
            cell=tab.cell(i,j)
            fill(cell,NAVY if i==0 else TINT if i%2 else WHITE)
            pr=cell._tc.get_or_add_tcPr()
            for k,edge in enumerate('LRTB'):
                ln=ET.Element(qn('a:ln'+edge),w='13000')
                ET.SubElement(ET.SubElement(ln,qn('a:solidFill')),qn('a:srgbClr'),val=WHITE if i==0 else GRID)
                pr.insert(k,ln)
            write(cell.text_frame,value,size if i else size-.5,
                  WHITE if not i else NAVY if j==0 else INK, not i or j==0,
                  PP_ALIGN.RIGHT if numbers and j else PP_ALIGN.LEFT)
            cell.margin_left=cell.margin_right=I(.13)
            cell.margin_top=cell.margin_bottom=0
            cell.vertical_anchor=MSO_ANCHOR.MIDDLE

def prepare():
    p=Presentation(TEMPLATE)
    assert len(p.slides)==9
    # Retain the actual cover, master, heading bands, footer rules and title frames.
    assert len(SUB)==N==12
    while len(p.slides)<N:
        last=p.slides.add_slide(p.slides[8].slide_layout)
        for a in list(p.slides[8].shapes)[:7]:
            last.shapes._spTree.insert_element_before(deepcopy(a._element),'p:extLst')
    for node in p._element.xpath('./p:notesMasterIdLst'):
        p._element.remove(node)
    for part in [p.part]+[s.part for s in p.slides]:
        for rel in list(part.rels.values()):
            if rel.reltype.rsplit('/',1)[-1] in ('notesMaster','notesSlide','chart'):
                part.drop_rel(rel.rId)
    for i,s in enumerate(p.slides):
        if not i:
            fill(s.background,NAVY)
            fill(s.shapes[0],RED)
            for a,value in zip(list(s.shapes)[1:],[TITLES[0],'杨帆','2026 年 12 月 29 日']):
                runs=a.text_frame.paragraphs[0].runs
                runs[0].text=value
                for r in runs[1:]:r.text=''
            text(s,.92,3.30,11.78,.72,SUB[0],24,'DCE7F2',True)
            text(s,11.46,6.99,1.29,.33,f'1 / {N}',11,'DCE7F2',False,PP_ALIGN.RIGHT).name='Slide number'
            continue
        parts=list(s.shapes)
        fill(parts[0],NAVY)
        fill(parts[1],RED)
        for a in parts[2:]:
            if a.name=='Title':
                write(a.text_frame,TITLES[i],30,WHITE,True)
            elif a.name=='Subtitle':
                write(a.text_frame,SUB[i],18,NAVY if 2<=i<=10 else GRAY,2<=i<=10)
            elif a.name=='Slide number':
                write(a.text_frame,f'{i+1} / {N}',11,GRAY,False,PP_ALIGN.RIGHT)
            elif a.name=='Footer':
                write(a.text_frame,TITLES[0]+'   杨帆',11,GRAY)
            elif a is not parts[4]:
                a._element.getparent().remove(a._element)
        if i+1 in (2,6,7) and not any(a.name=='Footer' for a in s.shapes):
            text(s,.583,6.99,7.812,.333,TITLES[0]+'   杨帆',11,GRAY).name='Footer'
    cp=p.core_properties
    cp.title,cp.subject,cp.author,cp.last_modified_by=TITLES[0],SUB[0],'杨帆','杨帆'
    cp.comments=cp.keywords=''
    app=next(part for part in p.part.package.iter_parts() if str(part.partname)=='/docProps/app.xml')
    root=ET.fromstring(app.blob)
    for child in list(root):
        name=ET.QName(child).localname
        if name in ('Slides','Notes'):child.text=str(N) if name=='Slides' else '0'
        if name in ('HeadingPairs','TitlesOfParts','Words','Paragraphs','TotalTime'):root.remove(child)
    app.blob=ET.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
    return p

def build():
    p=prepare()
    s=p.slides[1]
    rows(s,[
        ('文献定位','已有研究能识别跨块冲突，也能把不冲突的交易分组。\n本周研究在哪些条件下，背书前多等一会儿能减少作废。'),
        ('实验研究',f'共 {TOTAL} 次模拟（含复用结果），比较分组、限流及两者结合的效果。\n再改变窗口、负载和资源条件，检验限流的收益能否保持。')],1.99,1.83,3.80)
    conclusion(s,'窗口短、热点集中且负载适中时，在分组基础上加限流，可以减少作废并缩短尾延迟。',
               '窗口延长到两个区块后，只有少数低负载场景仍能同时满足三项要求。')

    s=p.slides[2]
    steps=[('背书时读取','交易甲读取账户余额，\n记下当时的版本。'),
           ('另一笔交易先提交','交易乙先改了同一账户，\n账本中的版本随之更新。'),
           ('提交时校验','交易甲仍带着旧版本，\n校验失败，这次提交作废。')]
    for i,(a,b) in enumerate(steps):
        x=.58+i*4.17
        rect(s,x,2.04,3.83,1.95,TINT)
        text(s,x+.17,2.17,3.53,.5,a,19,RED if i==2 else NAVY,True)
        text(s,x+.17,2.79,3.54,.94,b,16.5)
        if i!=2:rect(s,x+3.83,2.98,.34,.045,NAVY)
    heading(s,.58,4.32,12.17,'把等待放到读取版本之前')
    text(s,.58,4.92,12.16,.78,'如果已有交易在改写同一热点，就让后来的交易稍等再背书。这样它有机会直接读到新版本。',17)
    conclusion(s,'目标是在不改 Fabric 内核和交易语义的前提下，减少作废，也不拖慢最慢的那批交易。')

    s=p.slides[3]
    table(s,.58,1.97,[2.53,3.03,6.61],[.56,.80,.80,.9,.85],[
        ['干预时点','代表工作','如何处理冲突'],
        ['执行后','Fabric++','区分块内与跨块冲突，重排交易或提前中止。'],
        ['背书后、排序时','Fabric-HT','在排序节点提前检测块间冲突，避免无效交易入链。'],
        ['执行前','Auriga、PreFabric','Auriga 把预计不冲突的交易分组。\nPreFabric 先锁定交易要用的键。'],
        ['背书前','本课题','同一热点的在途写入达到上限，就暂缓背书。\n等得太久就放行，避免交易一直排队。']],15)
    conclusion(s,'拟研究窗口感知的软准入，联合评估作废率、尾延迟、有效吞吐、公平性和背书浪费。')

    s=p.slides[4]
    text(s,.59,1.82,12.1,.38,'泊松近似模型　作废概率 ≈ 1 − exp(−有效改写速率 × 窗口时长)',14,GRAY)
    rows(s,[
        ('推迟背书','等前一笔写入提交后再读取，版本更新鲜，\n代价是热点交易排队更久。'),
        ('热点优先','让热点交易先走，缩短它们的等待时间，\n代价是冷门交易要让路，公平性变差。'),
        ('刷新快照','发现版本过期就重新读取并背书，\n代价是多消耗一轮背书算力。')],2.37,1.16,4.06)
    conclusion(s,'如果同一热点的写入持续超过处理能力，队列就会越积越长。只靠调整顺序无法消除过载。')

    s=p.slides[5]
    rows(s,[
        ('模拟设置',f'共 {TOTAL} 次离散事件模拟（含复用结果）。每组用 30 个配对种子，\n让交易连续到达 300 个区块，再处理完队列中的交易。'),
        ('对比策略','先比较分组法和单独限流，再把限流加到分组法上。\n另测读者限流、刷新快照，以及让重试交易绕过限流。'),
        ('测试变量','改变窗口、负载、热点集中度和预测准确率，调整限流阈值、\n老化时间与重试策略，再用更接近实际的资源参数做压力测试。')],1.88,1.28,3.58)
    conclusion(s,'三项须同时达标。作废率相对下降至少 30%，尾延迟增幅不超过 20%，有效吞吐不下降。',
               '尾延迟取成功交易从到达到提交的第 99 百分位（P99）。有效吞吐按每个区块平均成功提交的交易数计算。')

    s=p.slides[6]
    text(s,.58,1.91,4.65,.45,'分组法的作废率更低',18,NAVY,True)
    text(s,.58,2.46,4.65,.68,'在全部非过载场景中，分组法的作废率\n都低于单独限流（27/27）。',15.5)
    table(s,.58,3.39,[1.79,1.30,1.56],[.50,.55,.55],[
        ['代表场景','作废率','尾延迟'],
        ['分组法 G','76.26%','42.3 块'],
        ['限流 B1','88.22%','131.0 块']],14,True)
    text(s,.58,5.12,4.65,.59,'窗口为 3 个区块，热点集中度参数为 1.2，\n负载为 0.7，热点预测准确率为 85%。',13.5,GRAY)
    s.shapes.add_picture(str(IMAGES[7]),I(5.27),I(1.90),width=I(7.48))
    conclusion(s,'单独限流让更多交易作废，最慢的那批交易也等得更久。',
               '保留分组再加限流后，代表场景的作废率降到 74.17%，相比分组法只降低了 2.74%，仍未达标。')

    s=p.slides[7]
    table(s,.58,1.92,[2.65,5.14,4.38],[.53,.79,.79,.79,.79],[
        ['对照机制','观察到的变化','与分组法相比'],
        ['读者也限流','读者占用限流名额，同块冲突减少，\n但更多交易在提交前就已过期。','作废率为 77.87%，\n高于分组法的 76.26%。'],
        ['刷新快照','交易发现快照过期后重新背书，\n提交时的作废率降到 73.30%。','作废率只降低了 3.89%，\n含刷新的背书浪费率为 83.60%。'],
        ['重试绕过限流','让重试交易直接排队背书，\n尾延迟从 125.8 块缩短至 43.7 块。','作废率仅下降 1.10%，\n有效吞吐也下降。'],
        ['指数退避与抖动','拉长重试间隔或随机错开重试时间，\n作废率最多降低 8.83%。','算上固定退避，三种重试策略\n在两档窗口下均未达标（0/6）。']],15)
    conclusion(s,'调整限流参数或重试方式都没能解决长窗口下的冲突。',
               '前三项测试的窗口为三块，重试测试的窗口为两块和三块。两块窗口下，阈值与老化时间的组合均未达标（0/36）。')

    s=p.slides[8]
    text(s,.58,1.85,12.17,.36,'图中按四分之一区块记录到达时间。蓝线为分组法（G），绿线为分组加限流（BG1），每个热点限一笔在途写入。',14,GRAY)
    figure(s,9,2.32,12.17,.078,.516)
    conclusion(s,'逐刻度到达时，窗口从 1.00 延长到 1.25 个区块，作废率相对降幅从 38.52% 缩至 7.25%。',
               '按整块到达时，窗口为一个区块的四组场景均达标，作废率相对下降 51.60%–65.13%，尾延迟也都缩短了。')

    s=p.slides[9]
    figure(s,10,1.85,10.42,.099,.085)
    conclusion(s,'一个区块时，热点集中且负载不超过 0.7 的场景均达标。每格依次显示作废率降幅和尾延迟变化。',
               '短窗口代表场景中，预测准确率达到 60% 即可达标。优选每个热点限一笔在途写入（k=1），老化时间至少设为 8 块。')

    s=p.slides[10]
    rows(s,[
        ('窗口与热点','优先验证窗口稳定在一个区块以内、访问集中在少数热点的场景。\n当窗口变长，其他交易更有机会改写已经读过的数据。'),
        ('负载与资源','确认热点写入负载适中，区块容量和背书并发都有余量。\n窗口为两个区块时，达标场景的热点写入负载最高只有 0.4。'),
        ('外推限制','用 1000 个键做资源压力测试，每块最多提交 50 笔，仅 1/12 组达标。\n该组每块平均到达 40 笔，窗口为一块。结果不能直接外推到实网。')],1.89,1.27,3.75)
    conclusion(s,'本研究聚焦背书前的软准入，根据窗口长短决定是否对热点写入限流。',
               '以分组法为对照，同时检验作废率、尾延迟和有效吞吐，并跟踪冷门交易的等待时间与额外背书开销。')

    s=p.slides[11]
    for x,title,focus,intro,first in [
        (.58,'路线甲　继续验证 Fabric','实测背书到提交的时间','搭建 Fabric 测试网络，用实测数据校准\n模拟，并在网关实现热点预测器。','实测从读取版本到提交校验的窗口分布，\n统计窗口不超过一个区块的交易占比。'),
        (6.91,'路线乙　验证比特币选币策略','比特币选币的增量评分','选择付款所需的输入时，只给这次选择\n新增的来源关联计分，避免重复计价。','先实现增量评分，再用同一批标签有误的\n钱包，对比新算法与标签感知法的选币结果。')]:
        heading(s,x,1.99,5.84,title)
        text(s,x,2.58,5.84,.63,focus,23,NAVY,True)
        text(s,x,3.30,5.84,.88,intro,16.5)
        text(s,x,4.43,5.84,.38,'第一步',16.5,RED,True)
        text(s,x,4.92,5.84,.82,first,16)
    conclusion(s,'若能把窗口稳定压到一个区块，就验证分组加限流。否则，转向比特币选币的增量评分。')
    p.save(OUT)
def export(src, profile):
    lib='/usr/lib/libreoffice/program'
    os.environ['SAL_USE_VCLPLUGIN']='svp'
    so=ct.CDLL(lib+'/libmergedlo.so',mode=ct.RTLD_GLOBAL)
    ptr,st=ct.c_void_p,ct.c_char_p
    def method(obj,idx,restype,*types):
        cls=ct.cast(obj,ct.POINTER(ct.POINTER(ptr)))[0]
        return ct.CFUNCTYPE(restype,ptr,*types)(cls[idx])
    so.libreofficekit_hook_2.restype=ptr
    so.libreofficekit_hook_2.argtypes=[st,st]
    office=so.libreofficekit_hook_2(lib.encode(),profile.as_uri().encode())
    if not office: raise RuntimeError('LibreOfficeKit')
    doc=method(office,2,ptr,st)(office,src.as_uri().encode())
    if not doc: raise RuntimeError(method(office,3,st)(office))
    if not method(doc,2,ct.c_int,st,st,st)(doc,src.with_suffix('.pdf').as_uri().encode(),b'pdf',None):
        raise RuntimeError(method(office,3,st)(office))
    method(doc,1,None)(doc)
    method(office,1,None)(office)

def verify():
    from csv import DictReader
    p=Presentation(OUT)
    assert len(p.slides)==N
    with zipfile.ZipFile(OUT) as z:
        assert z.testzip() is None
        for name in z.namelist():
            if name.endswith(('.xml','.rels')):
                assert not FORBIDDEN.search(z.read(name).decode('utf8')),name
        assert not any('/notes' in n for n in z.namelist())
    pdf=OUT.with_suffix('.pdf')
    pages=subprocess.check_output(['pdftotext','-layout',pdf,'-']).decode().rstrip().split('\f')
    assert len(pages)==N
    reports=[(PRIMARY/'REPORT.md').read_text(),(CONTROLS/'REPORT_V31.md').read_text(),
             (BOUNDARY/'REPORT_V32.md').read_text()]
    assert sorted(PROOFS.glob('slide-*.png'))==[PROOFS/f'slide-{n:02}.png' for n in range(1,N+1)]
    compact=lambda t:re.sub(r'\s+','',t)
    for n,s in enumerate(p.slides,1):
        elements=s._element.xpath('.//a:t')
        content='\n'.join(el.text or '' for el in elements)
        assert TITLES[n-1] in content and SUB[n-1] in content
        assert not FORBIDDEN.search(content+pages[n-1])
        assert not s.has_notes_slide
        assert f'{n} / {N}' in content
        for el in elements:
            assert compact(el.text or '') in compact(pages[n-1]),(n,el.text)
        pics=[o.image.blob for o in s.shapes if o.shape_type==MSO_SHAPE_TYPE.PICTURE]
        assert pics==([IMAGES[n].read_bytes()] if n in IMAGES else [])
        for val in KEYS.get(n,[]):
            assert val in content and val in pages[n-1],(n,val)
            if val==TOTAL:
                assert '9,450' in reports[0] and '3,780' in reports[1] and '|7980|' in reports[2]
            else:
                key={'60%':'|0.6|26.69%'}.get(val,val)
                assert any(key in report for report in reports),val
        objects=[]
        for a in s.shapes:
            assert a.left>=0 and a.top>=0 and a.left+a.width<=p.slide_width+2 and a.top+a.height<=p.slide_height+2,(n,a.name)
            if a.has_table or (a.has_text_frame and a.text) or a.shape_type==MSO_SHAPE_TYPE.PICTURE:
                objects.append(a)
        for a,b in combinations(objects,2):
            assert (min(a.left+a.width,b.left+b.width)-max(a.left,b.left)<=2 or
                    min(a.top+a.height,b.top+b.height)-max(a.top,b.top)<=2),(n,a.name,b.name)
        print(n,TITLES[n-1],*KEYS.get(n,[]))
    for directory,count in zip((PRIMARY,CONTROLS,BOUNDARY),RUN_COUNTS):
        with (directory/'results_raw.csv').open() as f:
            assert sum(1 for _ in DictReader(f))==count
    with (PRIMARY/'decisions.csv').open() as f:
        primary_grid=list(DictReader(f))
    assert len(primary_grid)==27 and sum(r['eligible']=='True' for r in primary_grid)==12
    assert all(r['baseline']=='G_group' and float(r['max_reduction'])<0 for r in primary_grid)
    with (CONTROLS/'decisions.csv').open() as f:
        passing=[r for r in DictReader(f) if r['passed']=='True']
    assert len(passing)==4 and all(r['candidate']=='BG1' and r['D']=='1' and float(r['p99_change'])<0 for r in passing)
    gains=[float(r['invalid_reduction']) for r in passing]
    assert [f'{v:.2%}' for v in [min(gains),max(gains)]]==['51.60%','65.13%']
    with (BOUNDARY/'decisions.csv').open() as f:
        trials=list(DictReader(f))
    def select(exp,**filters):
        return [r for r in trials if r['experiment']==exp and
                all(r[k]==v for k,v in filters.items())]
    def passed(r):
        return r['passed']=='True'
    for arm in ('tick','aligned'):
        grid=select('E1',arm=arm)
        assert max(float(r['D']) for r in grid if passed(r))==1
        assert min(float(r['D']) for r in grid if not passed(r))==1.25
    assert [format(float(select('E1',arm='tick',D=d)[0]['invalid_reduction']),'.2%')
            for d in ['1','1.25']]==['38.52%','7.25%']
    for d,count in [('1',9),('2',4)]:
        grid=select('E2',D=d)
        assert len(grid)==16 and sum(map(passed,grid))==count
        for r in grid:
            a,rho=float(r['alpha']),float(r['rho'])
            expected=a>=0.8 and (rho<=0.7 if d=='1' else rho==0.2 or (a==1.6 and rho==0.4))
            assert passed(r)==expected
    assert min(float(r['acc']) for r in select('E3') if passed(r))==0.6
    assert [r['k'] for r in select('E4',arm='threshold',D='1') if passed(r)]==['1']
    long=select('E4',D='2')
    assert len({(r['k'],r['age']) for r in long})==36 and not any(map(passed,long))
    for grid,count,total in [(select('E5'),0,6),(select('E6',arm='stress'),1,12)]:
        assert len(grid)==total and sum(map(passed,grid))==count
    print('Verified both formats, PNGs, original images, reports and decision grids.')

def main():
    build()
    # Use LibreOfficeKit directly to avoid requiring a listening office process.
    # Run the native library in a child so the office profile stays isolated.
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        env=dict(os.environ,HOME=tmp,TMPDIR=tmp,XDG_CACHE_HOME=tmp,XDG_CONFIG_HOME=tmp,
                 PYTHONDONTWRITEBYTECODE='1')
        subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--export',tmp],
                       cwd=BASE,env=env,check=True)
        PROOFS.mkdir(exist_ok=True)
        subprocess.run(['pdftoppm','-png','-scale-to','1600',OUT.with_suffix('.pdf'),
                        PROOFS/'slide'],env=env,check=True)
    verify()

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--export':
        export(OUT,Path(sys.argv[2])/'office')
        # LibreOfficeKit objects are explicitly freed above. Avoid unloading
        # the native libraries a second time in Python's exit handlers.
        os._exit(0)
    main()
