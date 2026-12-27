import unittest,sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'程序'))
from monitor import reconcile,stage
class TrackingTests(unittest.TestCase):
    def test_state(self):
        job=dict(region='深圳',url='https://www.sz.gov.cn/example',school='深汕测试学校',role='高中信息技术教师',
                 category='social',code='101',file='https://www.sz.gov.cn/example.xls',date='2026-01-16',start='2026-01-18 09:00',
                 end='2026-01-20 16:30',verified=False,count=1,group='社会人员')
        t=datetime(2026,1,18,10)
        self.assertEqual(stage(dict(job,category='unknown'),t),'待核实')
        self.assertEqual(stage(dict(job,group='2027年应届毕业生'),t),'仅应届')
        self.assertEqual(stage(dict(job,end=''),t),'待核实')
        a=reconcile([],[job,job],[],t)
        self.assertEqual(len(a),1)
        self.assertTrue(a[0]['machine'] and a[0]['new'] and not a[0]['verified'])
        self.assertEqual((a[0]['region'],a[0]['status']),('深汕','开放'))
        b=reconcile(a,[],[],datetime(2026,1,19))
        self.assertFalse(b[0]['new'])
        self.assertEqual(stage(b[0],datetime(2026,1,20,16,31)),'已结束')

    def test_merge(self):
        from monitor import merge_scan,now
        from unittest.mock import patch
        items=[['广州','甲','https://example.gov.cn/a'],['深圳','乙','https://example.gov.cn/b'],['深汕','丙','https://example.gov.cn/c']]
        def make(sources):
            return dict(updated=str(now())[:16],jobs=[],todo=[],articles=1,graduateNotices=0,
                        sources=[dict(region=r,name=n,url=u,status="成功 · 10 条") for r,n,u in sources])
        partial=make(items[1:])
        partial["sources"][1]["status"]="失败 · 连接超时"
        with patch("fetcher.SOURCES",items),patch("monitor.collect",return_value=make(items[::2])) as read:
            result=merge_scan(45,partial)
            read.assert_called_once_with(45,items[::2])
            self.assertEqual([x["name"] for x in result["sources"]],["甲","乙","丙"])
            self.assertEqual(result["articles"],2)
