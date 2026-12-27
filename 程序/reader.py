"""教育招聘岗位表只读解析。仅有表格证据的记录保留为待核实。"""
from fetcher import clean,io,zipfile,re,MAX
import openpyxl,xlrd
from datetime import datetime

SUB=re.compile(r'信息(?:技术|科技)|信息(?:学科)?教师|信息与通信技术|信息与通用技术')
def subject(t):
    return bool(SUB.search(t)) and not re.search(r'职业技术学校|小学教育专业|信息技术服务|技术员|信息技术中心|信息技术支持|管理员|实验员|非教学|网络管理|运维|工程师|技术保障|学科专业|信息技术类专业|信息技术学院',t)
def group_type(t, *, heading=False):
    """只把明确接收往届或在职的对象认作社招，标题中的混合批次不能代表某行。"""
    t=clean(t)
    if not t:return 'unknown'
    # 先去掉禁止报考的对象，避免把“社会人员不得报考”当成接收社会人员。
    target=r'(?:往届(?:毕业)?生?|社会(?:人员|人士|考生|人才)|在职(?:在编)?(?:教师|人员)?|在岗教师|在编教师)'
    t=re.sub(r'(?:不[招收含]|不包括|不接受|不面向|不允许|排除|不含有|不适用)'+target,'',t)
    t=re.sub(target+r'(?:不得|不能|不予|不接受|禁止|不可|除外|不符合|不属于)','',t)
    t=re.sub(r'非在职(?:人员)?|非在编(?:教师)?','',t)
    t=re.sub(r'非(?:20\d{2}年?(?:的)?(?:应届)?毕业(?:的往届)?生?|应届(?:毕业)?生?)','往届',t)
    grad=bool(re.search(r'应届|20\d{2}(?:年|届)(?:的)?(?:高校)?毕业生|毕业年度',t))
    social=bool(re.search(target,t))
    if grad and social:
        if heading or re.search(r'仅限|限招|只招|仅招|只限|限于',t):return 'unknown'
        return 'social' if re.search(r'均可|皆可|均能|均可报考|均可报名',t) else 'unknown'
    if grad:return 'graduate'
    if social:return 'social'
    # “年龄不限”“专业不限”等都不是招聘对象不限。
    if re.fullmatch(r'(?:(?:招聘|报考|选聘)?(?:人员类型|对象|人员类别):?)?(?:不限|无限制|不作限制)[。.]?',t):
        return 'social'
    if not heading and re.fullmatch(r'(?:有(?:教学经验|工作经验|工作经历)|骨干教师|中小学骨干教师)',t):
        return 'social'
    return 'unknown'
def as_text(x):
    if isinstance(x,float) and x.is_integer():x=int(x)
    if isinstance(x,datetime):x=x.date()
    return clean(x)
def sheets(raw):
    if raw[:2]==b'PK':
        limit_zip(raw)
        book=openpyxl.load_workbook(io.BytesIO(raw),data_only=True,keep_links=False)
        for sheet in book:
            if sheet.max_row>32000 or sheet.max_column>512:raise ValueError('工作表范围过大')
            rows=[[as_text(x) for x in row] for row in sheet.iter_rows(max_col=min(sheet.max_column,65),values_only=True)]
            merges=[(r.min_row-1,r.max_row,r.min_col-1,r.max_col) for r in sheet.merged_cells.ranges]
            yield sheet.title,rows,merges
    else:
        book=xlrd.open_workbook(file_contents=raw,formatting_info=True,on_demand=True)
        for sheet in book.sheets():
            if sheet.nrows>32000:raise ValueError('工作表太长')
            rows=[[as_text(x) for x in sheet.row_values(i,0,65)] for i in range(sheet.nrows)]
            yield sheet.name,rows,sheet.merged_cells
def limit_zip(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist())>1500 or sum(i.file_size for i in z.infolist())>MAX*4:
            raise ValueError('压缩包超出检查上限')
