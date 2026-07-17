"""
机器学习模块 - ML 模型定义与注册
集成多种分类算法，统一接口管理

算法选型依据：
1. 朴素贝叶斯 (Naive Bayes)
   - 优点：速度快，适合多分类，对文本分类效果好，可解释性强
   - 适用：台账类型自动分类（公文/督查/会议/项目/资产）
   
2. 逻辑回归 (Logistic Regression)
   - 优点：可解释性强，可输出概率，适合二分类/多分类
   - 适用：办结风险二分类预判（正常/高风险）
   
3. 决策树 (Decision Tree)
   - 优点：可视化，直观可解释，处理非线性关系
   - 缺点：容易过拟合
   - 适用：多特征综合研判
   
4. 随机森林 (Random Forest)
   - 优点：抗过拟合，准确率高，能处理高维数据
   - 适用：高风险台账识别、超期未办台账检测
   
5. K近邻 (KNN)
   - 优点：简单，无需训练，对小数据集效果好
   - 缺点：预测慢，高维数据效果差
   - 适用：历史相似台账匹配、优先级推荐
"""
import os
import time
import logging
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass

import numpy as np
from sklearn.naive_bayes import MultinomialNB, ComplementNB
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.neighbors import KNeighborsClassifier
from sklearn.model_selection import cross_val_score, GridSearchCV
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score,
    classification_report, confusion_matrix, roc_auc_score
)
import joblib

logger = logging.getLogger(__name__)


@dataclass
class ModelMetrics:
    """模型评估指标数据结构"""
    accuracy: float
    precision: float
    recall: float
    f1: float
    auc: float
    confusion_mat: np.ndarray
    classification_rep: str
    cross_val_scores: List[float]


class ClassifierRegistry:
    """
    分类器注册表
    
    统一管理所有分类模型，提供标准化的训练/预测接口
    """

    # 注册可用分类器
    REGISTRY: Dict[str, Dict] = {
        'naive_bayes': {
            'class': MultinomialNB,
            'default_params': {'alpha': 1.0},
            'description': '朴素贝叶斯分类器 - 适合文本分类',
            'purpose': '台账类型分类',
            'color': '#5470C6',  # 蓝色
        },
        'complement_nb': {
            'class': ComplementNB,
            'default_params': {'alpha': 1.0},
            'description': '补码朴素贝叶斯 - 适合类别不均衡数据',
            'purpose': '台账类型分类（不均衡）',
            'color': '#73C0DE',
        },
        'logistic_regression': {
            'class': LogisticRegression,
            'default_params': {
                'max_iter': 1000,
                'multi_class': 'multinomial',
                'solver': 'lbfgs',
                'C': 1.0,
            },
            'description': '逻辑回归 - 可输出概率，可解释性强',
            'purpose': '风险二分类、办结预测',
            'color': '#91CC75',  # 绿色
        },
        'decision_tree': {
            'class': DecisionTreeClassifier,
            'default_params': {
                'max_depth': 10,
                'min_samples_split': 5,
                'min_samples_leaf': 2,
                'random_state': 42,
            },
            'description': '决策树 - 可视化直观的分类规则',
            'purpose': '多特征综合研判',
            'color': '#FAC858',  # 黄色
        },
        'random_forest': {
            'class': RandomForestClassifier,
            'default_params': {
                'n_estimators': 100,
                'max_depth': 15,
                'min_samples_split': 5,
                'random_state': 42,
                'n_jobs': -1,
            },
            'description': '随机森林 - 准确率高，抗过拟合',
            'purpose': '高风险台账识别、超期检测',
            'color': '#EE6666',  # 红色
        },
        'gradient_boosting': {
            'class': GradientBoostingClassifier,
            'default_params': {
                'n_estimators': 100,
                'max_depth': 5,
                'learning_rate': 0.1,
                'random_state': 42,
            },
            'description': '梯度提升树 - 高精度预测',
            'purpose': '风险等级预测',
            'color': '#FF9F7F',
        },
        'knn': {
            'class': KNeighborsClassifier,
            'default_params': {
                'n_neighbors': 5,
                'weights': 'distance',
                'metric': 'cosine',
                'n_jobs': -1,
            },
            'description': 'K近邻 - 基于相似度的分类',
            'purpose': '相似台账匹配、优先级推荐',
            'color': '#7262FD',  # 紫色
        },
    }

    @classmethod
    def list_models(cls) -> List[Dict]:
        """列出所有注册的模型"""
        return [
            {
                'id': key,
                'description': info['description'],
                'purpose': info['purpose'],
                'color': info['color'],
                'default_params': info['default_params'],
            }
            for key, info in cls.REGISTRY.items()
        ]

    @classmethod
    def get_model(cls, model_id: str, **params):
        """
        获取分类器实例
        
        参数:
            model_id: 模型标识符
            **params: 覆盖默认参数的配置
        """
        if model_id not in cls.REGISTRY:
            raise ValueError(f"未知的模型类型: {model_id}，可用: {list(cls.REGISTRY.keys())}")
        
        model_info = cls.REGISTRY[model_id]
        model_class = model_info['class']
        
        # 合并参数
        default_params = model_info['default_params'].copy()
        default_params.update(params)
        
        return model_class(**default_params)

    @classmethod
    def get_model_info(cls, model_id: str) -> Dict:
        """获取模型信息"""
        return cls.REGISTRY.get(model_id, {})


