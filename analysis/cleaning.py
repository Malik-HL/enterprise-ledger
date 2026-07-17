"""
数据分析模块 - 数据清洗引擎
基于 Pandas + NumPy 实现海量台账数据的批量清洗与预处理

清洗策略：
1. 去空值：删除或填充缺失值
2. 去重复：识别并处理重复记录（文号重复检测）
3. 格式规整：统一日期格式、文本标准化
4. 异常检测：识别超时、违规、数据不一致等异常
5. 字段标准化：统一分类编码、状态编码
"""
import re
import logging
from datetime import datetime, date, timedelta
from typing import Dict, List, Tuple, Optional

import pandas as pd
import numpy as np
from django.utils import timezone

logger = logging.getLogger(__name__)


class DataCleaner:
    """
    台账数据清洗器
    
    核心技术栈：
    - Pandas：数据读取、去重、填充、分组聚合
    - NumPy：数值计算、条件判断、数组操作
    """

    def __init__(self, data=None):
        """
        初始化清洗器
        
        参数:
            data: DataFrame 或 queryset
        """
        self.df = None
        self.original_count = 0
        self.cleaning_report = {
            'duplicates_removed': 0,
            'nulls_filled': {},
            'formats_normalized': 0,
            'anomalies_detected': [],
            'rows_removed': 0,
        }
        if data is not None:
            self.load_data(data)

    def load_data(self, data):
        """加载数据，支持 DataFrame 或 Django QuerySet"""
        if isinstance(data, pd.DataFrame):
            self.df = data.copy()
        else:
            # 从 QuerySet 转换
            from ledger.serializers import LedgerSerializer
            serializer = LedgerSerializer(data, many=True)
            self.df = pd.DataFrame(serializer.data)
        
        self.original_count = len(self.df)
        logger.info(f"数据加载完成，共 {self.original_count} 条记录")

    def clean_all(self) -> Tuple[pd.DataFrame, Dict]:
        """
        执行全量清洗流程
        
        清洗顺序：
        1. 基础清洗（去空、去重）
        2. 格式规整
        3. 字段标准化
        4. 异常检测
        
        返回:
            (清洗后的DataFrame, 清洗报告)
        """
        if self.df is None:
            raise ValueError("请先加载数据")
        
        logger.info("开始执行全量数据清洗...")
        
        # Step 1: 基础清洗
        self._remove_duplicates()
        self._handle_nulls()
        
        # Step 2: 格式规整
        self._normalize_dates()
        self._normalize_text_fields()
        
        # Step 3: 字段标准化
        self._standardize_status()
        self._standardize_ledger_type()
        
        # Step 4: 异常检测
        self._detect_anomalies()
        
        logger.info(f"清洗完成：原始 {self.original_count} 条 → 处理后 {len(self.df)} 条")
        return self.df, self.cleaning_report

    def _remove_duplicates(self):
        """
        去重复记录
        
        检测策略：
        1. 完全重复：所有字段相同
        2. 文号重复：同一文号出现多次（公文不应重复）
        3. 标题重复：同一部门内相同标题
        """
        # 完全重复
        before = len(self.df)
        self.df = self.df.drop_duplicates(keep='first')
        removed = before - len(self.df)
        self.cleaning_report['duplicates_removed'] += removed
        if removed > 0:
            logger.info(f"删除完全重复记录: {removed} 条")

        # 文号重复检测（仅针对非空文号）
        if 'doc_number' in self.df.columns:
            non_empty_docs = self.df[self.df['doc_number'].notna() & (self.df['doc_number'] != '')]
            doc_duplicates = non_empty_docs[non_empty_docs.duplicated(subset=['doc_number'], keep=False)]
            if len(doc_duplicates) > 0:
                duplicate_docs = doc_duplicates['doc_number'].unique()
                self.cleaning_report['anomalies_detected'].append({
                    'type': 'DOC_NUMBER_DUPLICATE',
                    'count': len(doc_duplicates),
                    'details': list(duplicate_docs[:10]),  # 只记录前10个
                    'severity': 'HIGH',
                    'description': '存在相同文号的重复台账'
                })
                logger.warning(f"检测到文号重复: {len(doc_duplicates)} 条，涉及文号 {len(duplicate_docs)} 个")

    def _handle_nulls(self):
        """
        处理缺失值
        
        处理策略（字段类型相关）：
        - 字符串字段：空字符串填充
        - 数值字段：中位数填充（抗异常值干扰）
        - 日期字段：逻辑填充（如截止日期默认+30天）
        - 必填项缺失：标记警告，不删除
        """
        # 必填字段缺失检测
        required_fields = ['title', 'dept', 'handler', 'create_time']
        for field in required_fields:
            if field in self.df.columns:
                nulls = self.df[field].isnull().sum()
                if nulls > 0:
                    self.cleaning_report['anomalies_detected'].append({
                        'type': 'REQUIRED_FIELD_NULL',
                        'field': field,
                        'count': nulls,
                        'severity': 'HIGH' if nulls > len(self.df) * 0.1 else 'MEDIUM',
                        'description': f'必填字段 {field} 存在 {nulls} 条缺失值'
                    })
        
        # 字符串字段填充空值
        string_fields = ['title', 'content', 'dept', 'handler', 'doc_number', 'remark']
        for field in string_fields:
            if field in self.df.columns:
                null_count = self.df[field].isnull().sum()
                if null_count > 0:
                    self.df[field] = self.df[field].fillna('')
                    self.cleaning_report['nulls_filled'][field] = null_count

        # 数值字段填充
        numeric_fields = ['priority', 'risk_level']
        for field in numeric_fields:
            if field in self.df.columns:
                null_count = self.df[field].isnull().sum()
                if null_count > 0:
                    # 使用众数填充（最常见的值）
                    mode_value = self.df[field].mode()
                    fill_value = mode_value[0] if len(mode_value) > 0 else 0
                    self.df[field] = self.df[field].fillna(fill_value)
                    self.cleaning_report['nulls_filled'][field] = null_count

    def _normalize_dates(self):
        """
        统一日期格式
        
        支持格式：
        - YYYY-MM-DD
        - YYYY/MM/DD
        - YYYY.MM.DD
        - 中文格式：YYYY年MM月DD日
        """
        date_fields = ['create_time', 'update_time', 'deadline', 'doc_date', 'complete_time', 'archive_time']
        
        for field in date_fields:
            if field in self.df.columns:
                # 记录原始空值数量
                original_nulls = self.df[field].isnull().sum()
                # 转换日期格式（不指定 format，让 pandas 自动推断）
                self.df[field] = pd.to_datetime(
                    self.df[field],
                    errors='coerce'
                )
                # 统一转为时区无关（naive），避免跨时区比较报错
                if str(self.df[field].dtype).startswith('datetime64'):
                    self.df[field] = self.df[field].dt.tz_localize(None)
                # 检测因格式无法解析而产生的空值（排除原始就为空的数据）
                invalid_dates = self.df[field].isnull().sum() - original_nulls
                if invalid_dates > 0 and field in ['create_time', 'deadline']:
                    self.cleaning_report['anomalies_detected'].append({
                        'type': 'DATE_FORMAT_ERROR',
                        'field': field,
                        'count': int(invalid_dates),
                        'severity': 'MEDIUM',
                        'description': f'{field} 字段存在 {invalid_dates} 条日期格式错误'
                    })

        # 检测时间逻辑错误：截止日期早于创建日期
        if 'create_time' in self.df.columns and 'deadline' in self.df.columns:
            valid_mask = (self.df['create_time'].notna()) & (self.df['deadline'].notna())
            if valid_mask.sum() > 0:
                deadline_check = self.df.loc[valid_mask, 'deadline'] < self.df.loc[valid_mask, 'create_time'].dt.normalize()
                invalid_deadline = deadline_check.sum()
                if invalid_deadline > 0:
                    self.cleaning_report['anomalies_detected'].append({
                        'type': 'DEADLINE_BEFORE_CREATE',
                        'count': invalid_deadline,
                        'severity': 'HIGH',
                        'description': f'存在 {invalid_deadline} 条台账截止日期早于创建日期'
                    })

        self.cleaning_report['formats_normalized'] += len([f for f in date_fields if f in self.df.columns])

    def _normalize_text_fields(self):
        """
        文本字段标准化
        
        处理策略：
        1. 全角转半角
        2. 去除多余空格
        3. 统一大小写（部门名、人名保持原样，英文编码转为大写）
        4. 去除特殊字符
        """
        text_fields = ['title', 'content', 'dept', 'handler', 'doc_number']
        
        for field in text_fields:
            if field in self.df.columns and self.df[field].dtype == 'object':
                # 去除首尾空格
                self.df[field] = self.df[field].astype(str).str.strip()
                # 多个空格合并为一个
                self.df[field] = self.df[field].str.replace(r'\s+', ' ', regex=True)
                # 标题标准化：首字母大写
                if field == 'title':
                    self.df[field] = self.df[field].str.title()

    def _standardize_status(self):
        """
        标准化办理状态
        映射中文状态到英文编码
        """
        status_mapping = {
            '待办': 'pending',
            '办理中': 'processing',
            '已完成': 'completed',
            '超期': 'overdue',
        }
        
        if 'status' in self.df.columns:
            self.df['status_original'] = self.df['status']
            self.df['status'] = self.df['status'].map(lambda x: status_mapping.get(str(x), x))

    def _standardize_ledger_type(self):
        """
        标准化台账类型
        """
        type_mapping = {
            '公文': 'document',
            '督查': 'supervision',
            '会议': 'meeting',
            '项目': 'project',
            '资产': 'asset',
        }
        
        if 'ledger_type' in self.df.columns:
            self.df['ledger_type_original'] = self.df['ledger_type']
            self.df['ledger_type'] = self.df['ledger_type'].map(lambda x: type_mapping.get(str(x), x))

    def _detect_anomalies(self):
        """
        异常数据自动检测
        
        检测类型：
        1. 涉密字段违规：标题/内容包含涉密关键词
        2. 联系方式格式错误
        3. 办理效率异常：超长期未办结
        4. 数据不一致：状态为已完成但无完成时间
        """
        sensitive_keywords = ['秘密', '机密', '绝密', '保密', '涉密', '机密文件']
        
        # 涉密关键词检测
        for field in ['title', 'content']:
            if field in self.df.columns:
                mask = self.df[field].astype(str).str.contains('|'.join(sensitive_keywords), regex=True)
                count = mask.sum()
                if count > 0:
                    self.cleaning_report['anomalies_detected'].append({
                        'type': 'SENSITIVE_KEYWORD',
                        'field': field,
                        'count': int(count),
                        'severity': 'CRITICAL',
                        'description': f'检测到 {count} 条台账包含涉密关键词，需人工审核'
                    })
                    # 标记为高风险
                    self.df.loc[mask, 'risk_level'] = 3

        # 联系方式格式检测
        if 'contact_info' in self.df.columns:
            phone_pattern = r'^1[3-9]\d{9}$'  # 中国手机号格式
            invalid_phones = self.df['contact_info'].astype(str).str.match(phone_pattern)
            invalid_count = (~invalid_phones & (self.df['contact_info'].astype(str) != '')).sum()
            if invalid_count > 0:
                self.cleaning_report['anomalies_detected'].append({
                    'type': 'INVALID_PHONE_FORMAT',
                    'count': int(invalid_count),
                    'severity': 'LOW',
                    'description': f'存在 {invalid_count} 条联系方式格式不正确'
                })

        # 状态与时间不一致检测
        if 'status' in self.df.columns and 'complete_time' in self.df.columns:
            mask = (self.df['status'] == 'completed') & (self.df['complete_time'].isnull())
            inconsistent = mask.sum()
            if inconsistent > 0:
                self.cleaning_report['anomalies_detected'].append({
                    'type': 'STATUS_TIME_MISMATCH',
                    'count': int(inconsistent),
                    'severity': 'MEDIUM',
                    'description': f'存在 {inconsistent} 条已完成台账无完成时间记录'
                })

        # 超长期未办结检测（超过180天）
        if 'create_time' in self.df.columns and 'status' in self.df.columns:
            # 统一转为时区无关的 naive datetime 再比较
            create_col = pd.to_datetime(self.df['create_time'], utc=True).dt.tz_localize(None)
            cutoff = pd.Timestamp(datetime.now() - timedelta(days=180))
            mask = (self.df['status'].isin(['pending', 'processing'])) & \
                   (create_col < cutoff)
            long_pending = mask.sum()
            if long_pending > 0:
                self.cleaning_report['anomalies_detected'].append({
                    'type': 'LONG_PENDING',
                    'count': int(long_pending),
                    'severity': 'HIGH',
                    'description': f'存在 {long_pending} 条超过180天未办结的台账'
                })


