"""
数据库备份工具
支持手动备份和定时自动备份
"""
import os
import sys
import logging
import subprocess
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


def get_client_ip(request):
    """获取客户端IP"""
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '0.0.0.0')


def backup_mysql_database(db_name, db_user, db_password, db_host='localhost', db_port='3306', backup_dir='media/backups'):
    """
    备份 MySQL 数据库
    
    参数:
        db_name: 数据库名
        db_user: 数据库用户名
        db_password: 数据库密码
        db_host: 数据库主机
        db_port: 数据库端口
        backup_dir: 备份文件存储目录
    
    返回:
        dict: {success: bool, file_path: str, file_size: int, msg: str}
    """
    # 确保备份目录存在
    os.makedirs(backup_dir, exist_ok=True)
    
    # 生成备份文件名：数据库名_日期时间.sql
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"{db_name}_{timestamp}.sql"
    file_path = os.path.join(backup_dir, filename)
    
    try:
        # 构造 mysqldump 命令
        # 注意：生产环境中不应将密码明文传递，应使用 .my.cnf 或环境变量
        cmd = [
            'mysqldump',
            f'--user={db_user}',
            f'--password={db_password}',
            f'--host={db_host}',
            f'--port={db_port}',
            '--single-transaction',  # 使用事务保证一致性
            '--quick',                # 快速导出大表
            '--lock-tables=false',    # 不锁表
            '--add-drop-table',       # 添加DROP TABLE语句
            '--default-character-set=utf8mb4',  # 字符集
            '--routines',             # 包含存储过程
            '--triggers',             # 包含触发器
            '--events',               # 包含事件
            db_name,
        ]
        
        # 执行备份
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            encoding='utf-8',
            errors='replace'
        )
        
        # 写入备份文件
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(result.stdout)
        
        # 获取文件大小
        file_size = os.path.getsize(file_path)
        
        logger.info(f"数据库备份成功: {file_path}, 大小: {file_size / 1024 / 1024:.2f} MB")
        
        return {
            'success': True,
            'file_path': file_path,
            'file_size': file_size,
            'filename': filename,
            'msg': f'备份成功，文件大小: {file_size / 1024 / 1024:.2f} MB'
        }
        
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr or str(e)
        logger.error(f"数据库备份失败: {error_msg}")
        return {
            'success': False,
            'msg': f'备份失败: {error_msg}'
        }
    except FileNotFoundError:
        logger.error("mysqldump 命令未找到，请确保 MySQL 客户端已安装并配置在 PATH 中")
        return {
            'success': False,
            'msg': 'mysqldump 命令未找到，请安装 MySQL 客户端'
        }
    except Exception as e:
        logger.error(f"数据库备份异常: {e}")
        return {
            'success': False,
            'msg': f'备份异常: {str(e)}'
        }


def restore_mysql_database(backup_file_path, db_name, db_user, db_password, db_host='localhost', db_port='3306'):
    """
    从备份文件恢复 MySQL 数据库
    
    警告：此操作会覆盖现有数据，请谨慎使用！
    """
    if not os.path.exists(backup_file_path):
        return {'success': False, 'msg': f'备份文件不存在: {backup_file_path}'}
    
    try:
        cmd = [
            'mysql',
            f'--user={db_user}',
            f'--password={db_password}',
            f'--host={db_host}',
            f'--port={db_port}',
            '--default-character-set=utf8mb4',
            db_name,
        ]
        
        with open(backup_file_path, 'r', encoding='utf-8') as f:
            result = subprocess.run(
                cmd,
                stdin=f,
                capture_output=True,
                text=True,
                check=True,
                encoding='utf-8',
                errors='replace'
            )
        
        logger.info(f"数据库恢复成功: {backup_file_path}")
        return {'success': True, 'msg': '数据库恢复成功'}
        
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr or str(e)
        logger.error(f"数据库恢复失败: {error_msg}")
        return {'success': False, 'msg': f'恢复失败: {error_msg}'}
    except Exception as e:
        logger.error(f"数据库恢复异常: {e}")
        return {'success': False, 'msg': f'恢复异常: {str(e)}'}


def list_backup_files(backup_dir='media/backups'):
    """
    列出所有备份文件
    """
    if not os.path.exists(backup_dir):
        return []
    
    backup_files = []
    for filename in os.listdir(backup_dir):
        if filename.endswith('.sql'):
            file_path = os.path.join(backup_dir, filename)
            stat = os.stat(file_path)
            backup_files.append({
                'filename': filename,
                'file_path': file_path,
                'size': stat.st_size,
                'created_time': datetime.fromtimestamp(stat.st_ctime),
                'modified_time': datetime.fromtimestamp(stat.st_mtime),
            })
    
    # 按修改时间倒序
    backup_files.sort(key=lambda x: x['modified_time'], reverse=True)
    return backup_files


def cleanup_old_backups(backup_dir='media/backups', keep_days=30):
    """
    清理过期的备份文件
    保留最近 N 天的备份
    """
    if not os.path.exists(backup_dir):
        return 0
    
    cutoff_time = datetime.now().timestamp() - (keep_days * 24 * 3600)
    deleted_count = 0
    
    for filename in os.listdir(backup_dir):
        if filename.endswith('.sql'):
            file_path = os.path.join(backup_dir, filename)
            if os.path.getmtime(file_path) < cutoff_time:
                os.remove(file_path)
                deleted_count += 1
                logger.info(f"删除过期备份: {filename}")
    
    return deleted_count


def get_backup_schedule():
    """
    获取定时备份配置
    """
    from system.models import BackupConfig
    try:
        config = BackupConfig.objects.first()
        if config:
            return {
                'enabled': config.enabled,
                'frequency': config.frequency,
                'keep_days': config.keep_days,
                'last_run': config.last_run,
                'next_run': config.get_next_run(),
            }
    except:
        pass
    return None
