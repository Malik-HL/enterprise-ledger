"""
台账管理模块 - 数据模型
定义台账主表、分类归档表等核心数据结构
"""
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class Category(models.Model):
    """
    分类归档表
    用于对台账进行分类管理和归档标记
    """
    name = models.CharField('分类名称', max_length=100, unique=True)
    code = models.CharField('分类编码', max_length=50, unique=True)
    description = models.TextField('分类说明', blank=True, default='')
    parent = models.ForeignKey(
        'self', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='children',
        verbose_name='上级分类'
    )
    is_active = models.BooleanField('是否启用', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ledger_category'
        verbose_name = '分类'
        verbose_name_plural = '分类管理'
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.name}"


class Ledger(models.Model):
    """
    台账主表
    存储所有台账记录的核心数据表
    
    字段设计说明：
    - 使用软删除(is_deleted)保留数据，防止误删
    - ml_category/ml_confidence 存储机器学习预测结果
    - risk_level 用于风险标识（0正常/1提醒/2警告/3高危）
    """
    LEDGER_TYPE_CHOICES = [
        ('document', '公文'),
        ('supervision', '督查'),
        ('meeting', '会议'),
        ('project', '项目'),
        ('asset', '资产'),
    ]

    STATUS_CHOICES = [
        ('pending', '待办'),
        ('processing', '办理中'),
        ('completed', '已完成'),
        ('overdue', '超期'),
    ]

    RISK_LEVEL_CHOICES = [
        (0, '正常'),
        (1, '提醒'),
        (2, '警告'),
        (3, '高危'),
    ]

    PRIORITY_CHOICES = [
        (1, '紧急'),
        (2, '重要'),
        (3, '一般'),
        (4, '较低'),
        (5, '最低'),
    ]

    # ---------- 基础字段 ----------
    title = models.CharField('台账标题', max_length=200)
    content = models.TextField('台账内容', blank=True, default='')

    # ---------- 分类与归属 ----------
    ledger_type = models.CharField(
        '台账类型', max_length=20,
        choices=LEDGER_TYPE_CHOICES, default='document'
    )
    category = models.ForeignKey(
        Category, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name='分类',
        related_name='ledgers'
    )
    dept = models.CharField('所属部门', max_length=100, db_index=True)

    # ---------- 状态与优先级 ----------
    status = models.CharField(
        '办理状态', max_length=20,
        choices=STATUS_CHOICES, default='pending'
    )
    priority = models.IntegerField(
        '优先级', choices=PRIORITY_CHOICES, default=3
    )

    # ---------- 人员信息 ----------
    handler = models.CharField('负责人', max_length=100, db_index=True)
    contact_info = models.CharField('联系方式', max_length=100, blank=True, default='')
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='创建人', related_name='created_ledgers'
    )

    # ---------- 文档信息 ----------
    doc_number = models.CharField('文号', max_length=100, blank=True, default='', db_index=True)
    doc_date = models.DateField('文件日期', null=True, blank=True)

    # ---------- 时间节点 ----------
    create_time = models.DateTimeField('创建时间', default=timezone.now, db_index=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)
    deadline = models.DateField('截止日期', null=True, blank=True)
    complete_time = models.DateTimeField('完成时间', null=True, blank=True)

    # ---------- 归档与删除 ----------
    is_archived = models.BooleanField('已归档', default=False, db_index=True)
    archive_time = models.DateTimeField('归档时间', null=True, blank=True)
    is_deleted = models.BooleanField('已删除', default=False, db_index=True)
    delete_time = models.DateTimeField('删除时间', null=True, blank=True)

    # ---------- 机器学习预测字段 ----------
    ml_category = models.CharField('ML预测分类', max_length=50, blank=True, default='')
    ml_confidence = models.FloatField('预测置信度', default=0.0)
    ml_risk_level = models.IntegerField('ML预测风险', default=0)
    ml_priority = models.IntegerField('ML预测优先级', default=3)

    # ---------- 风险标识 ----------
    risk_level = models.IntegerField(
        '风险等级', choices=RISK_LEVEL_CHOICES, default=0, db_index=True
    )

    # ---------- 扩展字段 ----------
    remark = models.TextField('备注', blank=True, default='')
    attachment_count = models.IntegerField('附件数量', default=0)

    class Meta:
        db_table = 'ledger_ledger'
        verbose_name = '台账'
        verbose_name_plural = '台账管理'
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['ledger_type', 'status']),
            models.Index(fields=['dept', 'status']),
            models.Index(fields=['create_time', 'status']),
            models.Index(fields=['is_archived', 'is_deleted']),
        ]

    def __str__(self):
        return f"[{self.get_ledger_type_display()}] {self.title}"

    def soft_delete(self):
        """软删除台账"""
        self.is_deleted = True
        self.delete_time = timezone.now()
        self.save(update_fields=['is_deleted', 'delete_time'])

    def archive(self):
        """归档台账"""
        self.is_archived = True
        self.archive_time = timezone.now()
        self.save(update_fields=['is_archived', 'archive_time'])

    def check_overdue(self):
        """检查是否超期"""
        if self.deadline and self.status not in ['completed', 'overdue']:
            if timezone.now().date() > self.deadline:
                self.status = 'overdue'
                self.risk_level = max(self.risk_level, 2)
                self.save(update_fields=['status', 'risk_level'])
                return True
        return False

    def get_status_color(self):
        """状态颜色标识（前端CSS类名）"""
        color_map = {
            'pending': 'badge-secondary',
            'processing': 'badge-primary',
            'completed': 'badge-success',
            'overdue': 'badge-danger',
        }
        return color_map.get(self.status, 'badge-secondary')

    def get_risk_color(self):
        """风险等级颜色"""
        color_map = {0: 'badge-success', 1: 'badge-info', 2: 'badge-warning', 3: 'badge-danger'}
        return color_map.get(self.risk_level, 'badge-secondary')

    @property
    def status_display(self):
        """状态中文名（供模板直接使用）"""
        return self.get_status_display()

    @property
    def overdue_days(self):
        """超期天数：未完成且 deadline < 今天则返回天数，否则 0"""
        if not self.deadline or self.status in ('completed', 'overdue'):
            return 0
        today = timezone.now().date()
        if today > self.deadline:
            return (today - self.deadline).days
        return 0