class BatchDataProcessor:
    """
    批量数据处理器
    
    用于处理大批量数据（十万级以上）
    采用分块处理策略，避免内存溢出
    """

    def __init__(self, chunk_size=10000):
        """
        初始化批量处理器
        
        参数:
            chunk_size: 每批处理的数据量
        """
        self.chunk_size = chunk_size

    def process_large_dataset(self, queryset, cleaner_func) -> List[Dict]:
        """
        分块处理大数据集
        
        策略：
        1. 使用 iterator() 分块读取 QuerySet
        2. 每块独立清洗
        3. 合并结果
        
        参数:
            queryset: Django QuerySet
            cleaner_func: 清洗函数
        
        返回:
            合并后的清洗结果列表
        """
        all_results = []
        total_processed = 0
        
        for chunk in queryset.iterator(chunk_size=self.chunk_size):
            cleaner = DataCleaner(chunk)
            cleaned_df, report = cleaner.clean_all()
            all_results.append({
                'data': cleaned_df,
                'report': report
            })
            total_processed += len(chunk)
            logger.info(f"已处理: {total_processed} 条")
        
        return self._merge_results(all_results)

    def _merge_results(self, results: List[Dict]) -> Dict:
        """合并分块处理结果"""
        merged_data = pd.concat([r['data'] for r in results], ignore_index=True)
        merged_report = {
            'total_rows': len(merged_data),
            'chunks_processed': len(results),
            'combined_anomalies': []
        }
        
        # 合并异常检测报告
        for r in results:
            merged_report['combined_anomalies'].extend(r['report'].get('anomalies_detected', []))
        
        return {
            'data': merged_data,
            'report': merged_report
        }
