"""
大数据分析模块 - 视图逻辑
提供数据分析大屏、统计报表、清洗管理等页面
"""
import json
import logging
from datetime import datetime, timedelta

from django.shortcuts import render
from django.http import JsonResponse, HttpResponse
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Avg
from django.utils import timezone

from ledger.models import Ledger
from .cleaning import DataCleaner, BatchDataProcessor
from .statistics import StatisticsEngine, ReportGenerator

logger = logging.getLogger(__name__)


@login_required
def dashboard(request):
    """
    数据大屏首页
    展示 ECharts 可视化图表：状态分布、趋势分析、部门排名等
    """
    queryset = Ledger.objects.filter(is_deleted=False)

    engine = StatisticsEngine()
    engine.load_from_queryset(queryset)
    report = engine.generate_full_report()

    raw = report.get('overview', {})
    by_status = raw.get('by_status', {})
    risk_dist = raw.get('risk_distribution', {})
    total = raw.get('total', 0)
    completed = by_status.get('completed', 0)

    # 构建模板需要的 overview 结构
    overview = {
        'total': total,
        'completed': completed,
        'pending': by_status.get('pending', 0) + by_status.get('processing', 0),
        'overdue': by_status.get('overdue', 0),
        'high_risk': risk_dist.get(3, 0),
        'completion_rate': round(completed / total * 100, 1) if total > 0 else 0,
        'by_type': raw.get('by_type', {}),
        'by_dept': raw.get('by_dept', {}),
    }

    # ECharts 配置
    echarts_options = ReportGenerator.generate_echarts_options(report)

    context = {
        'page_title': '数据分析大屏',
        'overview': overview,
        'echarts_options': json.dumps(echarts_options, ensure_ascii=False),
        'report': report,
    }
    return render(request, 'analysis/dashboard.html', context)


@login_required
def statistics_report(request):
    """
    统计分析报表页
    提供多维度统计、可导出 PDF 报告
    """
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')

    qs = Ledger.objects.filter(is_deleted=False)
    if date_from:
        qs = qs.filter(create_time__date__gte=date_from)
    if date_to:
        qs = qs.filter(create_time__date__lte=date_to)

    total = qs.count()
    completed = qs.filter(status='completed').count()
    in_progress = qs.filter(status__in=['pending', 'processing']).count()
    overdue = qs.filter(status='overdue').count()
    completion_rate = round(completed / total * 100, 1) if total > 0 else 0
    overdue_rate = round(overdue / total * 100, 1) if total > 0 else 0

    risk_none = qs.filter(risk_level=0).count()
    risk_low = qs.filter(risk_level=1).count()
    risk_medium = qs.filter(risk_level=2).count()
    risk_high = qs.filter(risk_level=3).count()

    # 部门统计
    from django.db.models import Count
    dept_qs = qs.values('dept').annotate(total=Count('id'))
    dept_completed = dict(qs.filter(status='completed').values_list('dept').annotate(c=Count('id')).values_list('dept', 'c'))
    dept_in_progress = dict(qs.filter(status__in=['pending', 'processing']).values_list('dept').annotate(c=Count('id')).values_list('dept', 'c'))
    dept_stats = []
    for item in dept_qs:
        d = item['dept']
        t = item['total']
        c = dept_completed.get(d, 0)
        ip = dept_in_progress.get(d, 0)
        rate = round(c / t * 100, 1) if t > 0 else 0
        dept_stats.append({'name': d, 'total': t, 'completed': c, 'in_progress': ip, 'completion_rate': rate})

    # 类型分布（ECharts 饼图）
    type_qs = qs.values('ledger_type').annotate(c=Count('id'))
    type_labels = {'document': '公文', 'supervision': '督查', 'meeting': '会议', 'project': '项目', 'asset': '资产'}
    type_stats = json.dumps([{'name': type_labels.get(item['ledger_type'], item['ledger_type']), 'value': item['c']} for item in type_qs])

    # 月度趋势（最近12个月）
    from datetime import date
    from calendar import monthrange
    today = timezone.now()
    dates = []
    created = []
    in_prog = []
    comp = []
    over = []
    for i in range(11, -1, -1):
        year = today.year
        month = today.month - i
        while month <= 0:
            month += 12
            year -= 1
        _, last_day = monthrange(year, month)
        start = timezone.make_aware(datetime(year, month, 1))
        end = timezone.make_aware(datetime(year, month, last_day, 23, 59, 59))
        mqs = qs.filter(create_time__gte=start, create_time__lte=end)
        dates.append(f'{year}-{month:02d}')
        created.append(mqs.count())
        in_prog.append(mqs.filter(status__in=['pending', 'processing']).count())
        comp.append(mqs.filter(status='completed').count())
        over.append(mqs.filter(status='overdue').count())
    trend_data = json.dumps({'dates': dates, 'created': created, 'in_progress': in_prog, 'completed': comp, 'overdue': over})

    context = {
        'page_title': '统计分析报表',
        'overview': {
            'total': total,
            'completed': completed,
            'in_progress': in_progress,
            'overdue': overdue,
            'completion_rate': completion_rate,
            'overdue_rate': overdue_rate,
            'risk_none': risk_none,
            'risk_low': risk_low,
            'risk_medium': risk_medium,
            'risk_high': risk_high,
        },
        'dept_stats': dept_stats,
        'type_stats': type_stats,
        'trend_data': trend_data,
    }
    return render(request, 'analysis/stats.html', context)