class LedgerAttachment(models.Model):
    """
    台账附件表
    存储台账关联的附件文件信息
    """
    ledger = models.ForeignKey(
        Ledger, on_delete=models.CASCADE,
        related_name='attachments', verbose_name='所属台账'
    )
    file_name = models.CharField('文件名称', max_length=255)
    file_path = models.CharField('文件路径', max_length=500)
    file_size = models.IntegerField('文件大小(字节)', default=0)
    file_type = models.CharField('文件类型', max_length=50, blank=True, default='')
    uploaded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='上传人'
    )
    uploaded_at = models.DateTimeField('上传时间', auto_now_add=True)

    class Meta:
        db_table = 'ledger_attachment'
        verbose_name = '台账附件'
        verbose_name_plural = '台账附件'
        ordering = ['-uploaded_at']

    def __str__(self):
        return self.file_name

    @property
    def file_url(self):
        """返回可直接访问的 URL"""
        from django.conf import settings
        return settings.MEDIA_URL + self.file_path


class LedgerImportHistory(models.Model):
    """
    导入历史记录表
    记录每次批量导入台账的操作历史
    """
    IMPORT_STATUS_CHOICES = [
        ('pending', '等待中'),
        ('processing', '导入中'),
        ('success', '成功'),
        ('partial', '部分成功'),
        ('failed', '失败'),
    ]

    file_name = models.CharField('文件名', max_length=255)
    file_path = models.CharField('文件路径', max_length=500)
    total_rows = models.IntegerField('总行数', default=0)
    success_rows = models.IntegerField('成功行数', default=0)
    failed_rows = models.IntegerField('失败行数', default=0)
    error_detail = models.TextField('错误详情', blank=True, default='')
    status = models.CharField(
        '导入状态', max_length=20,
        choices=IMPORT_STATUS_CHOICES, default='pending'
    )
    imported_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='导入人'
    )
    imported_at = models.DateTimeField('导入时间', auto_now_add=True)

    class Meta:
        db_table = 'ledger_import_history'
        verbose_name = '导入历史'
        verbose_name_plural = '导入历史'
        ordering = ['-imported_at']

    def __str__(self):
        return f"{self.file_name} ({self.imported_at.strftime('%Y-%m-%d %H:%M')})"


class CleaningHistory(models.Model):
    """
    数据清洗历史记录表
    记录每次数据清洗任务的操作历史、检测结果、执行人
    """
    OPERATION_CHOICES = [
        ('deduplicate', '去重清洗'),
        ('format', '格式规范'),
        ('anomaly', '异常检测'),
        ('all', '全部清洗'),
    ]
    STATUS_CHOICES = [
        ('success', '成功'),
        ('partial', '部分成功'),
        ('failed', '失败'),
    ]

    operation = models.CharField(
        '操作类型', max_length=20, choices=OPERATION_CHOICES
    )
    processed_count = models.IntegerField('处理记录数', default=0)
    problem_count = models.IntegerField('问题记录数', default=0)
    fixed_count = models.IntegerField('已修复数', default=0)
    duplicates_removed = models.IntegerField('重复记录删除数', default=0)
    nulls_filled_total = models.IntegerField('填充字段总数', default=0)
    anomaly_detail = models.TextField(
        '异常详情', blank=True, default='',
        help_text='JSON 格式：[{type, count, severity, description}, ...]'
    )
    status = models.CharField(
        '状态', max_length=20, choices=STATUS_CHOICES, default='success'
    )
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='操作人'
    )
    clean_time = models.DateTimeField('清洗时间', auto_now_add=True)

    class Meta:
        db_table = 'cleaning_history'
        verbose_name = '清洗历史'
        verbose_name_plural = '清洗历史'
        ordering = ['-clean_time']

    def __str__(self):
        return f"{self.get_operation_display()} ({self.clean_time.strftime('%Y-%m-%d %H:%M')})"
