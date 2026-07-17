"""
台账管理模块 - 权限装饰器
定义管理员/普通员工的权限边界
"""
from functools import wraps
from django.http import JsonResponse


def admin_required(view_func):
    """
    管理员权限装饰器
    仅允许系统管理员（is_superuser=True）访问
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'code': 401, 'msg': '请先登录'})
        if not request.user.is_superuser:
            return JsonResponse({'code': 403, 'msg': '此操作需要管理员权限'})
        return view_func(request, *args, **kwargs)
    return wrapper


def role_required(required_role):
    """
    角色权限装饰器工厂
    根据角色名称限制访问权限
    
    用法:
        @role_required('admin')  # 仅管理员
        @role_required('staff')  # 仅普通员工
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return JsonResponse({'code': 401, 'msg': '请先登录'})
            
            # 超级用户拥有所有权限
            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)
            
            # 检查用户profile中的角色
            from django.contrib.auth.models import User
            
            # 管理员角色：is_staff=True
            if required_role == 'admin' and not request.user.is_staff:
                return JsonResponse({'code': 403, 'msg': '此操作需要系统管理员权限'})
            
            # 员工角色默认允许访问
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def audit_log(action_code):
    """
    操作审计日志装饰器
    自动记录用户的操作行为到系统日志
    
    用法:
        @audit_log('LEDGER_CREATE')
        def ledger_create(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            from system.models import OperationLog
            
            result = view_func(request, *args, **kwargs)
            
            # 只记录写操作
            if request.method in ['POST', 'PUT', 'DELETE', 'PATCH']:
                try:
                    # 获取返回结果
                    if hasattr(result, 'content'):
                        import json
                        content = json.loads(result.content)
                        success = content.get('code', 1) == 0
                    else:
                        success = True
                    
                    # 记录日志
                    OperationLog.objects.create(
                        user=request.user if request.user.is_authenticated else None,
                        action=action_code,
                        resource='ledger',
                        description=f'{action_code} 操作',
                        ip_address=get_client_ip(request),
                        success=success,
                        request_method=request.method,
                        request_path=request.path,
                    )
                except Exception:
                    pass  # 日志记录失败不影响主业务
            return result
        return wrapper
    return decorator