@login_required
def statistics_api(request):
    """
    统计 API
    返回 JSON 格式的统计数据，供前端图表调用
    """
    dimension = request.GET.get('dimension', 'month')
    metric = request.GET.get('metric', 'count')
    
    queryset = Ledger.objects.filter(is_deleted=False)
    engine = StatisticsEngine()
    engine.load_from_queryset(queryset)
    
    if metric == 'trend':
        data = engine.get_trend_analysis(dimension=dimension, periods=12)
    elif metric == 'dept_ranking':
        data = engine.get_dept_ranking(limit=20)
    elif metric == 'efficiency':
        data = engine.get_efficiency_analysis()
    elif metric == 'heatmap':
        data = engine.get_time_based_heatmap()
    else:
        data = engine.get_overview_stats()
    
    return JsonResponse({'code': 0, 'data': data})


@login_required
def data_cleaning(request):
    """
    数据清洗管理页面
    展示清洗配置、异常检测结果
    """
    from ledger.models import CleaningHistory

    total = Ledger.objects.filter(is_deleted=False).count()
    cleaner = DataCleaner()
    cleaner.load_data(Ledger.objects.filter(is_deleted=False))
    try:
        _, report = cleaner.clean_all()
    except Exception:
        report = {'anomalies_detected': [], 'nulls_filled': {}}

    # anomalies_detected 是 list，每项是 dict，含 'count' 字段
    anomalies_list = report.get('anomalies_detected', [])
    if isinstance(anomalies_list, list):
        problem_records = sum(a.get('count', 0) for a in anomalies_list)
    else:
        problem_records = sum(anomalies_list.values())

    nulls_filled = report.get('nulls_filled', {})
    if isinstance(nulls_filled, dict):
        fixed_records = sum(nulls_filled.values())
    else:
        fixed_records = 0

    # 查询最近的清洗历史
    cleaning_history = CleaningHistory.objects.all()[:20]

    context = {
        'page_title': '数据清洗管理',
        'stats': {
            'total_records': total,
            'problem_records': problem_records,
            'fixed_records': fixed_records,
            'data_quality': 100.0 if total == 0 else round((total - problem_records) / max(total, 1) * 100, 1),
        },
        'cleaning_history': cleaning_history,
    }
    return render(request, 'analysis/cleaning.html', context)


