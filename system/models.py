"""
系统管理模块 - 数据模型
定义操作日志、备份记录、用户配置等系统级数据表
"""
from django.db import models
from django.contrib.auth.models import User


class OperationLog(models.Model):
    """
    操作日志表
    
    记录所有用户操作行为，包含：
    - 操作人、操作内容、操作时间、IP地址
    - 模型调用记录
    - 日志禁止篡改与删除（仅管理员可查看）
    """
    ACTION_TYPE_CHOICES = [
        # 台账操作
        ('LEDGER_CREATE', '新建台账'),
        ('LEDGER_UPDATE', '修改台账'),
        ('LEDGER_DELETE', '删除台账'),
        ('LEDGER_ARCHIVE', '归档台账'),
        ('LEDGER_UNARCHIVE', '取消归档'),
        ('LEDGER_IMPORT', '导入台账'),
        ('LEDGER_EXPORT', '导出台账'),
        ('LEDGER_CELL_EDIT', '单元格编辑'),
        
        # ML操作
        ('ML_TRAIN_START', '开始模型训练'),
        ('ML_TRAIN_COMPLETE', '模型训练完成'),
        ('ML_TRAIN_FAILED', '模型训练失败'),
        ('ML_PREDICT', '模型预测'),
        ('ML_MODEL_DELETE', '删除模型'),
        
        # 系统操作
        ('SYS_LOGIN', '用户登录'),
        ('SYS_LOGOUT', '用户登出'),
        ('SYS_BACKUP', '数据库备份'),
        ('SYS_RESTORE', '数据恢复'),
        ('SYS_CONFIG', '系统配置'),
    ]

    # 日志状态
    SUCCESS_CHOICES = [
        (True, '成功'),
        (False, '失败'),
    ]

    user = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='操作用户',
        related_name='operation_logs'
    )
    
    # 操作信息
    action = models.CharField('操作类型', max_length=50, choices=ACTION_TYPE_CHOICES, db_index=True)
    resource = models.CharField('资源类型', max_length=50, default='ledger')
    resource_id = models.BigIntegerField('资源ID', null=True, blank=True)
    description = models.CharField('操作描述', max_length=500, blank=True, default='')
    
    # 状态
    success = models.BooleanField('是否成功', default=True, choices=SUCCESS_CHOICES)
    
    # 请求信息
    request_method = models.CharField('请求方法', max_length=10, blank=True, default='')
    request_path = models.CharField('请求路径', max_length=500, blank=True, default='')
    request_data = models.JSONField('请求数据', default=dict, blank=True)
    
    # 响应信息
    response_code = models.CharField('响应码', max_length=20, blank=True, default='')
    error_message = models.TextField('错误信息', blank=True, default='')
    
    # 环境信息
    ip_address = models.GenericIPAddressField('IP地址', null=True, blank=True)
    user_agent = models.CharField('User-Agent', max_length=500, blank=True, default='')
    
    # 时间戳
    timestamp = models.DateTimeField('操作时间', auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'system_operation_log'
        verbose_name = '操作日志'
        verbose_name_plural = '操作日志'
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['user', 'timestamp']),
            models.Index(fields=['action', 'timestamp']),
            models.Index(fields=['resource', 'resource_id']),
        ]
        # 禁止Django自动管理此表（防止级联删除等问题）
        managed = True

    def __str__(self):
        return f"{self.user} - {self.action} - {self.timestamp.strftime('%Y-%m-%d %H:%M')}"