def extract_rows(sheet,rows,merges=()):
    for a,b,c,d in merges:
        if d==c+1 and a<len(rows) and c<len(rows[a]):
            for i in range(a+1,min(b,len(rows))):
                if c<len(rows[i]):rows[i][c]=rows[a][c]
    head=rows[:9]
    def idx(expr):
        for row in head:
            for i,t in enumerate(row):
                if re.fullmatch(expr,t):return i
        return None
    col=idx('(?:拟聘|招聘|选聘|报考|招考|需求)?(?:岗位|职位|学科|任教学科|学段及学科|科目|岗位学科|岗位及学科|学科岗位)(?:名称|全称)?(?:[(].*?[)])?')
    org=idx('(?:具体招聘|拟聘|招聘|选聘|招考|用人|聘用|需求|岗位|所属|招录|报考)?(?:学校|单位)(?:名称|全称|及岗位)?(?:[(].*?[)])?')
    num=idx('(?:(?:拟|拟招聘|招聘|招录|招考|计划|拟聘|需求|聘用|岗位|选聘|拟录|拟招|招聘计划)?(?:人数|名额|数量)|招聘职位数|招聘计划)(?:[(].*?[)])?')
    code=idx('(?:招聘|选聘|拟聘|报考)?(?:岗位|职位|学科)?(?:代码|编码|编号)')
    seq=idx('序号')
    group=idx('(?:招[聘录考]|选聘|报考|拟聘)?(?:人员类型|人员类别|对象|对象类别|对象类型|报考人员类别)(?:[(].*?[)])?')
    grade=idx('(?:招聘|任教)?学段')
    remark=idx('备注')
    banner=sheet+' '+ ' '.join(s for row in head[:3] for s in row if len(s)>8 and re.search('招聘|岗位表|职位表|选聘',s))
    default=group_type(sheet,heading=True)
    if default=='unknown':default=group_type(banner,heading=True)
    for i,row in enumerate(rows):
        def val(j):return row[j] if j is not None and j<len(row) else ''
        title=val(col)
        if not subject(title):
            if col is not None and title:continue
            title=next((t for t in row if len(t)<28 and subject(t) and ('教师' in t or re.fullmatch(r'(小学|中小学|初中|高中|中学|中职)?信息(技术|科技)\d*',t))),None)
        if not title or len(title)>60:continue
        name=val(org)
        if re.fullmatch('.{1,18}(?:小学|学校|中学|校区)',val(remark)) and val(remark) not in name:name+='（'+val(remark)+'）'
        category=val(group)
        tp=group_type(category) if category else default
        if default=='graduate' and tp=='social':
            tp='graduate' if category in ('不限','无限制') else 'unknown'
            if tp=='graduate':category='仅应届'
        if not category:category={'social':'社会人员','graduate':'仅应届'}.get(tp,'招聘对象待查')
        major=' '.join(row)
        keys=[k for k in ('A040114','B040104') if k in major]
        c=val(code) or ('序号'+val(seq) if val(seq) else '')
        yield dict(school=name,role=(val(grade) if val(grade) not in title else '')+title, code=c,
              count=int(val(num)) if val(num).isdigit() and len(val(num))<=4 else None,group=category,category=tp,
              match=('表中有 '+' / '.join(keys)) if keys else '专业需核对',trace=f'{sheet}第{i+1}行',
              note='。'.join(dict.fromkeys(x for j,x in enumerate(row) if j not in (org,col,code,seq,num,group) and (re.search(r'工作|学历|任教|教学经历|以下|学位|硕士|学士|本科|教师资格|A0\d{3}|B0\d{3}|及以上|报考者|教龄',x) and not re.search('完成学校规定',x))))[:460])
def archive_name(f):
    if f.flag_bits & 0x800:return f.filename
    try:return f.filename.encode('cp437').decode('gb18030')
    except UnicodeError:return f.filename
def read_file(raw,name,depth=0):
    """返回对口行、待复核点、已读工作表数。保留失败说明。"""
    out,issues,n=[],[],0
    ext=name.lower().split('?')[0].rsplit('.',1)[-1]
    if ext in ('xlsx','xls'):
        for sheet,rows,merges in sheets(raw):
            found=list(extract_rows(sheet,rows,merges))
            if not found and any(subject(t) and len(t)<36 and ('教师' in t or t in ('信息技术','信息科技')) for r in rows for t in r):
                issues.append(f'{sheet}有学科关键词，表头需复核')
            n+=1
            out.extend(found)
    elif ext=='zip' and depth<2:
        limit_zip(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for f in z.infolist():
                sub=archive_name(f)
                if f.is_dir() or re.search('专业参考目录|报名表|承诺书|证明|登记表|信息采集|资料目录|考生|同意报考|材料清单',sub):continue
                if not re.search(r'\.(xlsx?|zip)$',sub,re.I) and not re.search('岗位|职位|计划表|需求表|招聘表|一览表',sub):continue
                try:
                    if f.file_size>MAX:raise ValueError('大文件')
                    x,y,k=read_file(z.read(f),sub,depth+1);out+=x;issues+=y;n+=k
                except Exception as e:issues.append(sub+' '+str(e)[:50])
        if not n:issues.append('压缩包内岗位需复核')
    elif ext in ('pdf','docx'):
        if ext=='pdf':
            from pypdf import PdfReader
            pdf=PdfReader(io.BytesIO(raw))
            if len(pdf.pages)>100:issues.append('PDF内容过长，需查余页')
            texts=[clean(x.extract_text()) for x in pdf.pages[:100]]
        else:
            from docx import Document
            limit_zip(raw)
            d=Document(io.BytesIO(raw))
            texts=[clean(''.join(p.text for p in d.paragraphs)+' '.join(c.text for t in d.tables for r in t.rows for c in r.cells))]
        for i,t in enumerate(texts):
            m=SUB.search(t)
            if m:issues.append(('PDF第%d页'% (i+1) if ext=='pdf' else 'Word')+' 命中 '+t[max(0,m.start()-20):m.end()+40])
        if not texts or any(len(t)<15 for t in texts):issues.append('文档可能为扫描件')
        n+=1
    else:issues.append('需人工打开 '+name[-60:])
    return out,issues,n
