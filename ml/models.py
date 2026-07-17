"""
机器学习模块 - Django 数据模型
定义模型训练记录、模型日志、智能分类结果等数据表
"""
from django.db import models
from django.contrib.auth.models import User


class MLModel(models.Model):
    """
    机器学习模型注册表
    记录系统中所有训练好的模型版本
    """
    MODEL_TYPE_CHOICES = [
        ('naive_bayes', '朴素贝叶斯'),
        ('logistic_regression', '逻辑回归'),
        ('decision_tree', '决策树'),
        ('random_forest', '随机森林'),
        ('knn', 'K近邻'),
    ]

    PURPOSE_CHOICES = [
        ('type_classification', '台账类型分类'),
        ('risk_assessment', '风险评估'),
        ('priority_prediction', '优先级预测'),
        ('overdue_detection', '超期检测'),
    ]

    name = models.CharField('模型名称', max_length=100)
    model_type = models.CharField('模型类型', max_length=50, choices=MODEL_TYPE_CHOICES)
    purpose = models.CharField('使用目的', max_length=50, choices=PURPOSE_CHOICES)
    version = models.CharField('模型版本', max_length=20)
    description = models.TextField('模型说明', blank=True, default='')
    
    # 模型文件
    model_file = models.CharField('模型文件路径', max_length=500, blank=True, default='')
    feature_file = models.CharField('特征配置路径', max_length=500, blank=True, default='')
    
    # 性能指标
    accuracy = models.FloatField('准确率', default=0.0)
    precision = models.FloatField('精确率', default=0.0)
    recall = models.FloatField('召回率', default=0.0)
    f1_score = models.FloatField('F1分数', default=0.0)
    
    # 训练信息
    train_samples = models.IntegerField('训练样本数', default=0)
    test_samples = models.IntegerField('测试样本数', default=0)
    
    # 状态
    is_active = models.BooleanField('是否启用', default=False)
    is_default = models.BooleanField('是否默认', default=False)
    
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='创建人'
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)
    
    # 上次使用时间
    last_used = models.DateTimeField('上次使用', null=True, blank=True)

    class Meta:
        db_table = 'ml_model'
        verbose_name = '机器学习模型'
        verbose_name_plural = 'ML模型管理'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} ({self.model_type}) - v{self.version}"


class ModelTrainingRecord(models.Model):
    """
    模型训练记录表
    记录每次模型训练的配置、过程、结果
    """
    TRAINING_STATUS_CHOICES = [
        ('pending', '等待中'),
        ('running', '训练中'),
        ('completed', '已完成'),
        ('failed', '失败'),
    ]

    model = models.ForeignKey(
        MLModel, on_delete=models.CASCADE,
        related_name='training_records',
        verbose_name='所属模型'
    )
    
    # 训练配置
    config = models.JSONField('训练配置', default=dict)  # 超参数等配置
    
    # 训练结果
    status = models.CharField(
        '训练状态', max_length=20,
        choices=TRAINING_STATUS_CHOICES, default='pending'
    )
    train_accuracy = models.FloatField('训练准确率', default=0.0)
    test_accuracy = models.FloatField('测试准确率', default=0.0)
    train_precision = models.FloatField('训练精确率', default=0.0)
    test_precision = models.FloatField('测试精确率', default=0.0)
    train_recall = models.FloatField('训练召回率', default=0.0)
    test_recall = models.FloatField('测试召回率', default=0.0)
    train_f1 = models.FloatField('训练F1', default=0.0)
    test_f1 = models.FloatField('测试F1', default=0.0)
    
    # 混淆矩阵（序列化存储）
    confusion_matrix = models.JSONField('混淆矩阵', default=list)
    
    # 时间记录
    started_at = models.DateTimeField('开始时间', null=True, blank=True)
    completed_at = models.DateTimeField('完成时间', null=True, blank=True)
    duration_seconds = models.IntegerField('训练时长(秒)', default=0)
    
    # 错误信息
    error_message = models.TextField('错误信息', blank=True, default='')
    
    # 备注
    note = models.TextField('训练备注', blank=True, default='')

    class Meta:
        db_table = 'ml_training_record'
        verbose_name = '训练记录'
        verbose_name_plural = '训练记录'
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.model.name} - {self.started_at.strftime('%Y-%m-%d %H:%M') if self.started_at else 'N/A'}"


class ModelCallLog(models.Model):
    """
    模型调用日志表
    记录每次模型预测调用的详细信息
    """
    model = models.ForeignKey(
        MLModel, on_delete=models.SET_NULL,
        null=True, verbose_name='调用模型',
        related_name='call_logs'
    )
    
    # 调用信息
    input_data = models.JSONField('输入数据', default=dict)
    output_data = models.JSONField('输出结果', default=dict)
    
    # 预测结果
    predicted_class = models.CharField('预测类别', max_length=50, blank=True, default='')
    confidence = models.FloatField('置信度', default=0.0)
    
    # 状态
    success = models.BooleanField('是否成功', default=True)
    error_message = models.TextField('错误信息', blank=True, default='')
    
    # 性能
    inference_time_ms = models.FloatField('推理耗时(ms)', default=0.0)
    
    # 关联台账
    ledger_id = models.BigIntegerField('关联台账ID', null=True, blank=True)
    
    # 用户信息
    called_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, verbose_name='调用人'
    )
    called_at = models.DateTimeField('调用时间', auto_now_add=True)

    class Meta:
        db_table = 'ml_call_log'
        verbose_name = '模型调用日志'
        verbose_name_plural = '调用日志'
        ordering = ['-called_at']
        indexes = [
            models.Index(fields=['model', 'called_at']),
            models.Index(fields=['called_by', 'called_at']),
        ]

    def __str__(self):
        return f"{self.model.name if self.model else 'Unknown'} - {self.called_at}"


class ClassificationResult(models.Model):
    """
    智能分类结果表
    存储台账的机器学习分类结果
    """
    MODEL_TYPE_CHOICES = [
        ('nb', '朴素贝叶斯'),
        ('lr', '逻辑回归'),
        ('dt', '决策树'),
        ('rf', '随机森林'),
        ('knn', 'K近邻'),
    ]

    ledger = models.ForeignKey(
        'ledger.Ledger', on_delete=models.CASCADE,
        related_name='ml_results',
        verbose_name='所属台账'
    )
    
    # 分类结果
    model_type = models.CharField('模型类型', max_length=20, choices=MODEL_TYPE_CHOICES)
    predicted_type = models.CharField('预测类型', max_length=50)
    predicted_type_text = models.CharField('预测类型名称', max_length=100)
    confidence = models.FloatField('置信度', default=0.0)
    
    # 备选预测
    alternative_predictions = models.JSONField('备选预测', default=list)
    
    # 是否被采纳（人工确认）
    is_accepted = models.BooleanField('是否采纳', default=False)
    accepted_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name='采纳人'
    )
    accepted_at = models.DateTimeField('采纳时间', null=True, blank=True)
    
    # 时间
    classified_at = models.DateTimeField('分类时间', auto_now_add=True)

    class Meta:
        db_table = 'ml_classification_result'
        verbose_name = '分类结果'
        verbose_name_plural = '分类结果'
        ordering = ['-classified_at']
        unique_together = ['ledger', 'model_type']

    def __str__(self):
        return f"台账{self.ledger_id} - {self.predicted_type_text} ({self.confidence:.2f})"
