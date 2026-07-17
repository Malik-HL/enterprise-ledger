"""
台账管理模块 - 视图逻辑
处理台账的增删改查、导入导出、归档等核心业务
"""
import os
import csv
import json
import logging
from datetime import datetime, timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse, FileResponse
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.db.models import Q, Count, F
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone

from .models import Ledger, Category, LedgerAttachment, LedgerImportHistory
from .forms import LedgerForm, LedgerFilterForm, CategoryForm
from .serializers import LedgerSerializer
from utils.excel_utils import export_to_excel, import_from_excel
from utils.decorators import role_required, admin_required
from system.models import OperationLog

logger = logging.getLogger(__name__)


def _parse_ids(request):
    """从 POST 表单或 JSON body 提取 ids 列表"""
    ids = request.POST.get('ids', '')
    if not ids:
        try:
            data = json.loads(request.body or b'{}')
            ids = data.get('ids', '')
        except Exception:
            ids = ''
    if isinstance(ids, list):
        return [int(i) for i in ids if str(i).strip().isdigit()]
    return [int(i) for i in str(ids).split(',') if str(i).strip().isdigit()]


# ========== 基础视图 ==========

@login_required
def ledger_index(request):
    """台账管理首页 - 仪表盘"""
    qs = Ledger.objects.filter(is_deleted=False)

    # 基础统计
    total = qs.count()
    overdue = qs.filter(status='overdue').count()
    completed = qs.filter(status='completed').count()
    pending = qs.filter(status__in=['pending', 'processing']).count()

    # 各类型统计 -> JSON
    type_stats_qs = qs.values('ledger_type').annotate(count=Count('id'))
    by_type = {item['ledger_type']: item['count'] for item in type_stats_qs}

    # 月度趋势（最近12个月）
    from datetime import date
    from calendar import monthrange
    today = timezone.now()
    months = []
    for i in range(11, -1, -1):
        year = today.year
        month = today.month - i
        while month <= 0:
            month += 12
            year -= 1
        _, last_day = monthrange(year, month)
        start = timezone.make_aware(datetime(year, month, 1))
        end = timezone.make_aware(datetime(year, month, last_day, 23, 59, 59))
        count = qs.filter(create_time__gte=start, create_time__lte=end).count()
        months.append({
            'month': f'{year}-{month:02d}',
            'count': count
        })

    # 各部门统计
    dept_stats = qs.values('dept').annotate(count=Count('id')).order_by('-count')[:10]

    # 最近新增
    recent_ledgers = qs.order_by('-create_time')[:10]

    context = {
        'overview': {
            'total': total,
            'completed': completed,
            'pending': pending,
            'overdue': overdue,
            'by_type_json': json.dumps(by_type),
        },
        'trend_data': json.dumps(months),
        'dept_stats': list(dept_stats),
        'recent_ledgers': recent_ledgers,
        'page_title': '台账总览',
    }
    return render(request, 'ledger/index.html', context)


@login_required
def ledger_list(request):
    """
    台账列表页（仿Excel表格界面）
    支持多条件筛选、分页、排序
    """
    # 获取筛选参数
    filter_form = LedgerFilterForm(request.GET)
    
    # 构建查询集
    queryset = Ledger.objects.filter(is_deleted=False).select_related('category', 'created_by')

    # 应用筛选条件
    if request.GET.get('title'):
        queryset = queryset.filter(title__icontains=request.GET['title'])
    if request.GET.get('ledger_type'):
        queryset = queryset.filter(ledger_type=request.GET['ledger_type'])
    if request.GET.get('status'):
        queryset = queryset.filter(status=request.GET['status'])
    if request.GET.get('dept'):
        queryset = queryset.filter(dept__icontains=request.GET['dept'])
    if request.GET.get('handler'):
        queryset = queryset.filter(handler__icontains=request.GET['handler'])
    if request.GET.get('priority'):
        queryset = queryset.filter(priority=int(request.GET['priority']))
    if request.GET.get('is_archived'):
        queryset = queryset.filter(is_archived=request.GET['is_archived'] == 'true')
    if request.GET.get('date_from'):
        queryset = queryset.filter(create_time__date__gte=request.GET['date_from'])
    if request.GET.get('date_to'):
        queryset = queryset.filter(create_time__date__lte=request.GET['date_to'])
    if request.GET.get('risk_level'):
        queryset = queryset.filter(risk_level=int(request.GET['risk_level']))

    # 排序
    order_field = request.GET.get('order_field', 'create_time')
    order_dir = request.GET.get('order_dir', 'desc')
    order_prefix = '-' if order_dir == 'desc' else ''
    queryset = queryset.order_by(f'{order_prefix}{order_field}')

    # 分页处理
    page = request.GET.get('page', 1)
    page_size = int(request.GET.get('page_size', 50))  # 默认50条，适配仿Excel
    paginator = Paginator(queryset, page_size)
    try:
        ledgers = paginator.page(page)
    except PageNotAnInteger:
        ledgers = paginator.page(1)
    except EmptyPage:
        ledgers = paginator.page(paginator.num_pages)

    context = {
        'ledgers': ledgers,
        'filter_form': filter_form,
        'page_title': '台账列表',
        'total_count': paginator.count,
        'page_size': page_size,
    }
    return render(request, 'ledger/ledger_list.html', context)