class BackupLog(models.Model):
    """
    备份记录表
    
    记录数据库备份的操作历史，包含：
    - 备份时间、备份大小、备份文件路径
    - 手动备份 / 自动备份
    - 备份状态
    """
    BACKUP_TYPE_CHOICES = [
        ('manual', '手动备份'),
        ('auto_daily', '每日自动'),
        ('auto_weekly', '每周自动'),
        ('auto_monthly', '每月自动'),
    ]

    STATUS_CHOICES = [
        ('success', '成功'),
        ('failed', '失败'),
        ('in_progress', '进行中'),
    ]

    backup_type = models.CharField(
        '备份类型', max_length=20,
        choices=BACKUP_TYPE_CHOICES, default='manual'
    )
    file_name = models.CharField('文件名', max_length=255)
    file_path = models.CharField('文件路径', max_length=500)
    file_size = models.BigIntegerField('文件大小(字节)', default=0)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='success')
    
    # 压缩信息
    is_compressed = models.BooleanField('是否压缩', default=True)
    compression_ratio = models.FloatField('压缩率', default=0.0)
    
    # 记录信息
    db_name = models.CharField('数据库名', max_length=100, default='enterprise_ledger')
    table_count = models.IntegerField('表数量', default=0)
    
    # 错误信息
    error_message = models.TextField('错误信息', blank=True, default='')
    
    # 操作用户
    operated_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='操作人'
    )
    created_at = models.DateTimeField('备份时间', auto_now_add=True)
    
    # 备注
    note = models.TextField('备注', blank=True, default='')

    class Meta:
        db_table = 'system_backup_log'
        verbose_name = '备份记录'
        verbose_name_plural = '备份记录'
        ordering = ['-created_at']

    def __str__(self):
        size_mb = self.file_size / (1024 * 1024) if self.file_size else 0
        return f"{self.backup_type} - {self.file_name} ({size_mb:.2f}MB)"

    @property
    def file_size_mb(self):
        return round(self.file_size / (1024 * 1024), 2) if self.file_size else 0


class BackupConfig(models.Model):
    """
    备份配置表
    
    配置定时自动备份策略
    """
    FREQUENCY_CHOICES = [
        ('daily', '每日'),
        ('weekly', '每周'),
        ('monthly', '每月'),
    ]

    enabled = models.BooleanField('启用定时备份', default=False)
    frequency = models.CharField(
        '备份频率', max_length=20,
        choices=FREQUENCY_CHOICES, default='daily'
    )
    keep_days = models.IntegerField('保留天数', default=30)
    last_run = models.DateTimeField('上次运行', null=True, blank=True)
    next_run = models.DateTimeField('下次运行', null=True, blank=True)
    
    backup_time = models.TimeField('备份时间', default='02:00')  # 默认凌晨2点
    backup_day = models.IntegerField('备份日(周/月)', default=1)  # 每周几/每月几号
    
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'system_backup_config'
        verbose_name = '备份配置'
        verbose_name_plural = '备份配置'

    def get_next_run(self):
        """计算下次备份时间"""
        from datetime import datetime, timedelta
        import croniter
        
        if not self.enabled:
            return None
        
        now = datetime.now()
        
        if self.frequency == 'daily':
            next_time = now.replace(
                hour=self.backup_time.hour,
                minute=self.backup_time.minute,
                second=0
            )
            if next_time <= now:
                next_time += timedelta(days=1)
        else:
            next_time = now + timedelta(days=1)
        
        return next_time


class SystemConfig(models.Model):
    """
    系统配置表
    
    存储系统级配置参数
    """
    CONFIG_TYPE_CHOICES = [
        ('string', '字符串'),
        ('integer', '整数'),
        ('float', '浮点数'),
        ('boolean', '布尔'),
        ('json', 'JSON对象'),
    ]

    key = models.CharField('配置键', max_length=100, unique=True)
    value = models.TextField('配置值', blank=True, default='')
    value_type = models.CharField(
        '值类型', max_length=20,
        choices=CONFIG_TYPE_CHOICES, default='string'
    )
    description = models.CharField('说明', max_length=500, blank=True, default='')
    
    # 分组
    group = models.CharField('配置分组', max_length=50, default='general')
    
    # 状态
    is_public = models.BooleanField('是否公开', default=False)  # 公开的配置前端可读
    is_system = models.BooleanField('系统级', default=False)   # 系统级不可删除
    
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'system_config'
        verbose_name = '系统配置'
        verbose_name_plural = '系统配置'

    def __str__(self):
        return f"{self.key}: {self.value[:50]}"