class ModelTrainer:
    """
    模型训练器
    
    提供标准化的训练流程：
    1. 模型初始化
    2. 训练集训练
    3. 测试集评估
    4. K折交叉验证
    5. 模型保存
    """

    def __init__(self, model_id: str, model_params: Dict = None):
        """
        初始化训练器
        
        参数:
            model_id: 模型类型标识符
            model_params: 模型超参数
        """
        self.model_id = model_id
        self.model_params = model_params or {}
        self.model = ClassifierRegistry.get_model(model_id, **self.model_params)
        self.metrics: Optional[ModelMetrics] = None

    def train(
        self, X_train: np.ndarray, y_train: np.ndarray,
        X_test: np.ndarray, y_test: np.ndarray,
        cv_folds: int = 5
    ) -> Dict:
        """
        训练模型并评估
        
        参数:
            X_train, y_train: 训练数据
            X_test, y_test: 测试数据
            cv_folds: 交叉验证折数
        
        返回:
            训练结果字典
        """
        start_time = time.time()
        logger.info(f"开始训练模型: {self.model_id}，训练集 {len(X_train)} 条，测试集 {len(X_test)} 条")
        
        try:
            # 训练
            self.model.fit(X_train, y_train)
            train_time = time.time() - start_time
            
            # 预测
            y_pred = self.model.predict(X_test)
            y_pred_proba = self.model.predict_proba(X_test) if hasattr(self.model, 'predict_proba') else None
            
            # 计算评估指标
            accuracy = accuracy_score(y_test, y_pred)
            precision = precision_score(y_test, y_pred, average='weighted', zero_division=0)
            recall = recall_score(y_test, y_pred, average='weighted', zero_division=0)
            f1 = f1_score(y_test, y_pred, average='weighted', zero_division=0)
            
            # AUC（多分类使用 one-vs-rest）
            auc = 0.0
            if y_pred_proba is not None and len(np.unique(y_test)) == 2:
                try:
                    auc = roc_auc_score(y_test, y_pred_proba[:, 1])
                except:
                    pass
            
            # 混淆矩阵
            conf_mat = confusion_matrix(y_test, y_pred)
            
            # 分类报告
            class_rep = classification_report(y_test, y_pred, zero_division=0)
            
            # 交叉验证
            cv_scores = cross_val_score(self.model, X_train, y_train, cv=cv_folds, scoring='accuracy')
            
            # 保存指标
            self.metrics = ModelMetrics(
                accuracy=accuracy,
                precision=precision,
                recall=recall,
                f1=f1,
                auc=auc,
                confusion_mat=conf_mat,
                classification_rep=class_rep,
                cross_val_scores=cv_scores.tolist(),
            )
            
            result = {
                'success': True,
                'model_id': self.model_id,
                'train_samples': len(X_train),
                'test_samples': len(X_test),
                'train_time_seconds': round(train_time, 2),
                'metrics': {
                    'accuracy': round(accuracy, 4),
                    'precision': round(precision, 4),
                    'recall': round(recall, 4),
                    'f1_score': round(f1, 4),
                    'auc': round(auc, 4),
                    'confusion_matrix': conf_mat.tolist(),
                    'classification_report': class_rep,
                    'cv_mean': round(cv_scores.mean(), 4),
                    'cv_std': round(cv_scores.std(), 4),
                    'cv_scores': cv_scores.tolist(),
                }
            }
            
            logger.info(
                f"模型训练完成: {self.model_id}，准确率={accuracy:.4f}，"
                f"F1={f1:.4f}，交叉验证均值={cv_scores.mean():.4f}±{cv_scores.std():.4f}，"
                f"耗时={train_time:.2f}秒"
            )
            return result
            
        except Exception as e:
            logger.error(f"模型训练失败: {e}")
            return {
                'success': False,
                'model_id': self.model_id,
                'error': str(e),
            }

    def save(self, filepath: str):
        """保存训练好的模型"""
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        joblib.dump(self.model, filepath)
        logger.info(f"模型已保存: {filepath}")

    def load(self, filepath: str):
        """加载模型"""
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"模型文件不存在: {filepath}")
        self.model = joblib.load(filepath)
        logger.info(f"模型已加载: {filepath}")