def _save_attachments(ledger, request):
    """保存上传的附件到台账，返回创建数量"""
    import os
    from django.conf import settings
    saved = 0
    upload_dir = os.path.join(settings.MEDIA_ROOT, 'uploads')
    os.makedirs(upload_dir, exist_ok=True)
    files = request.FILES.getlist('attachment_files')
    for uploaded_file in files:
        # 避免文件名冲突，加上时间戳前缀
        import time
        safe_name = f"{int(time.time())}_{uploaded_file.name}"
        dest_path = os.path.join(upload_dir, safe_name)
        with open(dest_path, 'wb') as f:
            for chunk in uploaded_file.chunks():
                f.write(chunk)
        LedgerAttachment.objects.create(
            ledger=ledger,
            file_name=uploaded_file.name,
            file_path='uploads/' + safe_name,   # 相对于 MEDIA_ROOT 的路径
            file_size=uploaded_file.size,
            file_type=uploaded_file.content_type or '',
            uploaded_by=request.user,
        )
        saved += 1
    return saved


def ledger_create(request):
    """新建台账"""
    if request.method == 'POST':
        form = LedgerForm(request.POST)
        if form.is_valid():
            ledger = form.save(commit=False)
            ledger.created_by = request.user
            ledger.save()
            _save_attachments(ledger, request)
            return JsonResponse({'code': 0, 'msg': '创建成功', 'data': {'id': ledger.id}})
        return JsonResponse({'code': 1, 'msg': '表单验证失败', 'errors': form.errors})
    
    form = LedgerForm()
    categories = Category.objects.filter(is_active=True)
    context = {
        'form': form,
        'categories': categories,
        'page_title': '新建台账',
        'is_edit': False,
    }
    return render(request, 'ledger/ledger_edit.html', context)


@login_required
def ledger_edit(request, pk):
    """编辑台账"""
    ledger = get_object_or_404(Ledger, pk=pk, is_deleted=False)

    # 普通员工只能编辑自己创建的台账
    if not request.user.is_superuser:
        if ledger.created_by and ledger.created_by.id != request.user.id:
            return JsonResponse({'code': 1, 'msg': '无权限编辑此台账'})

    if request.method == 'POST':
        form = LedgerForm(request.POST, instance=ledger)
        if form.is_valid():
            form.save()
            _save_attachments(ledger, request)
            return JsonResponse({'code': 0, 'msg': '保存成功'})
        return JsonResponse({'code': 1, 'msg': '表单验证失败', 'errors': form.errors})

    form = LedgerForm(instance=ledger)
    categories = Category.objects.filter(is_active=True)
    context = {
        'form': form,
        'ledger': ledger,
        'categories': categories,
        'page_title': '编辑台账',
        'is_edit': True,
    }
    return render(request, 'ledger/ledger_edit.html', context)


@login_required
def attachment_delete(request, pk):
    """删除台账附件"""
    att = get_object_or_404(LedgerAttachment, pk=pk)
    # 权限：超管或附件上传者可删
    if not request.user.is_superuser and att.uploaded_by_id != request.user.id:
        return JsonResponse({'code': 1, 'msg': '无权限删除此附件'})
    att.delete()
    return JsonResponse({'code': 0, 'msg': '附件已删除'})


