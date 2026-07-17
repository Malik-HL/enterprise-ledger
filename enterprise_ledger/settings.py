"""
Django settings for enterprise_ledger project.
企业各部门业绩综合台账大数据智能管理系统
"""
import os
from pathlib import Path

# ========== 基础路径配置 ==========
BASE_DIR = Path(__file__).resolve().parent.parent

# ========== Fly.io 环境检测 ==========
import os
FLY_ENV = os.getenv('FLY_ENV') is not None

# ========== 安全配置 ==========
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'django-insecure-enterprise-ledger-secret-key-change-in-production')
DEBUG = not FLY_ENV  # Fly.io 环境自动关闭调试
ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', '*').split(',')

# ========== 应用注册 ==========
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # 第三方应用
    'rest_framework',
    'crispy_forms',
    'crispy_bootstrap4',
    # 自定义应用
    'ledger',
    'analysis',
    'ml',
    'system',
    'utils',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'system.middleware.OperationLogMiddleware',  # 操作日志中间件
    'system.middleware.DataDesensitizationMiddleware',  # 数据脱敏中间件
]

ROOT_URLCONF = 'enterprise_ledger.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.media',
            ],
        },
    },
]

WSGI_APPLICATION = 'enterprise_ledger.wsgi.application'

# ========== 数据库配置（MySQL） ==========
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# ========== 密码验证 ==========
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# ========== 国际化 ==========
LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True

# ========== 静态文件 ==========
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

# ========== 媒体文件 ==========
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# ========== 默认主键字段类型 ==========
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ========== 登录配置 ==========
LOGIN_URL = '/admin/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/admin/login/'

# ========== DRF 配置 ==========
REST_FRAMEWORK = {
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ],
}

# ========== Crispy Forms 配置 ==========
CRISPY_ALLOWED_TEMPLATE_PACKS = 'bootstrap4'
CRISPY_TEMPLATE_PACK = 'bootstrap4'

# ========== 日志配置 ==========
# Fly.io 环境不写文件日志，改用 stdout
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'level': 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

# ========== 系统配置 ==========
# 台账类型枚举
LEDGER_TYPE_CHOICES = [
    ('document', '公文'),
    ('supervision', '督查'),
    ('meeting', '会议'),
    ('project', '项目'),
    ('asset', '资产'),
]

# 办理状态枚举
STATUS_CHOICES = [
    ('pending', '待办'),
    ('processing', '办理中'),
    ('completed', '已完成'),
    ('overdue', '超期'),
]

# 风险等级枚举
RISK_LEVEL_CHOICES = [
    (0, '正常'),
    (1, '提醒'),
    (2, '警告'),
    (3, '高危'),
]

# 用户角色枚举
ROLE_CHOICES = [
    ('admin', '系统管理员'),
    ('staff', '普通工作人员'),
]

# 敏感字段列表（脱敏用）
SENSITIVE_FIELDS = ['contact_info', 'doc_number', 'handler']

# 涉密关键词（脱敏识别用）
SENSITIVE_KEYWORDS = ['秘密', '机密', '绝密', '保密', '涉密']

# 模型文件存储路径
MODEL_FILE_PATH = BASE_DIR / 'media' / 'model_files'

# 备份文件存储路径
BACKUP_FILE_PATH = BASE_DIR / 'media' / 'backups'
