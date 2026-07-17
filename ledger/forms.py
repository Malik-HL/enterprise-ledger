"""
台账管理模块 - 表单定义
"""
from django import forms
from django.core.exceptions import ValidationError
from .models import Ledger, Category


class LedgerForm(forms.ModelForm):
    """
    台账表单
    用于新建和编辑台账的表单验证
    """

    class Meta:
        model = Ledger
        fields = [
            'title', 'content', 'ledger_type', 'category',
            'dept', 'status', 'priority', 'handler',
            'contact_info', 'doc_number', 'doc_date',
            'deadline', 'remark', 'risk_level'
        ]
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '请输入台账标题',
                'maxlength': '200'
            }),
            'content': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': '4',
                'placeholder': '请输入台账内容'
            }),
            'ledger_type': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'dept': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '请输入所属部门'
            }),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'priority': forms.Select(attrs={'class': 'form-select'}),
            'handler': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '请输入负责人姓名'
            }),
            'contact_info': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '请输入联系方式'
            }),
            'doc_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '请输入文号，如：〔2024〕001号'
            }),
            'doc_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'deadline': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'remark': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': '3',
                'placeholder': '备注信息'
            }),
            'risk_level': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean_title(self):
        """台账标题验证：非空、长度限制"""
        title = self.cleaned_data.get('title', '').strip()
        if not title:
            raise ValidationError('台账标题不能为空')
        if len(title) > 200:
            raise ValidationError('台账标题不能超过200个字符')
        return title

    def clean_doc_number(self):
        """文号格式验证"""
        doc_number = self.cleaned_data.get('doc_number', '').strip()
        if doc_number:
            # 简单格式检查：不允许特殊字符
            import re
            if not re.match(r'^[\w〔〕\[\]（）()\u4e00-\u9fa5]+$', doc_number):
                raise ValidationError('文号格式不正确')
        return doc_number

    def clean(self):
        """表单整体验证"""
        cleaned_data = super().clean()
        deadline = cleaned_data.get('deadline')
        doc_date = cleaned_data.get('doc_date')

        # 文件日期不能晚于截止日期
        if doc_date and deadline and doc_date > deadline:
            raise ValidationError({'doc_date': '文件日期不能晚于截止日期'})

        return cleaned_data


class LedgerFilterForm(forms.Form):
    """
    台账筛选表单
    用于列表页的高级筛选
    """

    LEDGER_TYPE_CHOICES = [('', '全部类型')] + list(Ledger.LEDGER_TYPE_CHOICES)
    STATUS_CHOICES = [('', '全部状态')] + list(Ledger.STATUS_CHOICES)
    PRIORITY_CHOICES = [('', '全部优先级')] + [(str(k), v) for k, v in Ledger.PRIORITY_CHOICES]
    RISK_LEVEL_CHOICES = [('', '全部风险')] + [(str(k), v) for k, v in Ledger.RISK_LEVEL_CHOICES]

    title = forms.CharField(
        label='标题', required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-sm',
            'placeholder': '模糊查询标题'
        })
    )
    ledger_type = forms.ChoiceField(
        label='类型', required=False, choices=LEDGER_TYPE_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    status = forms.ChoiceField(
        label='状态', required=False, choices=STATUS_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    dept = forms.CharField(
        label='部门', required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-sm',
            'placeholder': '部门名称'
        })
    )
    handler = forms.CharField(
        label='负责人', required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control form-select-sm',
            'placeholder': '负责人'
        })
    )
    priority = forms.ChoiceField(
        label='优先级', required=False, choices=PRIORITY_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    risk_level = forms.ChoiceField(
        label='风险等级', required=False, choices=RISK_LEVEL_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    is_archived = forms.ChoiceField(
        label='归档状态', required=False,
        choices=[('', '全部'), ('false', '未归档'), ('true', '已归档')],
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    date_from = forms.DateField(
        label='开始日期', required=False,
        widget=forms.DateInput(attrs={
            'class': 'form-control form-control-sm',
            'type': 'date'
        })
    )
    date_to = forms.DateField(
        label='结束日期', required=False,
        widget=forms.DateInput(attrs={
            'class': 'form-control form-control-sm',
            'type': 'date'
        })
    )
    order_field = forms.CharField(
        label='排序字段', required=False, initial='create_time',
        widget=forms.HiddenInput()
    )
    order_dir = forms.CharField(
        label='排序方向', required=False, initial='desc',
        widget=forms.HiddenInput()
    )


class CategoryForm(forms.ModelForm):
    """分类表单"""

    class Meta:
        model = Category
        fields = ['name', 'code', 'description', 'parent', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'code': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': '3'}),
            'parent': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_code(self):
        """分类编码唯一性验证"""
        code = self.cleaned_data.get('code', '').strip()
        if not code:
            raise ValidationError('分类编码不能为空')
        if Category.objects.filter(code=code).exclude(pk=self.instance.pk).exists():
            raise ValidationError('该分类编码已存在')
        return code
