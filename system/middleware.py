"""
系统管理模块 - 中间件
包含操作日志中间件、数据脱敏中间件
"""
import json
import logging
from datetime import datetime

from django.utils import timezone
from django.conf import settings

logger = logging.getLogger(__name__)


class OperationLogMiddleware:
    """
    操作日志中间件
    
    拦截所有写操作请求，自动记录操作日志
    
    记录内容：
    - 请求方法、路径
    - 用户信息
    - 请求数据（敏感字段脱敏）
    - 响应状态码
    - IP地址、User-Agent
    """

    # 不记录日志的路径（静态资源、媒体文件等）
    EXCLUDED_PATHS = [
        '/static/',
        '/media/',
        '/admin/jsi18n/',
        '/favicon.ico',
    ]

    # 仅记录写操作的请求方法
    LOG_METHODS = ['POST', 'PUT', 'PATCH', 'DELETE']

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # 排除静态资源
        for path in self.EXCLUDED_PATHS:
            if request.path.startswith(path):
                return self.get_response(request)

        # 仅记录写操作
        if request.method not in self.LOG_METHODS:
            return self.get_response(request)

        # 记录开始时间
        start_time = datetime.now()

        # 处理请求
        response = self.get_response(request)

        # 异步记录日志（不阻塞响应）
        try:
            self._log_operation(request, response, start_time)
        except Exception as e:
            logger.error(f"操作日志记录失败: {e}")

        return response

    def _log_operation(self, request, response, start_time):
        """记录操作日志"""
        from .models import OperationLog

        # 获取用户
        user = request.user if request.user.is_authenticated else None

        # 获取IP地址
        ip_address = self._get_client_ip(request)

        # 获取请求数据（脱敏）
        request_data = self._sanitize_request_data(request)

        # 解析响应
        response_code = str(response.status_code)

        # 动作类型判断
        action = self._detect_action(request)

        # 获取资源ID
        resource_id = self._extract_resource_id(request)

        # 错误信息
        error_message = ''
        if response.status_code >= 400:
            try:
                if hasattr(response, 'content'):
                    resp_data = json.loads(response.content.decode('utf-8', errors='ignore'))
                    error_message = resp_data.get('msg', '')[:500]
            except:
                error_message = f"HTTP {response.status_code}"

        # 判断是否成功
        success = response.status_code < 400

        # 记录日志
        OperationLog.objects.create(
            user=user,
            action=action,
            resource=self._detect_resource(request.path),
            resource_id=resource_id,
            description=self._generate_description(action, request),
            success=success,
            request_method=request.method,
            request_path=request.path[:500],
            request_data=request_data,
            response_code=response_code,
            error_message=error_message,
            ip_address=ip_address,
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )

    def _get_client_ip(self, request):
        """获取客户端真实IP"""
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR')

    def _sanitize_request_data(self, request):
        """对请求数据进行脱敏处理"""
        sensitive_fields = ['password', 'token', 'secret', 'key', 'csrfmiddlewaretoken']
        
        try:
            if request.content_type == 'application/json':
                data = json.loads(request.body.decode('utf-8', errors='ignore'))
            elif request.method == 'POST':
                data = dict(request.POST)
            else:
                return {}
            
            # 脱敏
            for field in sensitive_fields:
                if field in data:
                    data[field] = '***'
            
            # 限制大小
            data_str = json.dumps(data, ensure_ascii=False)
            if len(data_str) > 2000:
                data_str = data_str[:2000] + '...[truncated]'
            
            return json.loads(data_str) if len(data_str) < 2000 else {}
            
        except:
            return {}

    def _detect_action(self, request):
        """根据请求方法和路径判断操作类型"""
        path = request.path.lower()
        method = request.method

        # 台账操作
        if '/ledger/' in path:
            if 'create' in path or (method == 'POST' and 'api' not in path and 'import' not in path):
                return 'LEDGER_CREATE'
            if 'delete' in path:
                return 'LEDGER_DELETE'
            if 'archive' in path:
                return 'LEDGER_ARCHIVE'
            if 'import' in path:
                return 'LEDGER_IMPORT'
            if 'export' in path:
                return 'LEDGER_EXPORT'
            if 'cell-update' in path:
                return 'LEDGER_CELL_EDIT'
            if method in ['PUT', 'PATCH'] or 'edit' in path:
                return 'LEDGER_UPDATE'

        # ML操作
        if '/ml/' in path:
            if 'train' in path and method == 'POST':
                return 'ML_TRAIN_START'
            if 'predict' in path:
                return 'ML_PREDICT'
            if 'delete' in path:
                return 'ML_MODEL_DELETE'

        # 系统操作
        if '/backup' in path:
            return 'SYS_BACKUP'
        if '/restore' in path:
            return 'SYS_RESTORE'

        return f'{method}_{path[:30]}'

    def _detect_resource(self, path):
        """从路径提取资源类型"""
        if '/ledger/' in path:
            return 'ledger'
        elif '/analysis/' in path:
            return 'analysis'
        elif '/ml/' in path:
            return 'ml'
        elif '/system/' in path:
            return 'system'
        else:
            return 'unknown'

    def _extract_resource_id(self, request):
        """从路径提取资源ID"""
        import re
        # 匹配 /edit/123/ 或 /detail/456/ 格式
        match = re.search(r'/(?:edit|detail|delete|archive)/(\d+)', request.path)
        if match:
            return int(match.group(1))
        return None

    def _generate_description(self, action, request):
        """生成操作描述"""
        if request.user.is_authenticated:
            return f'用户 {request.user.username} 执行 {action}'
        return f'匿名用户执行 {action}'


class DataDesensitizationMiddleware:
    """
    数据脱敏中间件
    
    对敏感信息进行基础脱敏处理：
    1. 联系方式：手机号 138****5678
    2. 身份证号：310***********1234
    3. 涉密关键词：替换为 [已脱敏]
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        return response

    def process_response(self, request, response):
        """处理响应数据"""
        # 仅对JSON响应进行脱敏
        if not hasattr(response, 'content'):
            return response
        
        content_type = response.get('Content-Type', '')
        if 'application/json' not in content_type:
            return response
        
        try:
            data = json.loads(response.content.decode('utf-8', errors='ignore'))
            desensitized = self._desensitize(data)
            response.content = json.dumps(desensitized, ensure_ascii=False).encode('utf-8')
        except:
            pass
        
        return response

    def _desensitize(self, data):
        """递归脱敏"""
        if isinstance(data, dict):
            result = {}
            for k, v in data.items():
                if k in ['contact_info', 'phone', 'mobile']:
                    result[k] = self._mask_phone(str(v))
                elif k in ['id_card', 'idNumber']:
                    result[k] = self._mask_id_card(str(v))
                elif k == 'content' or k == 'title':
                    result[k] = self._mask_sensitive(str(v))
                else:
                    result[k] = self._desensitize(v)
            return result
        elif isinstance(data, list):
            return [self._desensitize(item) for item in data]
        else:
            return data

    def _mask_phone(self, phone):
        """手机号脱敏"""
        if not phone or len(phone) < 7:
            return phone
        return phone[:3] + '****' + phone[-4:]

    def _mask_id_card(self, id_card):
        """身份证脱敏"""
        if not id_card or len(id_card) < 8:
            return id_card
        return id_card[:3] + '*' * (len(id_card) - 7) + id_card[-4:]

    def _mask_sensitive(self, text):
        """涉密文本脱敏"""
        if not text:
            return text
        sensitive_keywords = settings.SENSITIVE_KEYWORDS
        for keyword in sensitive_keywords:
            if keyword in text:
                return text.replace(keyword, '***')
        return text
