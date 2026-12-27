"""离线解析回归。使用内存表格和模拟的公告，无网络和工作目录写入。"""
import io
from pathlib import Path
import ssl
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from lxml import html
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '程序'))
import fetcher
import reader
import scanner

URL = 'https://szeb.sz.gov.cn/content/post_10000001.html'


class RecruitmentTests(unittest.TestCase):
    def test_categories(self):
        examples = {
            'social': ['不限', '社会人员', '非应届生', '非2027年毕业的往届生', '非2027年毕业生',
                       '社会人员与应届生均可', '在职教师'],
            'graduate': ['非在职应届毕业生', '仅限2027年应届毕业生，年龄不限',
                         '社会人员不得报考，仅限2027年毕业生', '应届毕业生（不含往届生）'],
            'unknown': ['年龄不限', '专业不限', '在职在编人员不得报考',
                        '面向2027年应届毕业生和社会人员', '教师'],
        }
        for answer, phrases in examples.items():
            for text in phrases:
                with self.subTest(text=text):
                    self.assertEqual(answer, reader.group_type(text))
        self.assertTrue(scanner.grad_only('人力资源和社会保障局关于面向2027年应届毕业生招聘教师'))
        self.assertFalse(scanner.grad_only('面向2027年应届毕业生及社会人员公开招聘教师'))

    def test_mixed_sheet(self):
        rows = [['招聘单位', '岗位名称', '招聘人员类型', '人数'],
                ['甲校', '初中信息技术教师', '', '1'],
                ['', '高中信息科技教师', '不限', '2'],
                ['信息技术学校', '数学教师', '不限', '2']]
        a, b = reader.extract_rows('面向应届毕业生和社会人员', rows, [(1, 3, 0, 1)])
        self.assertEqual(('unknown', '招聘对象待查'), (a['category'], a['group']))
        self.assertEqual(('social', 2, '甲校'), (b['category'], b['count'], b['school']))

    def test_official_sheet_end_to_end(self):
        workbook = Workbook()
        for title in ['面向社会人员', '面向应届毕业生']:
            ws = workbook.active if title == '面向社会人员' else workbook.create_sheet()
            ws.title = title
            ws.append(['招聘单位', '岗位编码', '岗位名称', '拟聘人数', '专业'])
            ws.append(['深汕实验学校', 'A001', '高中信息技术教师', 1, '现代教育技术 A040114'])
        buf = io.BytesIO()
        workbook.save(buf)
        doc = html.fromstring('<html><body><p>报名时间为1月3日09:00至1月5日17:00</p>'
                              '<a href="../attachment/1.xlsx">附件1 岗位表</a></body></html>')
        with patch.object(scanner, 'page', return_value=doc), patch.object(scanner, 'fetch', return_value=buf.getvalue()):
            jobs, tasks, excluded = scanner.inspect_article((URL, '深圳公办中小学公开招聘教师公告', '2026-12-29', '深圳', '市教育局'))
        self.assertEqual((1, [], 1), (len(jobs), tasks, excluded))
        job = jobs[0]
        self.assertEqual(('social', False, '深汕', '2027-01-05 17:00'),
                         (job['category'], job['verified'], job['region'], job['end']))

    def test_dates(self):
        self.assertEqual(('2026-12-31 09:00', '2027-01-07 17:00'),
                         scanner.window('报名时间为12月31日（周四）9时至1月7日17时', 2026))
        self.assertEqual(('2027-01-03', '2027-01-05'),
                         scanner.window('报名时间为1月3日至1月5日', '2026-12-29'))
        self.assertEqual(('', ''), scanner.window('报名时间另行通知', '2026-12-29'))
        self.assertEqual('', fetcher.dt('2026年2月30日'))

    def test_list_dates_and_links(self):
        page = html.fromstring('''<html><body>
            <a href="https://[invalid">坏链接</a>
            <a href="https://x.gov.cn:xyz/post_123.html">损坏的端口号</a>
            <a href="/content/post_10000001.html">招聘教师公告全文</a>
            <li><a href="/content/post_10000001.html">招聘教师公告</a>2026-12-01</li>
            <li><a href="/content/post_10000002.html">小学教师招聘公告</a><time datetime="2026-12-03"></time></li>
            <li><a href="/content/post_10000003.html">公开招聘教师信息</a></li>
            <a href="https://example.com/post_123.html">无关信息请略过</a></body></html>''')
        with patch.object(fetcher, 'page', return_value=page):
            posts = fetcher.targets(URL)
        self.assertEqual([URL, '招聘教师公告全文', '2026-12-01'], list(posts[0]))
        self.assertEqual(['2026-12-01', '2026-12-03', ''], [r[2] for r in posts])

    def test_retry(self):
        with patch.object(fetcher.sys, 'platform', 'linux'), patch.object(fetcher, '_https', side_effect=[URLError(ssl.SSLEOFError()), b'ok']) as req:
            self.assertEqual(fetcher.fetch(URL, ttl=0), b'ok')
            self.assertEqual(2, req.call_count)
            self.assertEqual({}, req.call_args_list[0].kwargs)
            self.assertEqual({'legacy': True}, req.call_args_list[1].kwargs)
        for error in (URLError(ssl.SSLCertVerificationError()), HTTPError(URL, 404, 'missing', {}, None)):
            with patch.object(fetcher, '_https', side_effect=error) as req:
                with self.assertRaises(OSError):fetcher.fetch(URL, ttl=0)
                self.assertEqual(1, req.call_count)


if __name__ == '__main__':
    unittest.main()