@login_required
def data_cleaning_run(request):
    """
    执行数据清洗
    返回清洗报告，同时持久化清洗历史
    """
    import json
    from ledger.models import CleaningHistory

    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})

    operation = request.POST.get('operation', 'all')
    # 合法 operation 限定的几个
    valid_ops = {op for op, _ in CleaningHistory.OPERATION_CHOICES}
    if operation not in valid_ops:
        operation = 'all'

    try:
        # 获取待清洗数据
        queryset = Ledger.objects.filter(is_deleted=False)

        # 执行清洗
        cleaner = DataCleaner()
        cleaner.load_data(queryset)
        cleaned_df, report = cleaner.clean_all()

        anomalies = report.get('anomalies_detected', [])
        nulls_filled = report.get('nulls_filled', {}) or {}
        problem_count = sum(a.get('count', 0) for a in anomalies) if isinstance(anomalies, list) else 0
        fixed_count = sum(nulls_filled.values()) if isinstance(nulls_filled, dict) else 0

        # 统计结果
        result = {
            'original_count': cleaner.original_count,
            'cleaned_count': len(cleaned_df),
            'duplicates_removed': report.get('duplicates_removed', 0),
            'nulls_filled': nulls_filled,
            'anomalies': anomalies,
        }

        # 持久化清洗历史
        try:
            CleaningHistory.objects.create(
                operation=operation,
                processed_count=cleaner.original_count,
                problem_count=problem_count,
                fixed_count=fixed_count,
                duplicates_removed=report.get('duplicates_removed', 0),
                nulls_filled_total=fixed_count,
                anomaly_detail=json.dumps(anomalies, ensure_ascii=False, default=str),
                status='success' if problem_count == 0 else 'partial',
                user=request.user if request.user.is_authenticated else None,
            )
        except Exception as hist_err:
            logger.warning(f'清洗历史写入失败: {hist_err}')

        logger.info(f"数据清洗完成: 原始 {result['original_count']} 条，异常检测 {len(result['anomalies'])} 项")

        return JsonResponse({
            'code': 0,
            'msg': '清洗完成',
            'data': result
        })

    except Exception as e:
        logger.error(f"数据清洗失败: {e}")
        # 记录失败状态
        try:
            CleaningHistory.objects.create(
                operation=operation,
                processed_count=0,
                problem_count=0,
                fixed_count=0,
                duplicates_removed=0,
                nulls_filled_total=0,
                anomaly_detail='',
                status='failed',
                user=request.user if request.user.is_authenticated else None,
            )
        except Exception:
            pass
        return JsonResponse({'code': 1, 'msg': f'清洗失败: {str(e)}'})


@login_required
def advanced_search(request):
    """
    高级多维检索
    支持复杂条件组合、全局模糊查询
    """
    context = {
        'page_title': '高级检索',
    }
    return render(request, 'analysis/search.html', context)


