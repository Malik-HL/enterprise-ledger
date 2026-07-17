# 🚀 Fly.io 一键部署指南

## 前提条件

1. **Fly.io 账号** → https://fly.io (支持 GitHub 登录，免费额度够用)
2. **本地安装 Fly CLI**：

```bash
# Windows (PowerShell)
iwr https://fly.io/install.ps1 -UseBasicParsing | iex

# 或 macOS
brew install flyctl
```

3. **登录 Fly CLI**
```bash
fly auth login
```

---

## 部署步骤（5 分钟完成）

### 第一步：创建 Fly.io 应用

```bash
cd your-project-folder
fly launch --no-deploy
```

> ⚠️ 执行后会问几个问题，全部选 **No** 或按回车跳过：
> - 问是否创建 Postgres 数据库？→ **No**（我们用 SQLite + volume 持久化）
> - 问是否部署？→ **No**（下一步手动部署）
> - 问是否现在设置 secrets？→ **No**

### 第二步：配置环境变量

```bash
# 设置 Django 密钥（随便填一串随机字符串）
fly secrets set DJANGO_SECRET_KEY="你的随机密钥，比如 a1b2c3d4..."

# 设置允许访问的域名
fly secrets set ALLOWED_HOSTS="你的app名.fly.dev"
# 例如：
fly secrets set ALLOWED_HOSTS="enterprise-ledger.fly.dev"
```

### 第三步：创建持久化存储卷

```bash
fly volumes create ledger_data --size 1 --region hkg
```

> `--size 1` = 1GB，够小型台账系统用；`--region hkg` = 香港节点，延迟最低。

### 第四步：一键部署

```bash
fly deploy
```

等待 2-3 分钟，看到 ✅ 示例输出：

```
--> v1 deployed successfully
```

### 第五步：打开网站

```bash
fly open
```

---

## 后续更新代码

改完代码后，直接运行：

```bash
fly deploy
```

**自动完成：** 构建镜像 → 迁移数据库 → 重启容器 → 数据保留（SQLite 在 volume 里）

---

## 常用命令

| 命令 | 作用 |
|------|------|
| `fly logs` | 实时查看日志 |
| `fly ssh console` | 进入容器交互式终端 |
| `fly scale count 2` | 扩容到 2 个实例 |
| `fly scale show` | 查看当前实例数 |
| `fly destroy` | 删除整个应用 |
| `fly open` | 用浏览器打开网站 |

---

## 已知限制

- **SQLite + volume**：单实例运行（多实例会竞争锁）。如果后期访问量大了，迁移到 Fly.io PostgreSQL（免费 1GB）即可，改一行配置。
- **免费额度**：每月 3 个共享 CPU × 256MB RAM，应用休眠不收费。

---

## 文件说明

| 文件 | 作用 |
|------|------|
| `Dockerfile` | 构建容器镜像 |
| `fly.toml` | Fly.io 应用配置（端口、volume、region） |
| `.dockerignore` | 构建镜像时忽略的文件 |
| `DEPLOY.md` | 本文档 |
