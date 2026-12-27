"""广深及深汕信息技术教师公开招聘跟踪。默认联网，--render 仅合并复核数据并离线重新排版。"""
import argparse,csv,io,os,re,json
from datetime import datetime,timedelta
from scanner import collect,now,read,write,region_for
from fetcher import BASE,OUT,DATA,clean,CACHE
from reader import group_type
STATE=DATA/'追踪状态.json'
MANUAL=DATA/'人工核实.json'
SITE=OUT/'site'
FIELDS={'region':'地区','district':'区属','school':'学校或招聘单位','role':'学科岗位','code':'岗位代码或序号','count':'计划人数','group':'招聘对象','kind':'聘用方式','status':'报名状态','evidence':'核实情况','date':'公告或平台更新日','start':'开始报名','end':'报名截止','match':'专业初筛（不代表报名资格）','note':'条件摘要','url':'公告或线索','file':'岗位表','source':'来源栏目','first':'首次发现','change':'最近变化'}
def key(x):
    # 优先以同一公告下的原始岗位编码去重，跨批次不合并
    addr=re.sub(r'/mpost_', '/post_',x.get('url','').split('#')[0])
    return (addr,clean(x.get('code')) or clean(x.get('school'))+'|'+clean(x.get('role')))
def dedup(rows):
    result={};aliases={}
    for x in rows:
        k=key(x)
        typ=clean(x.get('code'))
        if typ and len(typ)>8 and not typ.startswith('序号'):
            alias=(x['date'][:7],typ,clean(x['school']).split('(')[0])
            if alias in aliases:result.pop(aliases[alias],None)
            aliases[alias]=k
        result[k]=x
    return list(result.values())
def machine_job(x):
    return bool(not x.get('verified') and x.get('category')=='social'
                and x.get('start') and x.get('end') and x['start'][:10]<=x['end'][:10]
                and x.get('file') and x.get('school') and x.get('code')
                and x.get('count') and re.search('信息技术|信息科技|信息教师',x.get('role',''))
                and '招聘公告' not in x['school'] and '教练' not in x['role'])
def stage(x,t):
    if x.get('status') in ('仅应届','已取消','未见对口岗位','已结束'):return x['status']
    if group_type(x.get('group',''))=='graduate':return '仅应届'
    end=x.get('end','');start=x.get('start','')
    if end:
        cutoff=datetime.fromisoformat(end+(' 23:59' if len(end)==10 else ''))
        if cutoff<t:return '已结束'
    if not end or not (x.get('verified') or machine_job(x)):return '待核实'
    if start and datetime.fromisoformat(start)>t:return '即将开始'
    return '开放'
def reconcile(last,jobs,manual,t):
    day=str(t)[:10]
    old={key(x):x for x in last}
    # 一个招聘链接如有多岗，逐岗覆盖。必要时可用 replaces 指定原始机器记录的岗位代码。
    skip={(x['url'],clean(x['replaces'])) for x in manual if x.get('replaces')}
    base=[x for x in [*last,*jobs] if key(x) not in skip]
    resolved={x['url'] for x in manual if x.get('verified') or x.get('status') in ('仅应届','未见对口岗位','已取消')}
    union=dedup([*base,*manual]);result=[]
    for orig in union:
        x=orig.copy();k=key(x);prev=old.get(k,{})
        if x['url'] in resolved and x.get('role')=='信息技术或信息科技线索':continue
        x['region']=region_for(x['region'],x['school'])
        x['status']=stage(x,t)
        x['machine']=machine_job(x)
        x['evidence']='已核实' if x.get('verified') else ('岗位表自动识别，需核对原文' if x['machine'] else '线索待核实')
        if x['status']=='待核实' and not x.get('end') and x.get('date') and x['date']<(t-timedelta(days=45)).strftime('%Y-%m-%d'):
            x['status']='已归档'
        x['first']=prev.get('first',day)
        changed=prev and any(x.get(f)!=prev.get(f) for f in ('count','group','end','start','status','note','verified','match','kind','school','role','code'))
        x['change']=day if changed else prev.get('change','')
        x['new']=x['first']==day and x['status'] in ('待核实','开放','即将开始')
        result.append(x)
    result.sort(key=lambda x:x.get('date',''),reverse=True)
    result.sort(key=lambda x:({'开放':0,'即将开始':1,'待核实':2}.get(x['status'],3),x.get('end') or '9999'))
    return result
def csvdata(rows):
    out=io.StringIO(newline='')
    w=csv.writer(out);w.writerow(FIELDS.values())
    def fmt(v,key):
        s=str(v) if v is not None else ''
        if s.lstrip().startswith(('=','+','-','@')):return "'"+s
        # 文本型代码避免 Excel 解释为日期或吞掉前导零
        if key=='code' and re.match(r'^\d+(?:-\d+)?$',s):return '\u200c'+s
        return s
    for x in rows:w.writerow([fmt(x.get(k),k) for k in FIELDS])
    return out.getvalue()
def publish(path,s,enc='utf-8'):
    tmp=path.with_suffix(path.suffix+'.part')
    tmp.write_text(s,encoding=enc,newline='')
    try:tmp.replace(path)
    except PermissionError:
        alt=path.with_stem(path.stem+'（更新）')
        tmp.replace(alt);print('文件占用，更新已另存为',alt)