@login_required
def advanced_search_api(request):
    """
    高级检索 API
    支持全文搜索、多条件组合
    """
    keyword = request.GET.get('keyword', '').strip()
    ledger_type = request.GET.get('ledger_type', '')
    status = request.GET.get('status', '')
    dept = request.GET.get('dept', '')
    handler = request.GET.get('handler', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    priority = request.GET.get('priority', '')
    risk_level = request.GET.get('risk_level', '')

    queryset = Ledger.objects.filter(is_deleted=False)

    # 全局模糊搜索
    if keyword:
        queryset = queryset.filter(
            Q(title__icontains=keyword) |
            Q(content__icontains=keyword) |
            Q(handler__icontains=keyword) |
            Q(doc_number__icontains=keyword) |
            Q(remark__icontains=keyword)
        )

    if ledger_type:
        queryset = queryset.filter(ledger_type=ledger_type)
    if status:
        queryset = queryset.filter(status=status)
    if dept:
        queryset = queryset.filter(dept__icontains=dept)
    if handler:
        queryset = queryset.filter(handler__icontains=handler)
    if date_from:
        queryset = queryset.filter(create_time__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(create_time__date__lte=date_to)
    if priority:
        queryset = queryset.filter(priority=int(priority))
    if risk_level:
        queryset = queryset.filter(risk_level=int(risk_level))

    # 分页
    page = int(request.GET.get('page', 1))
    page_size = int(request.GET.get('page_size', 20))
    paginator = Paginator(queryset, page_size)
    
    try:
        results = paginator.page(page)
    except:
        results = paginator.page(1)

    data = [{
        'id': ledger.id,
        'title': ledger.title,
        'ledger_type': ledger.ledger_type,
        'ledger_type_text': ledger.get_ledger_type_display(),
        'status': ledger.status,
        'status_text': ledger.get_status_display(),
        'dept': ledger.dept,
        'handler': ledger.handler,
        'priority': ledger.priority,
        'priority_text': ledger.get_priority_display(),
        'risk_level': ledger.risk_level,
        'risk_level_text': ledger.get_risk_display(),
        'create_time': ledger.create_time.strftime('%Y-%m-%d'),
        'deadline': ledger.deadline.strftime('%Y-%m-%d') if ledger.deadline else '',
        'ml_category': ledger.ml_category,
    } for ledger in results]

    return JsonResponse({
        'code': 0,
        'data': {
            'total': paginator.count,
            'page': page,
            'page_size': page_size,
            'results': data
        }
    })


@login_required
def export_pdf_report(request):
    """
    导出统计报告为 PDF
    生成包含图表的完整报告文档
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak
        from reportlab.lib.units import cm
        
        queryset = Ledger.objects.filter(is_deleted=False)
        engine = StatisticsEngine()
        engine.load_from_queryset(queryset)
        report = engine.generate_full_report()
        
        # 生成图表
        chart_files = ReportGenerator.generate_matplotlib_figures(report)
        
        # 生成 PDF
        response = HttpResponse(content_type='application/pdf')
        filename = f"台账统计分析报告_{timezone.now().strftime('%Y%m%d')}.pdf"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        doc = SimpleDocTemplate(
            response,
            pagesize=A4,
            rightMargin=2*cm,
            leftMargin=2*cm,
            topMargin=2*cm,
            bottomMargin=2*cm
        )
        
        styles = getSampleStyleSheet()
        story = []
        
        # 标题
        story.append(Paragraph('企业台账统计分析报告', styles['Title']))
        story.append(Spacer(1, 0.5*cm))
        story.append(Paragraph(f'生成时间：{timezone.now().strftime("%Y-%m-%d %H:%M:%S")}', styles['Normal']))
        story.append(Spacer(1, 1*cm))
        
        # 概览
        if 'overview' in report:
            overview = report['overview']
            story.append(Paragraph('一、数据概览', styles['Heading1']))
            story.append(Paragraph(f'台账总数：{overview["total"]} 条', styles['Normal']))
            
            if 'by_status' in overview:
                story.append(Paragraph('<br/>', styles['Normal']))
                story.append(Paragraph('办理状态分布：', styles['Heading2']))
                status_map = {'pending': '待办', 'processing': '办理中', 'completed': '已完成', 'overdue': '超期'}
                for k, v in overview['by_status'].items():
                    story.append(Paragraph(f'  - {status_map.get(k, k)}：{v} 条', styles['Normal']))
        
        # 图表
        if chart_files:
            story.append(PageBreak())
            story.append(Paragraph('二、数据图表', styles['Heading1']))
            for chart_file in chart_files:
                try:
                    img = Image(chart_file, width=14*cm, height=10*cm)
                    story.append(img)
                    story.append(Spacer(1, 0.5*cm))
                except:
                    pass
        
        doc.build(story)
        return response
        
    except ImportError:
        return JsonResponse({'code': 1, 'msg': 'PDF生成库未安装，请安装 reportlab'})
    except Exception as e:
        logger.error(f"PDF导出失败: {e}")
        return JsonResponse({'code': 1, 'msg': f'导出失败: {str(e)}'})
