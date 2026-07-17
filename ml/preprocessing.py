"""
机器学习模块 - 特征工程与数据预处理
基于 Scikit-learn 实现文本特征提取、数据集划分、特征归一化

特征工程策略:
1. 文本特征:TF-IDF 向量化(标题+内容)
2. 类别特征:Label Encoding / One-Hot Encoding
3. 数值特征:StandardScaler 标准化
4. 数据集划分:训练集/测试集 8:2 分层抽样
"""
import re
import json
import logging
from typing import Tuple, Dict, List, Optional

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer, CountVectorizer
from sklearn.preprocessing import LabelEncoder, StandardScaler, MinMaxScaler
from sklearn.model_selection import train_test_split, StratifiedKFold

logger = logging.getLogger(__name__)


class FeatureEngineer:
    """
    特征工程引擎

    负责:
    1. 文本清洗与标准化
    2. TF-IDF 特征提取
    3. 类别特征编码
    4. 数值特征归一化
    5. 数据集划分
    """

    def __init__(self):
        self.tfidf_vectorizer = TfidfVectorizer(
            max_features=5000,       # 最大特征数
            ngram_range=(1, 2),      # unigram + bigram
            min_df=2,                # 最小文档频率
            max_df=0.95,             # 最大文档频率
            sublinear_tf=True,       # 使用对数TF
            token_pattern=r'[\u4e00-\u9fa5]+|[a-zA-Z]+',  # 中英文混合分词
        )
        self.label_encoders: Dict[str, LabelEncoder] = {}
        self.scaler: Optional[StandardScaler] = None
        self.feature_config: Dict = {}
        self.vocab_size: int = 0

    def fit(self, df: pd.DataFrame, target_column: str, text_columns: List[str] = None) -> 'FeatureEngine':
        """
        拟合特征工程器(训练阶段)

        参数:
            df: 训练数据 DataFrame
            target_column: 目标变量列名
            text_columns: 文本特征列名列表
        """
        logger.info(f"特征工程 fit 开始,数据量: {len(df)}")

        text_columns = text_columns or ['title', 'content']

        # 1. 训练 TF-IDF
        text_data = df[text_columns].fillna('').astype(str).agg(' '.join, axis=1)
        self.tfidf_vectorizer.fit(text_data)
        self.vocab_size = len(self.tfidf_vectorizer.vocabulary_)
        logger.info(f"TF-IDF 词汇表大小: {self.vocab_size}")

        # 2. 训练标签编码器
        if target_column in df.columns:
            le = LabelEncoder()
            le.fit(df[target_column])
            self.label_encoders['target'] = le
            logger.info(f"标签类别: {list(le.classes_)}")

        # 3. 保存特征配置(只保留数值列作为额外特征,跳过非数值 / 时间 / 主键 / 分类文本)
        _skip = set(text_columns + [target_column])
        _skip.update([
            'id', 'category', 'created_by', 'is_archived',
            'doc_date', 'create_time', 'update_time', 'deadline', 'complete_time',
            'archive_time', 'ml_category', 'ml_risk_level', 'ml_priority',
        ])
        # 文本显示字段
        _skip.update([c for c in df.columns if c.endswith('_text')])
        # 只保留可转为浮点的数值列
        num_features = []
        for col in df.columns:
            if col in _skip:
                continue
            try:
                pd.to_numeric(df[col])
                num_features.append(col)
            except (ValueError, TypeError):
                continue
        self.feature_config = {
            'target_column': target_column,
            'text_columns': text_columns,
            'num_features': num_features,
            'vocab_size': self.vocab_size,
        }
        logger.info(f"数值特征列: {num_features}")

        return self

    def transform(self, df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """
        转换数据为特征矩阵(训练阶段:分离特征和标签)

        返回: (X 特征矩阵, y 标签数组)
        """
        target_column = self.feature_config['target_column']
        text_columns = self.feature_config.get('text_columns', ['title', 'content'])

        # 文本特征
        text_data = df[text_columns].fillna('').astype(str).agg(' '.join, axis=1)
        X_text = self.tfidf_vectorizer.transform(text_data).toarray()

        # 其他数值特征（强制转为 float，跳过无法转换的列）
        num_columns = self.feature_config.get('num_features', [])
        if num_columns:
            X_numeric = df[num_columns].apply(pd.to_numeric, errors='coerce').fillna(0).astype(float).values
        else:
            X_numeric = np.array([]).reshape(len(df), 0)

        # 合并特征
        X = np.hstack([X_text, X_numeric])

        # 标签
        y = self.label_encoders['target'].transform(df[target_column]) if target_column in df.columns else None

        return X, y

    def fit_transform(self, df: pd.DataFrame, target_column: str, text_columns: List[str] = None) -> Tuple[np.ndarray, np.ndarray]:
        """一步完成 fit + transform"""
        self.fit(df, target_column, text_columns)
        return self.transform(df)

    def predict_transform(self, df: pd.DataFrame) -> np.ndarray:
        """
        转换新数据的特征矩阵(预测阶段)

        仅使用已训练的 transformer,不更新内部状态
        """
        text_columns = self.feature_config.get('text_columns', ['title', 'content'])
        text_data = df[text_columns].fillna('').astype(str).agg(' '.join, axis=1)
        X_text = self.tfidf_vectorizer.transform(text_data).toarray()

        num_columns = self.feature_config.get('num_features', [])
        if num_columns:
            X_numeric = df[num_columns].apply(pd.to_numeric, errors='coerce').fillna(0).astype(float).values
        else:
            X_numeric = np.array([]).reshape(len(df), 0)

        return np.hstack([X_text, X_numeric])

    def save_config(self, filepath: str):
        """保存特征配置到文件（所有值转为原生 Python 类型）"""
        def _n(obj):
            """递归转 numpy 为原生类型"""
            if isinstance(obj, dict):
                return {k: _n(v) for k, v in obj.items()}
            if isinstance(obj, (list, tuple)):
                return [_n(v) for v in obj]
            if hasattr(obj, 'item'):
                try:
                    return obj.item()
                except Exception:
                    pass
            return obj

        vocab_native = _n(self.tfidf_vectorizer.vocabulary_)
        config = {
            'vocabulary': vocab_native,
            'feature_config': _n(self.feature_config),
            'label_classes': list(self.label_encoders['target'].classes_) if 'target' in self.label_encoders else [],
            'vocab_size': int(self.vocab_size),
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        logger.info(f"特征配置已保存: {filepath}")

    def load_config(self, filepath: str):
        """从文件加载特征配置"""
        with open(filepath, 'r', encoding='utf-8') as f:
            config = json.load(f)

        self.tfidf_vectorizer = TfidfVectorizer(
            max_features=5000,
            ngram_range=(1, 2),
            min_df=2,
            max_df=0.95,
            sublinear_tf=True,
        )
        self.tfidf_vectorizer.vocabulary_ = config['vocabulary']
        self.feature_config = config['feature_config']
        self.vocab_size = config['vocab_size']

        if 'label_classes' in config:
            le = LabelEncoder()
            le.classes_ = np.array(config['label_classes'])
            self.label_encoders['target'] = le

        logger.info(f"特征配置已加载: {filepath}")


class DataSplitter:
    """
    数据集划分器

    提供:
    1. 分层抽样划分(保证类别分布一致)
    2. K折交叉验证划分
    """

    @staticmethod
    def train_test_split_stratified(
        X: np.ndarray, y: np.ndarray,
        test_size: float = 0.2,
        random_state: int = 42
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """
        分层抽样划分训练集/测试集

        参数:
            X: 特征矩阵
            y: 标签数组
            test_size: 测试集比例(默认20%)
            random_state: 随机种子

        返回:
            (X_train, X_test, y_train, y_test)
        """
        X_train, X_test, y_train, y_test = train_test_split(
            X, y,
            test_size=test_size,
            random_state=random_state,
            stratify=y  # 分层抽样
        )
        logger.info(
            f"数据划分完成: 训练集 {len(X_train)} 条,测试集 {len(X_test)} 条,"
            f"类别分布 - 训练集: {np.bincount(y_train)},测试集: {np.bincount(y_test)}"
        )
        return X_train, X_test, y_train, y_test

    @staticmethod
    def k_fold_split(
        X: np.ndarray, y: np.ndarray,
        n_splits: int = 5,
        random_state: int = 42
    ) -> List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
        """
        K折交叉验证划分

        返回: [(X_train, X_test, y_train, y_test), ...] 共 n_splits 个
        """
        kfold = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
        splits = []
        for train_idx, test_idx in kfold.split(X, y):
            X_train, X_test = X[train_idx], X[test_idx]
            y_train, y_test = y[train_idx], y[test_idx]
            splits.append((X_train, X_test, y_train, y_test))

        logger.info(f"K折划分完成: {n_splits} 折,每折训练集约 {len(X) * (n_splits-1) // n_splits} 条")
        return splits


class TextPreprocessor:
    """
    文本预处理器

    处理步骤:
    1. 全角转半角
    2. 去除特殊字符
    3. 去除停用词
    4. 统一空格
    """

    # 中文停用词表(常用词)
    STOPWORDS = set([
        '的', '了', '在', '是', '我', '有', '和', '就', '不', '人', '都', '一', '一个',
        '上', '也', '很', '到', '说', '要', '去', '你', '会', '着', '没有', '看', '好',
        '自己', '这', '那', '它', '们', '中', '为', '与', '对', '以', '可', '等', '于',
        '及', '或', '其', '所', '从', '而', '但', '把', '被', '让', '给', '用', '将',
    ])

    def __init__(self):
        self.patterns = [
            (r'[\u3000\s]+', ' '),  # 统一空格
            (r'[^\w\s\u4e00-\u9fa5]', ''),  # 去除特殊字符(保留中文、英文、数字)
        ]

    def preprocess(self, text: str) -> str:
        """
        文本预处理

        参数:
            text: 原始文本

        返回:
            处理后的文本
        """
        if not text or not isinstance(text, str):
            return ''

        # 转小写
        text = text.lower()

        # 去除停用词
        words = []
        for word in text.split():
            if word not in self.STOPWORDS and len(word) > 1:
                words.append(word)

        return ' '.join(words)

    def batch_preprocess(self, texts: List[str]) -> List[str]:
        """批量预处理"""
        return [self.preprocess(t) for t in texts]


def load_training_data(
    queryset,
    text_columns: List[str] = None,
    target_column: str = 'ledger_type',
    min_samples_per_class: int = 5
) -> pd.DataFrame:
    """
    从 Django QuerySet 加载训练数据

    参数:
        queryset: 台账 QuerySet
        text_columns: 文本特征列
        target_column: 目标变量列名
        min_samples_per_class: 每个类别的最少样本数(低于此数的类别将被过滤)

    返回:
        清洗后的 DataFrame
    """
    from ledger.serializers import LedgerSerializer

    text_columns = text_columns or ['title', 'content']

    # 序列化
    serializer = LedgerSerializer(queryset, many=True)
    df = pd.DataFrame(serializer.data)

    # 过滤无标签数据
    df = df[df[target_column].notna() & (df[target_column] != '')]

    # 过滤样本数过少的类别
    if min_samples_per_class > 1:
        class_counts = df[target_column].value_counts()
        valid_classes = class_counts[class_counts >= min_samples_per_class].index
        df = df[df[target_column].isin(valid_classes)]

        removed_classes = set(class_counts[class_counts < min_samples_per_class].index)
        if removed_classes:
            logger.warning(f"过滤了样本数过少的类别: {removed_classes}")

    # 填充空值
    for col in text_columns:
        if col in df.columns:
            df[col] = df[col].fillna('').astype(str)

    # 合并文本列
    df['_combined_text'] = df[text_columns].agg(' '.join, axis=1)

    logger.info(f"训练数据加载完成: {len(df)} 条,类别数: {df[target_column].nunique()}")
    return df


def extract_features_for_prediction(ledger_data: Dict) -> pd.DataFrame:
    """
    为预测提取单条台账特征

    参数:
        ledger_data: 台账数据字典

    返回:
        特征 DataFrame
    """
    return pd.DataFrame([{
        'title': ledger_data.get('title', ''),
        'content': ledger_data.get('content', ''),
        'ledger_type': ledger_data.get('ledger_type', ''),
        'dept': ledger_data.get('dept', ''),
        'priority': ledger_data.get('priority', 3),
        'risk_level': ledger_data.get('risk_level', 0),
    }])