def render(state,history):
    SITE.mkdir(exist_ok=True)
    for row in history:row['evidence']='已核实'

    current=state['current']
    for name,rows in [('2025年招聘回顾',history),('最新招聘',current)]:
        publish(SITE/(name+'.csv'),csvdata(rows),'utf-8-sig')
    template=(BASE/'dashboard.html').read_text('utf-8-sig')
    assert template.count('__DATA__')==1
    obj=dict(updated=state['updated'],sources=state['sources'],history=history,current=current,log=state['log'][-30:],pendingCount=len(state.get('todo',[])),todo=state.get('todo',[]))
    data=json.dumps(obj,ensure_ascii=False).replace('<','\\u003c')
    html=template.replace('__DATA__',data)
    publish(SITE/'index.html',html)
def public_scan(scan):
    # 只保留面向公众的来源与公告字段。异常详情留在本次进程中。
    for source in scan['sources']:
        source.pop('error',None)
    for row in scan['jobs']:
        for field in ('school','note','role','group','match'):
            if field in row:
                text=re.sub(r'(?<![0-9])1[3-9][0-9]{9}(?![0-9])|[0-9]{17}[0-9Xx]|[\w.+-]+@[\w.-]+\.[a-zA-Z]+','〔见原文〕',row[field])
                row[field]=text[:520]
    scan['todo']=list({item['url']:{k:item.get(k,'') for k in ('school','url','date','region','source')}
                       for item in scan.get('todo',[]) if item.get('url','').startswith('https://')}.values())
    return scan
def regional_scan(days):
    from fetcher import SOURCES
    scan=public_scan(collect(days,[s for s in SOURCES if s[0] in ('深圳','深汕')]))
    write(OUT/'shenzhen.json',scan)
    for source in scan['sources']:
        print(source['name'],source['status'])

def merge_scan(days,part):
    from fetcher import SOURCES
    if not part or part.get('updated','')[:10]!=str(now())[:10]:
        return public_scan(collect(days))
    # 已成功和明确不接受访问的栏目不重复请求，其他栏目按常规方式重试一次。
    keep={s['url']:s for s in part['sources'] if s['status'].startswith('成功') or '访问受限' in s['status']}
    result=collect(days,[s for s in SOURCES if s[2] not in keep])
    keep.update({s['url']:s for s in result['sources']})
    result['sources']=[keep[u] for _,_,u in SOURCES if u in keep]
    for name in ('jobs','todo'):
        result[name]=part[name]+result[name]
    for name in ('articles','graduateNotices'):
        result[name]+=part[name]
    return public_scan(result)

def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('--render',action='store_true',help='只合并本地人工核实数据，不联网')
    arg.add_argument('--days',type=int,default=45,help='栏目首页公告回看天数，默认 45')
    arg.add_argument('--shenzhen',action='store_true',help='单独生成深圳及深汕的公开记录')
    arg.add_argument('--merge',action='store_true',help='使用同日记录并检查其他栏目')
    opt=arg.parse_args()
    if opt.shenzhen:
        regional_scan(opt.days)
        return
    history=dedup(read(DATA/'广州2025.json',[])+read(DATA/'深圳2025.json',[]))
    history.sort(key=lambda x:(x['date'],x['school']),reverse=True)
    prev=read(STATE,dict(current=[],sources=[],todo=[],log=[],updated='尚未联网'))
    manual=read(MANUAL,[])
    if opt.render:
        scan={**prev,'jobs':[]}
    else:
        print('正在检查各地政府栏目和岗位附件，请稍候。',flush=True)
        scan=merge_scan(opt.days,read(OUT/'shenzhen.json',{}) if opt.merge else {})
    t=now()
    current=reconcile(prev['current'],scan['jobs'],manual,t)
    ok=sum(s['status'].startswith('成功') for s in scan['sources'])
    total=len(scan['sources']);log=prev['log']
    added=sum(x['new'] for x in current)
    visible=[x for x in current if x['status'] in ('待核实','开放','即将开始')]
    if not opt.render:
        log=[l for l in log if l['time'][:10]!=str(t)[:10]]
        log.append(dict(time=scan['updated'],found=len(visible),added=added,success=ok,total=total))
    elif log and log[-1]['time'][:10]==str(t)[:10]:log[-1].update(found=len(visible),added=added)
    todo=scan['todo']
    state=dict(updated=scan['updated'],sources=scan['sources'],current=current,log=log[-365:],todo=todo,articles=scan.get('articles'),graduateNotices=scan.get('graduateNotices'))
    if not opt.render and not ok:
        raise SystemExit('本次没有读取到有效的招聘栏目，保留上一次发布的网站。')
    write(STATE,state)
    render(state,history)
    print(f"上次扫描 {state['updated']}，可读取 {ok}/{total} 栏目，另有 {len(todo)} 项需查阅原文或附件。")
    print('核实可报或预告',sum(x['verified'] and x['status']!='待核实' for x in visible),'待核实',sum(x['status']=='待核实' for x in visible),'今日新增线索或岗位',added)
    print('岗位表自动识别且在报名窗口内或即将开始',sum(x['machine'] and x['status'] in ('开放','即将开始') for x in visible))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as fp:
            print(f"北京时间 {state['updated']}，读取 {ok}/{total} 个栏目，新增 {added} 条记录，{len(todo)} 份公告需要核实。",file=fp)
            for source in scan['sources']:
                if not source['status'].startswith('成功'):
                    print('- 未读取 '+source['name'],file=fp)
    print('2025 样本',len(history),'岗',sum(x['count'] for x in history),'人')
    if not opt.render and not ok:print('未读到公开栏目，请检查网络。已保留上次记录。')
if __name__=='__main__':main()
