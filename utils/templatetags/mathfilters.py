"""自定义数学模板过滤器"""
from django import template

register = template.Library()

@register.filter(name='multiply')
def multiply(value, arg):
    """将值乘以 arg"""
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0