@login_required
def attachment_download(request, pk):
    """下载台账附件"""
    import os
    from urllib.parse import quote
    from django.conf import settings
    att = get_object_or_404(LedgerAttachment, pk=pk)
    file_abs = os.path.join(settings.MEDIA_ROOT, att.file_path)
    if not os.path.exists(file_abs):
        return HttpResponse('文件不存在', status=404)
    # 兼容中文文件名
    encoded = quote(att.file_name.encode('utf-8') if isinstance(att.file_name, str) else att.file_name)
    response = FileResponse(
        open(file_abs, 'rb'),
        as_attachment=True,
        filename=att.file_name
    )
    response['Content-Disposition'] = f"attachment; filename=\"{att.file_name}\"; filename*=UTF-8''{encoded}"
    return response


@login_required
def ledger_detail(request, pk):
    """台账详情"""
    ledger = get_object_or_404(Ledger, pk=pk, is_deleted=False)
    
    # 脱敏处理：普通员工不显示完整联系方式
    contact_info = ledger.contact_info
    if not request.user.is_superuser and contact_info:
        # 手机号脱敏：138****5678
        if len(contact_info) >= 7:
            contact_info = contact_info[:3] + '****' + contact_info[-4:]
    
    context = {
        'ledger': ledger,
        'contact_info': contact_info,
        'page_title': '台账详情',
    }
    return render(request, 'ledger/ledger_detail.html', context)


@login_required
@admin_required
def ledger_delete(request, pk):
    """删除台账（软删除，仅管理员可用）"""
    ledger = get_object_or_404(Ledger, pk=pk, is_deleted=False)
    ledger.soft_delete()
    return JsonResponse({'code': 0, 'msg': '删除成功'})


@login_required
@admin_required
def ledger_archive_one(request, pk):
    """单条归档 / 取消归档"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    ledger = get_object_or_404(Ledger, pk=pk, is_deleted=False)
    if ledger.is_archived:
        ledger.is_archived = False
        ledger.archive_time = None
        ledger.save(update_fields=['is_archived', 'archive_time'])
        return JsonResponse({'code': 0, 'msg': '已取消归档', 'data': {'is_archived': False}})
    ledger.archive()
    return JsonResponse({'code': 0, 'msg': '已归档', 'data': {'is_archived': True}})


# ========== 批量操作 ==========

@login_required
def ledger_batch_delete(request):
    """批量删除台账"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    if not request.user.is_superuser:
        return JsonResponse({'code': 1, 'msg': '无权限执行批量删除'})

    id_list = _parse_ids(request)
    if not id_list:
        return JsonResponse({'code': 1, 'msg': '请选择要删除的台账'})
    count = Ledger.objects.filter(pk__in=id_list).update(
        is_deleted=True, delete_time=timezone.now()
    )
    return JsonResponse({'code': 0, 'msg': f'成功删除 {count} 条台账'})


@login_required
def ledger_batch_archive(request):
    """批量归档台账"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})

    id_list = _parse_ids(request)
    if not id_list:
        return JsonResponse({'code': 1, 'msg': '请选择要归档的台账'})
    now = timezone.now()
    count = Ledger.objects.filter(pk__in=id_list).update(
        is_archived=True, archive_time=now
    )
    return JsonResponse({'code': 0, 'msg': f'成功归档 {count} 条台账'})


@login_required
def ledger_batch_update_status(request):
    """批量更新状态"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    ids = request.POST.get('ids', '')
    status = request.POST.get('status', '')
    if not ids or not status:
        return JsonResponse({'code': 1, 'msg': '参数不完整'})
    
    id_list = [int(i) for i in ids.split(',') if i.strip().isdigit()]
    update_fields = ['status']
    if status == 'completed':
        update_fields.append('complete_time')
    
    count = Ledger.objects.filter(pk__in=id_list).update(status=status, **{'complete_time' if status == 'completed' else '': timezone.now()})
    if status == 'completed':
        count = Ledger.objects.filter(pk__in=id_list).update(status=status, complete_time=timezone.now())
    else:
        count = Ledger.objects.filter(pk__in=id_list).update(status=status)
    
    return JsonResponse({'code': 0, 'msg': f'成功更新 {count} 条台账状态'})


# ========== 单元格在线编辑（AJAX）==========

