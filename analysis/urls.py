"""
大数据分析模块 URL 路由配置
"""
from django.urls import path
from . import views

app_name = 'analysis'

urlpatterns = [
    # 数据大屏
    path('dashboard/', views.dashboard, name='dashboard'),
    
    # 统计分析报表
    path('stats/', views.statistics_report, name='stats'),
    path('stats/api/', views.statistics_api, name='stats_api'),
    
    # 数据清洗
    path('cleaning/', views.data_cleaning, name='cleaning'),
    path('cleaning/run/', views.data_cleaning_run, name='cleaning_run'),
    
    # 高级检索
    path('search/', views.advanced_search, name='search'),
    path('search/api/', views.advanced_search_api, name='search_api'),
    
    # 导出报告
    path('export/pdf/', views.export_pdf_report, name='export_pdf'),
]
