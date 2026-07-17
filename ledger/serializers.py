"""
台账管理模块 - 序列化器
用于 Django REST Framework API 数据序列化
"""
from rest_framework import serializers
from .models import Ledger, Category, LedgerAttachment


class CategorySerializer(serializers.ModelSerializer):
    """分类序列化器"""

    class Meta:
        model = Category
        fields = ['id', 'name', 'code', 'description', 'parent', 'is_active', 'created_at']


class LedgerSerializer(serializers.ModelSerializer):
    """
    台账序列化器
    用于台账数据的 JSON 序列化与反序列化
    """
    # 外键字段展开
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    created_by_name = serializers.CharField(source='created_by.username', read_only=True, default='')

    # choices 字段转为可读文本
    ledger_type_text = serializers.CharField(source='get_ledger_type_display', read_only=True)
    status_text = serializers.CharField(source='get_status_display', read_only=True)
    priority_text = serializers.CharField(source='get_priority_display', read_only=True)
    risk_level_text = serializers.CharField(source='get_risk_display', read_only=True)

    class Meta:
        model = Ledger
        fields = [
            'id', 'title', 'content', 'ledger_type', 'ledger_type_text',
            'category', 'category_name', 'dept', 'status', 'status_text',
            'priority', 'priority_text', 'handler', 'contact_info',
            'created_by', 'created_by_name', 'doc_number', 'doc_date',
            'create_time', 'update_time', 'deadline', 'complete_time',
            'is_archived', 'archive_time', 'risk_level', 'risk_level_text',
            'ml_category', 'ml_confidence', 'ml_risk_level', 'ml_priority',
            'remark', 'attachment_count'
        ]
        read_only_fields = [
            'id', 'create_time', 'update_time', 'is_archived', 'archive_time',
            'ml_category', 'ml_confidence', 'ml_risk_level', 'ml_priority',
            'attachment_count'
        ]

    def validate_title(self, value):
        """标题验证"""
        if not value or not value.strip():
            raise serializers.ValidationError('标题不能为空')
        return value.strip()

    def validate_doc_number(self, value):
        """文号格式验证"""
        if value:
            import re
            if not re.match(r'^[\w〔〕\[\]（）()\u4e00-\u9fa5\s/-]+$', value):
                raise serializers.ValidationError('文号格式不正确')
        return value


class LedgerBatchSerializer(serializers.Serializer):
    """批量操作序列化器"""

    ids = serializers.ListField(
        child=serializers.IntegerField(),
        help_text='台账ID列表'
    )
    action = serializers.ChoiceField(
        choices=['delete', 'archive', 'unarchive', 'update_status'],
        help_text='操作类型'
    )
    status = serializers.ChoiceField(
        choices=Ledger.STATUS_CHOICES,
        required=False,
        help_text='新状态（仅更新状态时需要）'
    )

    def validate_ids(self, value):
        """验证ID列表"""
        if not value:
            raise serializers.ValidationError('ID列表不能为空')
        if len(value) > 1000:
            raise serializers.ValidationError('单次操作不能超过1000条记录')
        return value
