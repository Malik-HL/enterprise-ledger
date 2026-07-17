"""
机器学习模块 URL 路由配置
"""
from django.urls import path
from . import views

app_name = 'ml'

urlpatterns = [
    # 首页
    path('', views.ml_index, name='index'),
    
    # 模型管理
    path('list/', views.model_list, name='list'),
    path('train/', views.model_train, name='train'),
    path('evaluate/', views.model_evaluate, name='evaluate'),
    path('predict/', views.model_predict, name='predict'),
    path('predict/batch/', views.model_batch_predict, name='batch_predict'),
    
    # 风险与优先级
    path('risk/', views.risk_assessment, name='risk'),
    path('priority/', views.priority_recommend, name='priority'),
    
    # 模型操作
    path('delete/<int:pk>/', views.model_delete, name='delete'),
    path('set-default/<int:pk>/', views.model_set_default, name='set_default'),
]