@login_required
@csrf_exempt
def ledger_cell_update(request):
    """
    仿Excel单元格在线编辑接口
    接收前端单元格修改请求，更新指定字段
    """
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    try:
        data = json.loads(request.body)
        ledger_id = data.get('id')
        field = data.get('field')
        value = data.get('value')

        if not all([ledger_id, field]):
            return JsonResponse({'code': 1, 'msg': '参数不完整'})

        ledger = Ledger.objects.get(pk=ledger_id, is_deleted=False)

        # 字段白名单（允许在线修改的字段）
        allowed_fields = [
            'title', 'content', 'ledger_type', 'status', 'priority',
            'handler', 'dept', 'category_id', 'doc_number', 'deadline',
            'remark', 'risk_level'
        ]
        if field not in allowed_fields:
            return JsonResponse({'code': 1, 'msg': f'字段 {field} 不允许在线修改'})

        # 权限检查
        if not request.user.is_superuser:
            if ledger.created_by and ledger.created_by.id != request.user.id:
                return JsonResponse({'code': 1, 'msg': '无权限修改此记录'})

        # 类型转换
        if field == 'category_id':
            setattr(ledger, 'category_id', value)
        elif field in ('priority', 'risk_level'):
            setattr(ledger, field, int(value))
        else:
            setattr(ledger, field, value)

        ledger.save(update_fields=[field, 'update_time'])
        
        logger.info(f"用户 {request.user.username} 修改了台账 {ledger_id} 的字段 {field}")
        return JsonResponse({'code': 0, 'msg': '修改成功'})

    except Ledger.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '台账不存在'})
    except Exception as e:
        logger.error(f"单元格修改失败: {e}")
        return JsonResponse({'code': 1, 'msg': f'修改失败: {str(e)}'})


# ========== Excel/CSV 导入导出 ==========

@login_required
def ledger_export(request):
    """
    批量导出台账数据
    支持 Excel 和 CSV 格式
    """
    export_format = request.GET.get('format', 'excel')
    
    # 获取筛选条件（复用列表页逻辑）
    queryset = Ledger.objects.filter(is_deleted=False).select_related('category')

    # 应用筛选
    if request.GET.get('title'):
        queryset = queryset.filter(title__icontains=request.GET['title'])
    if request.GET.get('ledger_type'):
        queryset = queryset.filter(ledger_type=request.GET['ledger_type'])
    if request.GET.get('status'):
        queryset = queryset.filter(status=request.GET['status'])
    if request.GET.get('dept'):
        queryset = queryset.filter(dept__icontains=request.GET['dept'])
    if request.GET.get('ids'):
        id_list = [int(i) for i in request.GET['ids'].split(',')]
        queryset = queryset.filter(pk__in=id_list)

    # 准备导出数据
    columns = [
        ('title', '台账标题'),
        ('ledger_type', '台账类型'),
        ('category__name', '分类'),
        ('dept', '所属部门'),
        ('status', '办理状态'),
        ('priority', '优先级'),
        ('handler', '负责人'),
        ('contact_info', '联系方式'),
        ('doc_number', '文号'),
        ('create_time', '创建时间'),
        ('deadline', '截止日期'),
        ('complete_time', '完成时间'),
        ('is_archived', '是否归档'),
        ('risk_level', '风险等级'),
        ('ml_category', 'ML预测分类'),
        ('remark', '备注'),
    ]

    data_list = []
    for ledger in queryset:
        row = {}
        for field, label in columns:
            value = ledger
            for attr in field.split('__'):
                value = getattr(value, attr, '')
            if field in ('create_time', 'deadline', 'complete_time'):
                value = value.strftime('%Y-%m-%d %H:%M') if value else ''
            elif field == 'ledger_type':
                value = ledger.get_ledger_type_display()
            elif field == 'status':
                value = ledger.get_status_display()
            elif field == 'priority':
                value = dict(Ledger.PRIORITY_CHOICES).get(value, value)
            elif field == 'risk_level':
                value = dict(Ledger.RISK_LEVEL_CHOICES).get(value, value)
            elif field == 'is_archived':
                value = '是' if value else '否'
            row[label] = value or ''
        data_list.append(row)

    if not data_list:
        return JsonResponse({'code': 1, 'msg': '无数据可导出'})

    # 生成文件
    filename = f"台账导出_{timezone.now().strftime('%Y%m%d_%H%M%S')}"
    file_path = export_to_excel(data_list, columns, filename, export_format)

    response = FileResponse(
        open(file_path, 'rb'),
        as_attachment=True,
        filename=f"{filename}.{'xlsx' if export_format == 'excel' else 'csv'}"
    )
    return response


