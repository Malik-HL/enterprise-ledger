"""
系统管理模块 - 视图逻辑
提供操作日志、备份管理、用户管理等页面和接口
"""
import os
import logging
from datetime import datetime, timedelta

from django.shortcuts import render
from django.http import JsonResponse, FileResponse, HttpResponse
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.conf import settings

from .models import OperationLog, BackupLog, BackupConfig
from utils.backup import backup_mysql_database, list_backup_files, restore_mysql_database

logger = logging.getLogger(__name__)


@login_required
def system_index(request):
    """系统管理首页"""
    context = {
        'page_title': '系统管理',
    }
    return render(request, 'system/index.html', context)


# ========== 操作日志 ==========

@login_required
def operation_log_list(request):
    """操作日志列表"""
    # 普通员工只能查看自己的日志
    queryset = OperationLog.objects.select_related('user').order_by('-timestamp')
    
    if not request.user.is_superuser:
        queryset = queryset.filter(user=request.user)
    
    # 筛选条件
    action = request.GET.get('action')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    keyword = request.GET.get('keyword')
    
    if action:
        queryset = queryset.filter(action=action)
    if date_from:
        queryset = queryset.filter(timestamp__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(timestamp__date__lte=date_to)
    if keyword:
        queryset = queryset.filter(
            Q(description__icontains=keyword) |
            Q(user__username__icontains=keyword)
        )
    
    # 分页
    paginator = Paginator(queryset, 30)
    page = request.GET.get('page', 1)
    try:
        logs = paginator.page(page)
    except:
        logs = paginator.page(1)
    
    # 统计
    today_logs = queryset.filter(
        timestamp__date=timezone.now().date()
    ).count()
    total_count = queryset.count()
    
    context = {
        'logs': logs,
        'page_title': '操作日志',
        'total_count': total_count,
        'today_count': today_logs,
    }
    return render(request, 'system/log_list.html', context)


@login_required
def operation_log_detail(request, pk):
    """日志详情"""
    log = OperationLog.objects.select_related('user').get(pk=pk)
    
    # 普通员工只能查看自己的日志
    if not request.user.is_superuser and log.user != request.user:
        return JsonResponse({'code': 1, 'msg': '无权限查看此日志'})
    
    context = {
        'log': log,
        'page_title': '日志详情',
    }
    return render(request, 'system/log_detail.html', context)


# ========== 备份管理 ==========

@login_required
def backup_list(request):
    """备份记录列表"""
    queryset = BackupLog.objects.select_related('operated_by').order_by('-created_at')

    # 统计
    total_backups = queryset.count()
    success_backups = queryset.filter(status='success').count()
    failed_backups = queryset.filter(status='failed').count()
    total_size = queryset.filter(status='success').aggregate(
        total=Sum('file_size')
    )['total'] or 0

    # 备份配置
    config = BackupConfig.objects.first()
    if not config:
        config = BackupConfig.objects.create()

    # 模板使用 backup_stats 字典访问，按需取值
    backup_stats = {
        'total': total_backups,
        'success': success_backups,
        'failed': failed_backups,
        'total_size': f'{total_size / (1024 * 1024):.2f} MB' if total_size else '0 MB',
    }

    context = {
        'backups': queryset[:50],
        'page_title': '数据备份管理',
        'backup_stats': backup_stats,
        'total_backups': total_backups,
        'success_backups': success_backups,
        'total_size_mb': round(total_size / (1024 * 1024), 2),
        'config': config,
    }
    return render(request, 'system/backup.html', context)


@login_required
def backup_create(request):
    """手动备份数据库"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    try:
        # 获取数据库配置
        db_config = settings.DATABASES['default']
        
        # 执行备份
        result = backup_mysql_database(
            db_name=db_config['NAME'],
            db_user=db_config['USER'],
            db_password=db_config['PASSWORD'],
            db_host=db_config.get('HOST', '127.0.0.1'),
            db_port=str(db_config.get('PORT', '3306')),
            backup_dir=settings.BACKUP_FILE_PATH,
        )
        
        if result['success']:
            # 记录备份日志
            BackupLog.objects.create(
                backup_type='manual',
                file_name=result['filename'],
                file_path=result['file_path'],
                file_size=result['file_size'],
                status='success',
                operated_by=request.user,
            )
            
            logger.info(f"数据库备份成功: {result['file_path']}")
            return JsonResponse({
                'code': 0,
                'msg': f"备份成功，文件大小: {result['file_size'] / (1024*1024):.2f} MB",
                'data': {
                    'file_name': result['filename'],
                    'file_size': result['file_size'],
                }
            })
        else:
            BackupLog.objects.create(
                backup_type='manual',
                status='failed',
                error_message=result['msg'],
                operated_by=request.user,
            )
            return JsonResponse({'code': 1, 'msg': result['msg']})
        
    except Exception as e:
        logger.error(f"备份失败: {e}")
        return JsonResponse({'code': 1, 'msg': f'备份失败: {str(e)}'})


@login_required
def backup_download(request, pk):
    """下载备份文件"""
    try:
        backup = BackupLog.objects.get(pk=pk)
        
        if not os.path.exists(backup.file_path):
            return JsonResponse({'code': 1, 'msg': '备份文件不存在'})
        
        response = FileResponse(
            open(backup.file_path, 'rb'),
            as_attachment=True,
            filename=backup.file_name
        )
        return response
        
    except BackupLog.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '备份记录不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'下载失败: {str(e)}'})


@login_required
def backup_delete(request, pk):
    """删除备份"""
    if not request.user.is_superuser:
        return JsonResponse({'code': 1, 'msg': '仅管理员可删除备份'})
    
    try:
        backup = BackupLog.objects.get(pk=pk)
        
        # 删除文件
        if os.path.exists(backup.file_path):
            os.remove(backup.file_path)
        
        backup.delete()
        return JsonResponse({'code': 0, 'msg': '备份已删除'})
        
    except BackupLog.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '备份记录不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


@login_required
def backup_config_update(request):
    """更新备份配置"""
    if not request.user.is_superuser:
        return JsonResponse({'code': 1, 'msg': '仅管理员可修改备份配置'})
    
    try:
        config = BackupConfig.objects.first()
        if not config:
            config = BackupConfig()
        
        config.enabled = request.POST.get('enabled') == 'true'
        config.frequency = request.POST.get('frequency', 'daily')
        config.keep_days = int(request.POST.get('keep_days', 30))
        
        # 解析备份时间
        backup_time_str = request.POST.get('backup_time', '02:00')
        hour, minute = map(int, backup_time_str.split(':'))
        from datetime import time as dtime
        config.backup_time = dtime(hour, minute)
        
        config.save()
        
        return JsonResponse({'code': 0, 'msg': '备份配置已更新'})
        
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'配置更新失败: {str(e)}'})


# ========== 用户管理 API ==========

@login_required
def user_create(request):
    """创建用户"""
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '仅管理员可操作'})
    
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '仅支持POST请求'})
    
    from django.contrib.auth.models import User
    
    username = request.POST.get('username', '').strip()
    password = request.POST.get('password', '')
    email = request.POST.get('email', '').strip()
    full_name = request.POST.get('full_name', '').strip()
    is_staff = request.POST.get('is_staff') == 'on'
    is_active = request.POST.get('is_active') == 'on'
    
    if not username:
        return JsonResponse({'success': False, 'message': '用户名不能为空'})
    if not password or len(password) < 8:
        return JsonResponse({'success': False, 'message': '密码长度至少8位'})
    if User.objects.filter(username=username).exists():
        return JsonResponse({'success': False, 'message': '用户名已存在'})
    
    try:
        user = User.objects.create_user(
            username=username,
            password=password,
            email=email or '',
            is_staff=is_staff,
            is_active=is_active
        )
        if full_name:
            parts = full_name.split(' ', 1)
            user.first_name = parts[0]
            user.last_name = parts[1] if len(parts) > 1 else ''
            user.save()
        
        # 记录操作日志
        OperationLog.objects.create(
            user=request.user,
            action='LEDGER_CREATE',
            description=f'创建用户: {username}',
            ip_address=request.META.get('REMOTE_ADDR', '')
        )
        
        return JsonResponse({'success': True, 'message': '用户创建成功'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': f'创建失败: {str(e)}'})


@login_required
def user_detail(request, pk):
    """用户详情（编辑用）"""
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '仅管理员可操作'})
    
    from django.contrib.auth.models import User
    
    try:
        user = User.objects.get(pk=pk)
        return JsonResponse({
            'success': True,
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'full_name': f'{user.first_name} {user.last_name}'.strip(),
                'is_staff': user.is_staff,
                'is_active': user.is_active,
            }
        })
    except User.DoesNotExist:
        return JsonResponse({'success': False, 'message': '用户不存在'})


@login_required
def user_update(request, pk):
    """更新用户"""
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '仅管理员可操作'})
    
    if request.method not in ['POST', 'PUT']:
        return JsonResponse({'success': False, 'message': '不支持的请求方法'})
    
    from django.contrib.auth.models import User
    
    try:
        user = User.objects.get(pk=pk)
        
        email = request.POST.get('email', '').strip()
        full_name = request.POST.get('full_name', '').strip()
        is_staff = request.POST.get('is_staff') == 'on'
        is_active = request.POST.get('is_active') == 'on'
        password = request.POST.get('password', '')
        
        user.email = email
        user.is_staff = is_staff
        user.is_active = is_active
        
        if full_name:
            parts = full_name.split(' ', 1)
            user.first_name = parts[0]
            user.last_name = parts[1] if len(parts) > 1 else ''
        
        if password and len(password) >= 8:
            user.set_password(password)
        
        user.save()
        
        OperationLog.objects.create(
            user=request.user,
            action='LEDGER_UPDATE',
            description=f'更新用户: {user.username}',
            ip_address=request.META.get('REMOTE_ADDR', '')
        )
        
        return JsonResponse({'success': True, 'message': '用户更新成功'})
    except User.DoesNotExist:
        return JsonResponse({'success': False, 'message': '用户不存在'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': f'更新失败: {str(e)}'})


@login_required
def user_delete(request, pk):
    """删除用户"""
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '仅管理员可操作'})
    
    if request.method not in ['POST', 'DELETE']:
        return JsonResponse({'success': False, 'message': '不支持的请求方法'})
    
    from django.contrib.auth.models import User
    
    try:
        user = User.objects.get(pk=pk)
        
        if user.is_superuser:
            return JsonResponse({'success': False, 'message': '不能删除超级管理员'})
        
        username = user.username
        user.delete()
        
        OperationLog.objects.create(
            user=request.user,
            action='LEDGER_DELETE',
            description=f'删除用户: {username}',
            ip_address=request.META.get('REMOTE_ADDR', '')
        )
        
        return JsonResponse({'success': True, 'message': '用户已删除'})
    except User.DoesNotExist:
        return JsonResponse({'success': False, 'message': '用户不存在'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': f'删除失败: {str(e)}'})


@login_required
def user_toggle_status(request, pk):
    """切换用户状态"""
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '仅管理员可操作'})
    
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '仅支持POST请求'})
    
    from django.contrib.auth.models import User
    
    try:
        user = User.objects.get(pk=pk)
        
        if user.is_superuser:
            return JsonResponse({'success': False, 'message': '不能停用超级管理员'})
        
        user.is_active = not user.is_active
        user.save()
        
        status = '启用' if user.is_active else '停用'
        OperationLog.objects.create(
            user=request.user,
            action='LEDGER_UPDATE',
            description=f'{status}用户: {user.username}',
            ip_address=request.META.get('REMOTE_ADDR', '')
        )
        
        return JsonResponse({'success': True, 'message': f'用户已{status}'})
    except User.DoesNotExist:
        return JsonResponse({'success': False, 'message': '用户不存在'})


@login_required
def user_list(request):
    """用户列表"""
    if not request.user.is_superuser:
        return JsonResponse({'code': 1, 'msg': '仅管理员可访问'})
    
    from django.contrib.auth.models import User
    
    users = User.objects.annotate(
        ledger_count=Count('created_ledgers'),
        log_count=Count('operation_logs')
    ).order_by('-is_superuser', '-date_joined')
    
    context = {
        'users': users,
        'page_title': '用户管理',
    }
    return render(request, 'system/user_list.html', context)


@login_required
def user_stats(request):
    """用户统计数据"""
    from django.contrib.auth.models import User
    from django.db.models import Count
    
    # 统计各操作类型
    action_stats = OperationLog.objects.values('action').annotate(
        count=Count('id')
    ).order_by('-count')[:20]
    
    # 最近7天操作趋势
    week_ago = timezone.now() - timedelta(days=7)
    daily_stats = OperationLog.objects.filter(
        timestamp__gte=week_ago
    ).extra(
        select={'date': "DATE_FORMAT(timestamp, '%%Y-%%m-%%d')"}
    ).values('date').annotate(count=Count('id')).order_by('date')
    
    return JsonResponse({
        'code': 0,
        'data': {
            'action_stats': list(action_stats),
            'daily_stats': list(daily_stats),
        }
    })


# ========== 系统信息 ==========

@login_required
def system_info(request):
    """系统信息页面"""
    if not request.user.is_superuser:
        return JsonResponse({'code': 1, 'msg': '仅管理员可访问'})
    
    import sys
    import platform
    
    info = {
        'platform': platform.platform(),
        'python_version': sys.version,
        'django_version': '4.x',
        'server_time': timezone.now().isoformat(),
    }
    
    return JsonResponse({'code': 0, 'data': info})
