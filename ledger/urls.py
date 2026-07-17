"""
台账管理模块 URL 路由配置
"""
from django.urls import path
from . import views

app_name = 'ledger'

urlpatterns = [
    # 基础页面
    path('', views.ledger_index, name='index'),
    path('list/', views.ledger_list, name='list'),
    path('create/', views.ledger_create, name='create'),
    path('edit/<int:pk>/', views.ledger_edit, name='edit'),
    path('detail/<int:pk>/', views.ledger_detail, name='detail'),
    path('delete/<int:pk>/', views.ledger_delete, name='delete'),
    path('archive/<int:pk>/', views.ledger_archive_one, name='archive_one'),

    # 附件
    path('attachment/<int:pk>/download/', views.attachment_download, name='attachment_download'),
    path('attachment/<int:pk>/delete/', views.attachment_delete, name='attachment_delete'),

    # 批量操作
    path('batch/delete/', views.ledger_batch_delete, name='batch_delete'),
    path('batch/archive/', views.ledger_batch_archive, name='batch_archive'),
    path('batch/update-status/', views.ledger_batch_update_status, name='batch_update_status'),

    # 单元格在线编辑
    path('cell-update/', views.ledger_cell_update, name='cell_update'),

    # 导入导出
    path('export/', views.ledger_export, name='export'),
    path('import/', views.ledger_import, name='import'),
    path('import/process/', views.ledger_import_process, name='import_process'),
    path('import/template/', views.download_template, name='download_template'),

    # 归档管理
    path('archive/list/', views.ledger_archive_list, name='archive_list'),
    path('restore/<int:pk>/', views.ledger_unarchive_one, name='restore'),
    path('delete-permanently/<int:pk>/', views.ledger_delete_permanently, name='delete_permanently'),
    path('batch-delete-permanently/', views.ledger_batch_delete_permanently, name='batch_delete_permanently'),
    path('unarchive/', views.ledger_unarchive, name='unarchive'),

    # 分类管理
    path('category/', views.category_list, name='category_list'),
    path('category/create/', views.category_create, name='category_create'),
    path('category/edit/<int:pk>/', views.category_edit, name='category_edit'),

    # REST API
    path('api/list/', views.LedgerListAPI.as_view(), name='api_list'),
]
