"""
企业台账管理系统 URL 配置
总路由入口
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('ledger.urls')),         # 基础台账管理
    path('analysis/', include('analysis.urls')),  # 大数据分析
    path('ml/', include('ml.urls')),           # 机器学习模块
    path('system/', include('system.urls')),   # 系统管理
]

# 开发环境媒体文件服务
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

# 修改 Admin 站点标题
admin.site.site_header = '企业台账管理系统'
admin.site.site_title = '台账管理后台'
admin.site.index_title = '功能模块'