@login_required
def ledger_import(request):
    """导入台账页面"""
    context = {'page_title': '批量导入台账'}
    return render(request, 'ledger/ledger_import.html', context)


@login_required
def ledger_import_process(request):
    """
    处理 Excel/CSV 批量导入
    返回导入结果统计
    """
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})

    uploaded_file = request.FILES.get('file')
    if not uploaded_file:
        return JsonResponse({'code': 1, 'msg': '请选择要上传的文件'})

    # 保存上传文件
    upload_dir = os.path.join('media', 'uploads')
    os.makedirs(upload_dir, exist_ok=True)
    file_path = os.path.join(upload_dir, uploaded_file.name)
    with open(file_path, 'wb') as f:
        for chunk in uploaded_file.chunks():
            f.write(chunk)

    # 解析并导入
    try:
        result = import_from_excel(file_path, request.user)
        return JsonResponse({
            'code': 0,
            'msg': f"导入完成：成功 {result['success']} 条，失败 {result['failed']} 条",
            'data': result
        })
    except Exception as e:
        logger.error(f"导入失败: {e}")
        return JsonResponse({'code': 1, 'msg': f'导入失败: {str(e)}'})


@login_required
def download_template(request):
    """
    下载台账导入模板
    不落盘，直接从内存生成
    表头与 utils.excel_utils.import_from_excel 读取逻辑保持一致
    """
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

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
    header_font = Font(name='微软雅黑', bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
    note_fill = PatternFill(start_color='FFF2CC', end_color='FFF2CC', fill_type='solid')

    for col_idx, (header, _note) in enumerate(columns, 1):
        c = ws.cell(row=1, column=col_idx, value=header)
        c.font = header_font; c.fill = header_fill
        c.alignment = Alignment(horizontal='center')
    for col_idx, (_header, note) in enumerate(columns, 1):
        c = ws.cell(row=2, column=col_idx, value=f"说明: {note}" if note else '')
        c.fill = note_fill
        c.alignment = Alignment(horizontal='center')
    for row_idx, row_data in enumerate(data, 3):
        for col_idx, value in enumerate(row_data, 1):
            ws.cell(row=row_idx, column=col_idx, value=value)
    widths = [30, 15, 20, 15, 20, 15, 20, 20, 40, 30]
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = 'A3'

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="ledger_import_template.xlsx"'
    return response


# ========== 归档管理 ==========

@login_required
def ledger_archive_list(request):
    """归档台账列表"""
    queryset = Ledger.objects.filter(
        is_deleted=False, is_archived=True
    ).select_related('category', 'created_by').order_by('-archive_time')

    # 筛选参数
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    dept_filter = request.GET.get('dept', '').strip()
    if date_from:
        queryset = queryset.filter(archive_time__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(archive_time__date__lte=date_to)
    if dept_filter:
        queryset = queryset.filter(dept=dept_filter)

    # 统计（不应用筛选，避免下方卡片值与列表不一致）
    archived_qs = Ledger.objects.filter(is_deleted=False, is_archived=True)
    total_archived = archived_qs.count()
    now = timezone.now()
    overdue_count = archived_qs.filter(deadline__lt=now.date()).count()
    this_month_count = archived_qs.filter(
        archive_time__year=now.year, archive_time__month=now.month
    ).count()
    archived_size = total_archived  # 这里为“条数”。如需记录体量可查询 attachment 表后累加 file_size

    # 部门下拉（按现有数据动态生成）
    departments = [
        {'id': name, 'name': name}
        for name in archived_qs.values_list('dept', flat=True).distinct().order_by('dept')
        if name
    ]

    # 分页
    paginator = Paginator(queryset, 30)
    page = request.GET.get('page', 1)
    try:
        ledgers = paginator.page(page)
    except PageNotAnInteger:
        ledgers = paginator.page(1)

    context = {
        'ledgers': ledgers,
        'page_title': '归档台账管理',
        'total_archived': total_archived,
        'overdue_count': overdue_count,
        'this_month_count': this_month_count,
        'archived_size': archived_size,
        'departments': departments,
    }
    return render(request, 'ledger/ledger_archive.html', context)


# ========== 归档恢复 / 彻底删除 ==========

@login_required
def ledger_unarchive_one(request, pk):
    """恢复单个归档台账"""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '仅支持POST请求'})
    try:
        ledger = Ledger.all_objects.get(pk=pk)
        ledger.is_archived = False
        ledger.archive_time = None
        ledger.save(update_fields=['is_archived', 'archive_time'])
        return JsonResponse({'success': True, 'message': '恢复成功'})
    except Ledger.DoesNotExist:
        return JsonResponse({'success': False, 'message': '台账不存在'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


@login_required
@admin_required
def ledger_delete_permanently(request, pk):
    """彻底删除单个归档台账（软删除记录本身）"""
    if request.method != 'DELETE' and request.method != 'POST':
        return JsonResponse({'success': False, 'message': '不支持的请求方法'})
    try:
        ledger = Ledger.all_objects.get(pk=pk)
        ledger.delete()  # 硬删除
        return JsonResponse({'success': True, 'message': '彻底删除成功'})
    except Ledger.DoesNotExist:
        return JsonResponse({'success': False, 'message': '台账不存在'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


@login_required
@admin_required
def ledger_batch_delete_permanently(request):
    """批量彻底删除归档台账"""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '仅支持POST请求'})
    try:
        import json
        body = json.loads(request.body)
        ids = body.get('ids', [])
        if not ids:
            return JsonResponse({'success': False, 'message': '请选择要删除的台账'})
        count, _ = Ledger.all_objects.filter(pk__in=ids).delete()
        return JsonResponse({'success': True, 'message': f'彻底删除 {count} 条台账'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


@login_required
def ledger_unarchive(request):
    """取消归档"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    ids = request.POST.get('ids', '')
    if not ids:
        return JsonResponse({'code': 1, 'msg': '请选择要取消归档的台账'})
    
    id_list = [int(i) for i in ids.split(',') if i.strip().isdigit()]
    count = Ledger.objects.filter(pk__in=id_list).update(
        is_archived=False, archive_time=None
    )
    return JsonResponse({'code': 0, 'msg': f'成功取消归档 {count} 条台账'})


# ========== 分类管理 ==========

@login_required
@admin_required
def category_list(request):
    """分类列表"""
    categories = Category.objects.all().order_by('code')
    return render(request, 'ledger/category_list.html', {
        'categories': categories,
        'page_title': '分类管理',
    })


@login_required
@admin_required
def category_create(request):
    """新建分类"""
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            form.save()
            return JsonResponse({'code': 0, 'msg': '创建成功'})
        return JsonResponse({'code': 1, 'msg': '表单验证失败', 'errors': form.errors})
    
    form = CategoryForm()
    return render(request, 'ledger/category_edit.html', {
        'form': form,
        'page_title': '新建分类',
    })


@login_required
@admin_required
def category_edit(request, pk):
    """编辑分类"""
    category = get_object_or_404(Category, pk=pk)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            return JsonResponse({'code': 0, 'msg': '保存成功'})
        return JsonResponse({'code': 1, 'msg': '表单验证失败', 'errors': form.errors})
    
    form = CategoryForm(instance=category)
    return render(request, 'ledger/category_edit.html', {
        'form': form,
        'category': category,
        'page_title': '编辑分类',
    })


# ========== API 接口（DRF）==========

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status


class LedgerListAPI(APIView):
    """台账列表 API"""

    def get(self, request):
        """GET: 获取台账列表（分页）"""
        queryset = Ledger.objects.filter(is_deleted=False)
        
        # 筛选
        if request.query_params.get('title'):
            queryset = queryset.filter(title__icontains=request.query_params['title'])
        if request.query_params.get('ledger_type'):
            queryset = queryset.filter(ledger_type=request.query_params['ledger_type'])
        if request.query_params.get('status'):
            queryset = queryset.filter(status=request.query_params['status'])
        
        # 分页
        page = int(request.query_params.get('page', 1))
        page_size = int(request.query_params.get('page_size', 20))
        paginator = Paginator(queryset, page_size)
        
        try:
            ledgers = paginator.page(page)
        except:
            ledgers = paginator.page(1)
        
        serializer = LedgerSerializer(ledgers, many=True)
        return Response({
            'code': 0,
            'data': {
                'total': paginator.count,
                'page': page,
                'page_size': page_size,
                'results': serializer.data
            }
        })

    def post(self, request):
        """POST: 新建台账"""
        serializer = LedgerSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(created_by=request.user)
            return Response({'code': 0, 'msg': '创建成功', 'data': serializer.data}, status=status.HTTP_201_CREATED)
        return Response({'code': 1, 'msg': '验证失败', 'errors': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)
