"""生成 Word、Excel、PDF 格式的示例知识库文档"""
import os

out_dir = os.path.dirname(os.path.abspath(__file__))

# ===== 1. Word 文档：产品需求文档 =====
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

doc = Document()
style = doc.styles['Normal']
font = style.font
font.name = 'SimSun'
font.size = Pt(11)

title = doc.add_heading('星辰科技 — 智能客服系统V3.0 产品需求文档', 0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
doc.add_paragraph('版本：V1.2 | 作者：赵鑫 | 日期：2026年6月15日 | 密级：内部')

doc.add_heading('1. 产品概述', level=1)
doc.add_paragraph('智能客服系统V3.0是在现有V2.5版本基础上的重大升级，核心目标是引入大语言模型能力，将客服机器人的意图识别准确率从当前的78%提升至90%以上，同时新增多轮对话和主动学习功能。')

doc.add_heading('2. 目标用户', level=1)
doc.add_paragraph('主要用户群体包括：')
doc.add_paragraph('企业客服人员：使用后台管理系统配置机器人、查看对话数据、进行人工介入', style='List Bullet')
doc.add_paragraph('企业终端客户：通过网页、App、微信等渠道与智能客服对话', style='List Bullet')
doc.add_paragraph('企业管理者：查看客服数据报表和效率分析', style='List Bullet')

doc.add_heading('3. 功能需求', level=1)
doc.add_heading('3.1 智能意图识别', level=2)
doc.add_paragraph('基于大语言模型的多轮对话意图识别，支持上下文理解。目标准确率≥90%，平均响应时间<1秒。')
p = doc.add_paragraph()
p.add_run('咨询类：').bold = True
p.add_run('产品信息、价格、使用方法')
p = doc.add_paragraph()
p.add_run('投诉类：').bold = True
p.add_run('质量问题、服务问题、退款需求')
p = doc.add_paragraph()
p.add_run('操作类：').bold = True
p.add_run('修改密码、绑定手机、订单查询')

doc.add_heading('3.2 多轮对话管理', level=2)
doc.add_paragraph('支持最多20轮的连续对话，机器人能根据上下文理解用户意图。例如用户先问"怎么退款"，再问"多久到账"，系统能理解第二个问题仍然在退款话题内。')

doc.add_heading('3.3 主动学习机制', level=2)
doc.add_paragraph('当机器人无法识别用户意图或给出低置信度回答时，自动标记该对话。客服人员可事后查看并标注正确答案，系统从标注数据中学习，持续提升准确率。')

doc.add_heading('4. 非功能性需求', level=1)
table = doc.add_table(rows=8, cols=2)
table.style = 'Light Grid Accent 1'
cells = [
    ('指标', '要求'),
    ('意图识别准确率', '≥90%'),
    ('平均响应时间', '<1秒（P95）'),
    ('并发支持', '≥500 QPS'),
    ('系统可用性', '99.9%（全年宕机<8.76小时）'),
    ('数据安全', '用户对话数据加密存储，符合个人信息保护法要求'),
    ('模型更新频率', '每月一次增量训练，每季度一次全量训练'),
    ('单次对话最大轮数', '20轮'),
]
for i, (k, v) in enumerate(cells):
    table.rows[i].cells[0].text = k
    table.rows[i].cells[1].text = v

doc.add_heading('5. 项目排期', level=1)
doc.add_paragraph('阶段一（7月-8月）：核心引擎开发 — 意图识别模型训练、多轮对话框架搭建')
doc.add_paragraph('阶段二（9月）：系统集成 — 对接现有客服系统、联调测试')
doc.add_paragraph('阶段三（10月）：灰度发布 — 选取10%流量放量，监控效果')
doc.add_paragraph('阶段四（11月）：正式上线 — 全量切换，旧系统保留30天备用')

doc.save(os.path.join(out_dir, '智能客服系统V3_产品需求文档.docx'))
print('Word document created.')

# ===== 2. Excel 表格：产品目录与价格表 =====
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

wb = Workbook()
ws = wb.active
ws.title = '产品目录'

title_font = Font(name='SimHei', size=14, bold=True, color='FFFFFF')
title_fill = PatternFill(start_color='1a5276', end_color='1a5276', fill_type='solid')
header_font = Font(name='SimHei', size=11, bold=True, color='FFFFFF')
header_fill = PatternFill(start_color='2980b9', end_color='2980b9', fill_type='solid')
data_font = Font(name='SimSun', size=10)
thin_border = Border(
    left=Side(style='thin'), right=Side(style='thin'),
    top=Side(style='thin'), bottom=Side(style='thin')
)

ws.merge_cells('A1:G1')
ws['A1'] = '星辰科技 — 产品目录与价格表（2026年第三季度）'
ws['A1'].font = title_font
ws['A1'].fill = title_fill
ws['A1'].alignment = Alignment(horizontal='center', vertical='center')
ws.row_dimensions[1].height = 35

headers = ['产品编号', '产品名称', '产品类别', '版本', '许可类型', '单价（元）', '备注']
for col, h in enumerate(headers, 1):
    cell = ws.cell(row=2, column=col, value=h)
    cell.font = header_font
    cell.fill = header_fill
    cell.alignment = Alignment(horizontal='center')
    cell.border = thin_border

products = [
    ['XC-SRCH-001', '企业智能搜索引擎', 'AI产品', 'V4.2', '按年订阅', 98000, '含1年技术支持'],
    ['XC-SRCH-002', '企业智能搜索引擎（高级版）', 'AI产品', 'V4.2', '按年订阅', 198000, '含3年技术支持+定制'],
    ['XC-CS-001', '智能客服系统', 'AI产品', 'V3.0', '按年订阅', 68000, '标准版，10坐席以内'],
    ['XC-CS-002', '智能客服系统（旗舰版）', 'AI产品', 'V3.0', '按年订阅', 158000, '不限坐席，含主动学习模块'],
    ['XC-DP-001', 'AI数据分析平台', 'AI产品', 'V2.5', '按年订阅', 128000, '含10个数据源接入'],
    ['XC-RPA-001', '流程自动化机器人', '工具软件', 'V1.8', '按年订阅', 48000, '单机器人许可'],
    ['XC-SEC-001', '数据安全合规检测工具', '安全产品', 'V3.1', '永久许可', 258000, '含1年升级维护'],
    ['XC-SEC-002', '网络安全扫描工具', '安全产品', 'V2.0', '按年订阅', 38000, '标准版'],
    ['XC-CLD-001', '私有云部署方案（基础版）', '云服务', '-', '按年订阅', 200000, '支持100用户，含部署'],
    ['XC-CLD-002', '私有云部署方案（企业版）', '云服务', '-', '按年订阅', 500000, '支持500用户，含部署+运维'],
    ['XC-TRN-001', 'AI模型定制训练服务', '技术服务', '-', '按项目', 300000, '起价，根据需求评估'],
    ['XC-CON-001', '技术顾问服务（年度）', '技术服务', '-', '按年订阅', 150000, '每月8小时专家咨询'],
]

for row_idx, product in enumerate(products, 3):
    for col_idx, value in enumerate(product, 1):
        cell = ws.cell(row=row_idx, column=col_idx, value=value)
        cell.font = data_font
        cell.border = thin_border
        if col_idx == 6:
            cell.number_format = '#,##0'
            cell.alignment = Alignment(horizontal='right')
    ws.row_dimensions[row_idx].height = 22

widths = [14, 28, 12, 8, 12, 14, 30]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[chr(64+i)].width = w

# 价格说明 sheet
ws2 = wb.create_sheet('价格说明')
ws2['A1'] = '价格说明'
ws2['A1'].font = Font(name='SimHei', size=12, bold=True)
notes = [
    '1. 以上价格为含税价格，增值税率6%。',
    '2. 按年订阅的产品，首年费用中含一次性部署费5000元。',
    '3. 永久许可产品含1年免费升级维护，之后每年按许可费的15%收取维护费。',
    '4. 高校和公益机构凭证明可享8折优惠。',
    '5. 价格有效期至2026年12月31日。',
    '6. 批量采购（≥5套）可享额外折扣，请联系销售部（sales@xingchen-tech.com）。',
]
for i, note in enumerate(notes, 2):
    ws2.cell(row=i, column=1, value=note).font = Font(name='SimSun', size=10)

wb.save(os.path.join(out_dir, '产品目录与价格表.xlsx'))
print('Excel spreadsheet created.')

# ===== 3. PDF 文档：年度培训计划报告 =====
from fpdf import FPDF

# 查找系统中文字体
_FONT_PATHS = [
    'C:/Windows/Fonts/simhei.ttf',
    'C:/Windows/Fonts/SimHei.ttf',
    'C:/Windows/Fonts/simsun.ttc',
    'C:/Windows/Fonts/msyh.ttc',
    'C:/Windows/Fonts/msyhbd.ttc',
]
_chinese_font = None
for fp in _FONT_PATHS:
    if os.path.exists(fp):
        _chinese_font = fp
        break

_FONT_NAME = 'CJK' if _chinese_font else 'Helvetica'

class TrainingPDF(FPDF):
    def __init__(self):
        super().__init__()
        if _chinese_font:
            self.add_font('CJK', '', _chinese_font, uni=True)
            self.add_font('CJK', 'B', _chinese_font, uni=True)

    def header(self):
        self.set_font(_FONT_NAME, 'B', 11)
        self.set_text_color(26, 82, 118)
        self.cell(0, 8, '星辰科技有限公司 — 2026年度培训计划报告', align='C')
        self.ln(12)

    def footer(self):
        self.set_y(-15)
        self.set_font(_FONT_NAME, '', 8)
        self.set_text_color(128)
        self.cell(0, 10, f'第{self.page_no()}页 | 内部文件 | 2026年1月编制', align='C')

    def section_title(self, title):
        self.set_font(_FONT_NAME, 'B', 12)
        self.set_text_color(26, 82, 118)
        self.cell(0, 8, title)
        self.ln(8)

    def body_text(self, text):
        self.set_font(_FONT_NAME, '', 10)
        self.set_text_color(50)
        self.multi_cell(0, 6, text)
        self.ln(2)

    def add_table(self, headers, rows, col_widths):
        self.set_font(_FONT_NAME, 'B', 9)
        self.set_fill_color(26, 82, 118)
        self.set_text_color(255)
        for i, h in enumerate(headers):
            self.cell(col_widths[i], 7, h, border=1, fill=True, align='C')
        self.ln()
        self.set_font(_FONT_NAME, '', 9)
        self.set_text_color(50)
        for row in rows:
            for i, cell in enumerate(row):
                self.cell(col_widths[i], 6, str(cell), border=1, align='C' if i > 0 else 'L')
            self.ln()
        self.ln(4)

pdf = TrainingPDF()
pdf.add_page()

pdf.body_text('本报告由人力资源部编制，涵盖2026年度公司级培训计划。培训总预算为280万元，覆盖全体员工约500人。培训体系分为新员工培训、岗位技能培训、管理能力培训、安全合规培训四大模块。')

pdf.section_title('一、培训模块总览')
pdf.add_table(
    ['培训模块', '培训对象', '总课时', '预算（万元）', '实施季度'],
    [
        ['新员工入职培训', '全体新入职员工', '40h/期', '15', '全年滚动'],
        ['岗位技能培训', '各岗位员工', '>=32h/人/年', '80', 'Q1-Q4'],
        ['管理能力培训', '主管及以上', '>=40h/人/年', '60', 'Q2-Q3'],
        ['安全合规培训', '全体员工', '>=8h/人/年', '10', 'Q1'],
        ['技术前沿讲座', '技术序列员工', '>=24h/人/年', '50', 'Q1-Q4'],
        ['外部公开课补贴', '申请制', '-', '30', '全年'],
        ['内部讲师培养', '认证内部讲师', '-', '15', 'Q1-Q2'],
    ],
    [38, 36, 30, 28, 26]
)

pdf.section_title('二、重点培训项目')
pdf.set_font(_FONT_NAME, 'B', 10)
pdf.cell(0, 6, '1. AI大模型应用实战训练营')
pdf.ln(6)
pdf.body_text('针对公司AI产品线和研发中心的120名员工，进行为期8周的大模型应用实战培训。内容包括：大语言模型原理、提示词工程、RAG技术实战、模型微调与部署。由外部专家和内部资深工程师联合授课。培训后需完成一个真实业务场景的AI应用项目作为考核。')

pdf.set_font(_FONT_NAME, 'B', 10)
pdf.cell(0, 6, '2. 管理者领导力提升计划')
pdf.ln(6)
pdf.body_text('面向公司60名主管级以上管理人员，分两批进行为期5天的封闭式领导力培训。课程涵盖：战略思维与决策、跨部门协作、绩效面谈技巧、变革管理。由国内知名商学院教授授课。培训地点：深圳大鹏培训基地。')

pdf.set_font(_FONT_NAME, 'B', 10)
pdf.cell(0, 6, '3. 信息安全全员培训')
pdf.ln(6)
pdf.body_text('根据信息安全管理制度要求，全体员工每年需完成至少一次信息安全培训。2026年度采用线上课程+线下演练结合方式。线上课程4小时，涵盖密码安全、数据保护、钓鱼邮件识别等内容；线下演练2小时，模拟安全事件应急响应。培训后在线考核，未通过者需补考。')

pdf.section_title('三、培训效果评估')
pdf.body_text('每项培训结束后，通过以下四个维度评估效果：')
pdf.body_text('1. 反应层（当场）：培训满意度调查，目标>=85分')
pdf.body_text('2. 学习层（培训后1周）：知识测试和技能考核，通过率目标>=90%')
pdf.body_text('3. 行为层（培训后3个月）：直属上级评估学员行为改变')
pdf.body_text('4. 成果层（培训后6个月）：对比培训前后的绩效数据变化')

pdf.section_title('四、预算分配')
pdf.add_table(
    ['预算科目', '金额（万元）', '占比'],
    [
        ['外聘讲师费用', '120', '42.9%'],
        ['内部讲师津贴', '15', '5.4%'],
        ['培训场地及设备', '35', '12.5%'],
        ['外部课程/会议', '50', '17.9%'],
        ['教材及资料', '20', '7.1%'],
        ['差旅及住宿', '25', '8.9%'],
        ['考核认证费', '15', '5.4%'],
    ],
    [50, 36, 30]
)

pdf.section_title('五、联系方式')
pdf.body_text('如有培训需求或建议，请联系人力资源部培训组：')
pdf.body_text('联系人：王老师（分机8899，邮箱training@xingchen-tech.com）')

pdf.output(os.path.join(out_dir, '2026年度培训计划报告.pdf'))
print('PDF report created.')
print('All 3 binary documents generated successfully.')
