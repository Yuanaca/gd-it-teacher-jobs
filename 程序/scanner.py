"""抓取公告和职位附件。未复核的结果不标成可报。"""
from fetcher import BASE, DATA, SOURCES, dt, page, targets, files, fetch, many, clean
from reader import read_file, SUB, group_type
import json,re,sys
from datetime import datetime,timedelta,timezone
from pathlib import Path
CST=timezone(timedelta(hours=8))
def read(path,default):
    if not path.exists():return default
    return json.loads(path.read_text(encoding='utf-8-sig'))
def write(path,data):
    temp=path.with_suffix(path.suffix+'.part')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.replace(path)
def now():return datetime.now(CST).replace(tzinfo=None,second=0,microsecond=0)
def region_for(source,name):
    return '深汕' if '深汕' in name else source
def interested(title):
    if re.search('公示|考察|拟聘|名单|资格审查|资格复审|准考证|入围|面试|笔试|体检|成绩|考核结果|考试安排|招聘结果|资格审核|测试安排|聘用结果|购买服务项目|招标|中标|招生简章',title) and not re.search('延期|延长报名|补充招聘|岗位调整',title):return False
    return bool(re.search('招聘|急聘|招骋|选聘|引进|招录|选调|招募|诚聘|补录|招考|选拔|招教|补招|延长报名',title) and re.search('信息技术|信息科技|教师|教职|学校|中学|小学|高中|教育|教研|师资|事业单位集中|事业单位统一|事业单位公开招聘工作人员公告',title) and not re.search('卫生健康|工勤|幼儿园专任|保育员|食堂|环卫|校医|医护|体育教练员|财务人员',title))
def grad_only(title):
    title=clean(title)
    return bool(group_type(title,heading=True)=='graduate' and re.search(
        r'(?:面向|限招|限|只招|仅招|专招)[^,。;()]{0,22}?(?:应届毕业生|应届生|20\d{2}(?:年|届)毕业生)',title))
def listpage(s):
    region,name,url=s
    posts=targets(url,ttl=600)
    if not posts:raise ValueError('没有可解析的公告链接')
    return posts
def window(s,year):
    # year 兼容四位年份，也可给出完整发布日期帮助判断跨年窗口。
    posted=dt(str(year))
    base_year=int(posted[:4] or year)
    posted_month=int(posted[5:7]) if posted else None
    s=re.sub(r'(?<=\d)时',':',clean(s)).replace('分','')
    s=re.sub(r'[(](?:星期|周)[一二三四五六日天][)]','',s)
    rx=r'(?:(20\d\d)[年./-])?(\d{1,2})[月./-](\d{1,2})日?(?:上午|下午)?(?:(\d{1,2}):(\d{1,2})?)?'
    def fmt(parts,y,pm=False):
        yr,m,d,h,mi=parts
        hr=int(h or 0)
        if pm and hr<12:hr+=12
        res=datetime(int(yr or y),int(m),int(d),hr,int(mi or 0))
        return res.strftime('%Y-%m-%d %H:%M' if h is not None else '%Y-%m-%d')
    for t in re.finditer(r'(?:报名时间|网络报名|报名日期|报名时段|报名起止时间|网上报名时间|接受报名时间).{0,20}?('+rx+r')(?:起)?(?:至|到|—|-|~)('+rx+r')',s):
        a=t.groups()
        try:
            inferred=base_year
            if not a[1] and posted_month and posted_month-int(a[2])>6:inferred+=1
            if not a[1] and a[7]:inferred=int(a[7])-(int(a[8])<int(a[2]))
            start=fmt(a[1:6],inferred,'下午' in a[0])
            end=fmt(a[7:12],int(start[:4])+(int(a[8])<int(a[2])),'下午' in a[6])
            if start<=end+(' 23:59' if len(end)==10 else ''):return start,end
        except (TypeError,ValueError):continue
    return '',''
def kind(t):
    for key,word in [('雇员','雇员制'),('编外|非在编|非编','编外'),('临聘|代课','临聘'),('员额','员额制'),('在编|事业编','事业编'),('合同制','合同制')]:
        if re.search(key,t):return word
    return '聘用方式待查'
