# =============================================
# 企业台账管理系统 — Fly.io 容器镜像
# =============================================
FROM python:3.11-slim

# 预装系统依赖（psycopg2 / mysqlclient 编译所需）
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq-dev \
        gcc \
        libmariadb-dev \
        default-libmysqlclient-dev \
        pkg-config \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装依赖（利用缓存）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 再复制代码
COPY . .

# 收集静态文件
ENV DJANGO_SETTINGS_MODULE=enterprise_ledger.settings
RUN python manage.py collectstatic --noinput || true

EXPOSE 8080

# Fly.io 要求监听 0.0.0.0:8080（非 8000）
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "enterprise_ledger.wsgi:application"]
