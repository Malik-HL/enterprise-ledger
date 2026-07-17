"""
系统管理模块 URL 路由配置
"""
from django.urls import path
from . import views

app_name = 'system'

urlpatterns = [
    # 首页
    path('', views.system_index, name='index'),
    
    # 操作日志
    path('log/', views.operation_log_list, name='log_list'),
    path('log/<int:pk>/', views.operation_log_detail, name='log_detail'),
    
    # 备份管理
    path('backup/', views.backup_list, name='backup_list'),
    path('backup/create/', views.backup_create, name='backup_create'),
    path('backup/download/<int:pk>/', views.backup_download, name='backup_download'),
    path('backup/delete/<int:pk>/', views.backup_delete, name='backup_delete'),
    path('backup/config/', views.backup_config_update, name='backup_config'),
    
    # 用户管理
    path('user/', views.user_list, name='user_list'),
    path('user/stats/', views.user_stats, name='user_stats'),
    path('user/create/', views.user_create, name='user_create'),
    path('user/<int:pk>/detail/', views.user_detail, name='user_detail'),
    path('user/<int:pk>/update/', views.user_update, name='user_update'),
    path('user/<int:pk>/delete/', views.user_delete, name='user_delete'),
    path('user/<int:pk>/toggle-status/', views.user_toggle_status, name='user_toggle_status'),
    
    # 系统信息
    path('info/', views.system_info, name='info'),
]
