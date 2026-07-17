"""
Excel/CSV 导入导出工具
封装 openpyxl、xlrd、csv 等库，提供统一的导入导出接口
"""
import os
import csv
import logging
from datetime import datetime, date
from io import BytesIO, StringIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from django.utils import timezone

logger = logging.getLogger(__name__)


def export_to_excel(data_list, columns, filename, export_format='excel'):
    """
    导出数据到 Excel 或 CSV 文件
    
    参数:
        data_list: 数据列表，每项为字典
        columns: 列定义 [(字段名, 列标题), ...]
        filename: 文件名（不含扩展名）
        export_format: 'excel' 或 'csv'
    
    返回:
        生成文件的完整路径
    """
    os.makedirs('media/exports', exist_ok=True)
    timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')

    if export_format == 'csv':
        file_path = f'media/exports/{filename}_{timestamp}.csv'
        return _export_to_csv(data_list, columns, file_path)
    else:
        file_path = f'media/exports/{filename}_{timestamp}.xlsx'
        return _export_to_excel(data_list, columns, file_path)


def _export_to_excel(data_list, columns, file_path):
    """
    导出为 Excel 文件（.xlsx）
    应用企业级样式：标题行着色、列宽自适应、边框
    """
    wb = Workbook()
    ws = wb.active
    ws.title = '台账数据'

    # 样式定义
    header_font = Font(name='微软雅黑', bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill(start_color='366092', end_color='366092', fill_type='solid')
    header_alignment = Alignment(horizontal='center', vertical='center')
    cell_alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    # 写入标题行
    headers = [col[1] for col in columns]
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border

    # 写入数据行
    for row_idx, row_data in enumerate(data_list, 2):
        for col_idx, (field, label) in enumerate(columns, 1):
            value = row_data.get(label, '')
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.alignment = cell_alignment
            cell.border = thin_border

            # 隔行着色
            if row_idx % 2 == 0:
                light_fill = PatternFill(start_color='EEF2F8', end_color='EEF2F8', fill_type='solid')
                cell.fill = light_fill

    # 列宽自适应
    for col_idx, (field, label) in enumerate(columns, 1):
        max_length = len(label)
        for row_idx in range(2, len(data_list) + 2):
            cell_value = ws.cell(row=row_idx, column=col_idx).value
            if cell_value:
                max_length = max(max_length, len(str(cell_value)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_length + 4, 40)

    # 冻结首行
    ws.freeze_panes = 'A2'

    wb.save(file_path)
    logger.info(f"Excel导出成功: {file_path}, 共 {len(data_list)} 条记录")
    return file_path


def _export_to_csv(data_list, columns, file_path):
    """
    导出为 CSV 文件
    使用 UTF-8-BOM 编码，确保 Windows Excel 打开不乱码
    """
    with open(file_path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        # 写入标题行
        headers = [col[1] for col in columns]
        writer.writerow(headers)
        # 写入数据行
        for row_data in data_list:
            row = [row_data.get(col[1], '') for col in columns]
            writer.writerow(row)

    logger.info(f"CSV导出成功: {file_path}, 共 {len(data_list)} 条记录")
    return file_path


def import_from_excel(file_path, user):
    """
    从 Excel/CSV 文件导入台账数据
    
    参数:
        file_path: 文件路径
        user: 当前操作用户
    
    返回:
        dict: {success: 成功数, failed: 失败数, errors: 错误列表}
    """
    from ledger.models import Ledger
    from ledger.serializers import LedgerSerializer

    result = {
        'success': 0,
        'failed': 0,
        'errors': []
    }

    # 判断文件格式
    file_ext = os.path.splitext(file_path)[1].lower()
    
    try:
        if file_ext in ['.xlsx', '.xls']:
            df = _read_excel(file_path)
        elif file_ext == '.csv':
            df = _read_csv(file_path)
        else:
            raise ValueError(f'不支持的文件格式: {file_ext}')

        total_rows = len(df)
        
        for idx, row in df.iterrows():
            row_num = idx + 2  # Excel行号从2开始（1是标题）
            try:
                # 字段映射
                data = {
                    'title': str(row.get('台账标题', '')).strip(),
                    'ledger_type': _map_ledger_type(row.get('台账类型', '')),
                    'dept': str(row.get('所属部门', '')).strip(),
                    'status': _map_status(row.get('办理状态', '')),
                    'priority': _map_priority(row.get('优先级', '')),
                    'handler': str(row.get('负责人', '')).strip(),
                    'contact_info': str(row.get('联系方式', '')).strip(),
                    'doc_number': str(row.get('文号', '')).strip(),
                    'content': str(row.get('内容', '')).strip(),
                    'remark': str(row.get('备注', '')).strip(),
                    'risk_level': 0,
                }

                # 验证必填字段
                if not data['title']:
                    raise ValueError('台账标题不能为空')

                serializer = LedgerSerializer(data=data)
                if serializer.is_valid():
                    ledger = serializer.save(created_by=user)
                    result['success'] += 1
                else:
                    raise ValueError(str(serializer.errors))

            except Exception as e:
                result['failed'] += 1
                result['errors'].append({
                    'row': row_num,
                    'error': str(e)
                })

        # 记录导入历史
        from ledger.models import LedgerImportHistory
        LedgerImportHistory.objects.create(
            file_name=os.path.basename(file_path),
            file_path=file_path,
            total_rows=total_rows,
            success_rows=result['success'],
            failed_rows=result['failed'],
            error_detail='; '.join([f"行{e['row']}: {e['error']}" for e in result['errors'][:10]]),
            status='success' if result['failed'] == 0 else 'partial',
            imported_by=user,
        )

        logger.info(
            f"导入完成: 成功 {result['success']} 条，失败 {result['failed']} 条，"
            f"操作用户: {user.username}"
        )
        return result

    except Exception as e:
        logger.error(f"导入文件失败: {e}")
        raise


def _read_excel(file_path):
    """读取 Excel 文件为 DataFrame"""
    import pandas as pd
    return pd.read_excel(file_path, engine='openpyxl')


def _read_csv(file_path):
    """读取 CSV 文件为 DataFrame"""
    import pandas as pd
    # 尝试多种编码
    for encoding in ['utf-8-sig', 'utf-8', 'gbk', 'gb2312']:
        try:
            return pd.read_csv(file_path, encoding=encoding)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(file_path, encoding='utf-8-sig')


def _map_ledger_type(value):
    """映射台账类型"""
    mapping = {
        '公文': 'document', 'document': 'document',
        '督查': 'supervision', 'supervision': 'supervision',
        '会议': 'meeting', 'meeting': 'meeting',
        '项目': 'project', 'project': 'project',
        '资产': 'asset', 'asset': 'asset',
    }
    return mapping.get(str(value).strip(), 'document')


def _map_status(value):
    """映射办理状态"""
    mapping = {
        '待办': 'pending', 'pending': 'pending',
        '办理中': 'processing', 'processing': 'processing',
        '已完成': 'completed', 'completed': 'completed',
        '超期': 'overdue', 'overdue': 'overdue',
    }
    return mapping.get(str(value).strip(), 'pending')


def _map_priority(value):
    """映射优先级"""
    mapping = {
        '紧急': 1, '1': 1,
        '重要': 2, '2': 2,
        '一般': 3, '3': 3,
        '较低': 4, '4': 4,
        '最低': 5, '5': 5,
    }
    try:
        return int(value)
    except (ValueError, TypeError):
        return mapping.get(str(value).strip(), 3)


def generate_template(filename='台账导入模板.xlsx'):
    """
    生成导入模板文件
    包含所有字段的示例数据
    """
    os.makedirs('media/templates', exist_ok=True)
    file_path = f'media/templates/{filename}'

    columns = [
        ('台账标题', '必填'),
        ('台账类型', '公文/督查/会议/项目/资产'),
        ('所属部门', '必填'),
        ('办理状态', '待办/办理中/已完成/超期'),
        ('优先级', '紧急=1/重要=2/一般=3/较低=4/最低=5'),
        ('负责人', ''),
        ('联系方式', ''),
        ('文号', ''),
        ('内容', ''),
        ('备注', ''),
    ]

    data = [
        ['示例台账1', '公文', '综合办公室', '待办', '紧急', '张三', '13800138000', '〔2024〕001号', '测试内容', '备注'],
        ['示例台账2', '督查', '监察部门', '办理中', '重要', '李四', '13900139000', '〔2024〕002号', '测试内容', ''],
    ]

    wb = Workbook()
    ws = wb.active
    ws.title = '台账导入模板'

    # 样式
    header_font = Font(name='微软雅黑', bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
    note_fill = PatternFill(start_color='FFF2CC', end_color='FFF2CC', fill_type='solid')

    # 标题行
    for col_idx, (header, note) in enumerate(columns, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center')

    # 说明行
    for col_idx, (header, note) in enumerate(columns, 1):
        cell = ws.cell(row=2, column=col_idx, value=f"说明: {note}" if note else '')
        cell.fill = note_fill
        cell.alignment = Alignment(horizontal='center')

    # 示例数据
    for row_idx, row_data in enumerate(data, 3):
        for col_idx, value in enumerate(row_data, 1):
            ws.cell(row=row_idx, column=col_idx, value=value)

    # 列宽
    widths = [30, 15, 20, 15, 20, 15, 20, 20, 40, 30]
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    ws.freeze_panes = 'A3'
    wb.save(file_path)
    return file_path