def inspect_article(info):
    u,title,date,region,src=info
    if grad_only(title):return [],[],0
    d=page(u,ttl=3*3600)
    text=clean(''.join(d.xpath('//body//*[self::p or self::td or self::h1]//text()'))) or clean(d.text_content())
    date=date or dt(text[:500])
    start,end=window(text,date or str(now().date()))
    region=region_for(region,title)
    district=re.search('(天河|黄埔|白云|越秀|海珠|增城|花都|荔湾|从化|番禺|南沙|南山|宝安|罗湖|龙华|福田|光明|龙岗|坪山|盐田|大鹏新?)区',title)
    base=dict(url=u,date=date,start=start,end=end,region=region,district=district[0] if district else '',verified=False,status='待核实',kind=kind(title),source=src,category='unknown')
    related=[];tasks=[];read_n=0;matches=[];skip=0
    for addr,label in files(d,u):
        if re.search(r'报名表|简历|信息采集|简章解读|承诺书|参考目录|专业目录|报考指南|资格审查|应聘表|登记表|同意报考|证明材料|证明模板|考生|申请表|流程图|联系方式',label):continue
        if re.search('岗位|职位|需求|计划|一览表|招聘表|学科|汇总表|附件1|招聘公告|岗位表',label) or re.search(r'\.(zip|7z|rar|xlsx?|pdf)$',addr,re.I):related.append((addr,label))
    for addr,label in related[:15]:
        try:
            rows,issues,n=read_file(fetch(addr,ttl=12*3600),addr);read_n+=n
            tasks.extend({'file':addr,'reason':x} for x in issues)
            for r in rows:
                if '教练' in r['role'] and '教师' not in r['role']:continue
                if r['category']=='graduate':skip+=1;continue
                x={**base,**r,'file':addr}
                x['school']=x['school'] or title
                x['region']=region_for(region,x['school'])
                x['note']='机读待核，'+x.pop('trace')+'。'+x['note']
                matches.append(x)
        except Exception as e:tasks.append(dict(file=addr,reason='附件未读 '+label+' '+str(e)[:85]))
    if len(related)>15:tasks.append(dict(file='',reason='附件超出自动检查数'))
    text_all=clean(' '.join(d.xpath('//body//text()[not(ancestor::script) and not(ancestor::style)]')))
    if len(text)<100 or len(text_all)>len(text)+200:text=text_all
    # 简介中的示范校称号、信息技术能力要求与招聘学科不同
    hit=re.search(r'(?:信息技术|信息科技|信息与通信技术|信息与通用技术|信息教师)(?!支撑|应用能力|应用水平|课程融合|与教学融合|应用示范|能力提升|示范学校|设备|中心|管理员|产业|工程师|职业学校|有限公司|服务中心)',text[:120000])
    other_subject=bool(re.search(r'(?:语文|数学|物理|生物|化学|地理|英语|历史|科学|体育|美术|音乐|心理|政治|道法|道德与法治)(?:学科)?(?:教师|老师|代课|\d人|\d名)',text))
    if not start:
        start,end=window(text,date or str(now().date()))
        base.update(start=start,end=end)
        for match in matches:match.update(start=start,end=end)
    if not matches and not skip and (hit or any('命中' in t['reason'] for t in tasks)):
        excerpt=text[max(0,hit.start()-25):hit.end()+75] if hit else next(t['reason'] for t in tasks if '命中' in t['reason'])
        matches.append(dict(**base,school=title,role='信息技术或信息科技线索',code='',count=None,match='待核原文',group='招聘对象待查',file=next((t['file'] for t in tasks if '命中' in t['reason']),''),note='命中关键词，尚未确认招聘学科与资格。'+excerpt))
    if not read_n and not matches and not tasks and not other_subject:tasks.append(dict(file='',reason='无可读岗位表，需核对正文及图片'))
    if re.search('取消|变更|更正|调整|补充公告|延长|延期',title):tasks.append(dict(file='',reason='核对是否变更原岗位或截止时间'))
    return matches,[dict(**base,school=title,**t) for t in tasks],skip
def collect(days=45,selected=None):
    selected=SOURCES if selected is None else selected
    cutoff=(now()-timedelta(days=days)).strftime('%Y-%m-%d')
    sources=[];queue={};omitted=0;todo=[];jobs=[];seen=set()
    for (reg,n,u),result in zip(selected,many(listpage,selected,workers=6)):
        source=dict(name=n,url=u,region=reg)
        if isinstance(result,tuple) and result[0]=='ERROR':
            reason=result[2]
            kind='栏目未读取'
            for pattern,label in [('HTTP Error 40[13]','访问受限'),('HTTP Error 404','页面不存在'),('CERTIFICATE_VERIFY_FAILED','证书校验失败'),('timed out|timeout','连接超时'),('SSL|handshake','安全连接失败'),('没有可解析','未识别列表'),('reset by peer|10054','连接中断')]:
                if re.search(pattern,reason,re.I):
                    kind=label;break
            source.update(status='失败 · '+kind,error=reason)
        else:
            source.update(status='成功 · '+str(len(result))+' 条')
            for link,title,date in result:
                if not interested(title) or (date and date<cutoff):continue
                if grad_only(title):
                    if link not in seen:omitted+=1;seen.add(link)
                    continue
                queue[link]=(link,title,date,reg,n)
        sources.append(source)
    remain=list(queue.values())
    for arg,result in zip(remain,many(inspect_article,remain,workers=4)):
        if isinstance(result,tuple) and result[0]=='ERROR':
            u,t,d,r,n=arg
            todo.append(dict(region=r,school=t,url=u,date=d,source=n,reason='公告读取失败 '+result[2]));continue
        new,issues,skipped=result
        jobs.extend(new);todo.extend(issues)
    return dict(updated=str(now())[:16],sources=sources,jobs=jobs,todo=todo,articles=len(queue),graduateNotices=omitted)