class ModelComparator:
    """
    模型对比器
    
    训练多个模型并对比效果，输出可视化对比报告
    """

    def __init__(self):
        self.results: Dict[str, Dict] = {}
        self.best_model_id: Optional[str] = None

    def compare(
        self,
        X_train: np.ndarray, y_train: np.ndarray,
        X_test: np.ndarray, y_test: np.ndarray,
        model_ids: List[str] = None,
        cv_folds: int = 5
    ) -> Dict:
        """
        对比多个模型
        
        参数:
            model_ids: 要对比的模型列表，默认全部
        
        返回:
            对比结果
        """
        model_ids = model_ids or list(ClassifierRegistry.REGISTRY.keys())
        
        for model_id in model_ids:
            if model_id not in ClassifierRegistry.REGISTRY:
                logger.warning(f"跳过未知模型: {model_id}")
                continue
            
            logger.info(f"训练对比模型: {model_id}")
            trainer = ModelTrainer(model_id)
            result = trainer.train(X_train, y_train, X_test, y_test, cv_folds)
            self.results[model_id] = result
            
            if result.get('success'):
                if self.best_model_id is None:
                    self.best_model_id = model_id
                elif result['metrics']['accuracy'] > self.results[self.best_model_id]['metrics']['accuracy']:
                    self.best_model_id = model_id
        
        return {
            'results': self.results,
            'best_model_id': self.best_model_id,
            'best_metrics': self.results.get(self.best_model_id, {}).get('metrics', {}) if self.best_model_id else {},
        }

    def generate_comparison_table(self) -> List[Dict]:
        """生成模型对比表格"""
        table = []
        for model_id, result in self.results.items():
            if not result.get('success'):
                continue
            metrics = result['metrics']
            model_info = ClassifierRegistry.get_model_info(model_id)
            table.append({
                'model_id': model_id,
                'model_name': model_info.get('description', model_id),
                'purpose': model_info.get('purpose', ''),
                'color': model_info.get('color', '#888'),
                'accuracy': metrics['accuracy'],
                'precision': metrics['precision'],
                'recall': metrics['recall'],
                'f1_score': metrics['f1_score'],
                'auc': metrics['auc'],
                'cv_mean': metrics['cv_mean'],
                'cv_std': metrics['cv_std'],
                'is_best': model_id == self.best_model_id,
            })
        
        # 按 F1 分数排序
        table.sort(key=lambda x: x['f1_score'], reverse=True)
        return table
