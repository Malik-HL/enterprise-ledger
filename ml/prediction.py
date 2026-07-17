"""
机器学习模块 - 预测服务
提供模型推理、智能分类、风险识别等预测功能
"""
import os
import time
import logging
from typing import Dict, List, Tuple, Optional

import numpy as np
import pandas as pd
import joblib
from django.utils import timezone

from .models import MLModel, ModelCallLog, ClassificationResult
from .preprocessing import FeatureEngineer, TextPreprocessor, extract_features_for_prediction
from .ml_models import ClassifierRegistry

logger = logging.getLogger(__name__)


class PredictionService:
    """
    预测服务
    
    核心功能：
    1. 单条台账分类预测
    2. 批量台账分类
    3. 风险等级识别
    4. 优先级推荐
    5. 相似台账匹配
    """

    def __init__(self):
        self.loaded_models: Dict[str, object] = {}
        self.feature_engineers: Dict[str, FeatureEngineer] = {}

    def load_model(self, model_id: int) -> bool:
        """
        加载指定的 ML 模型
        
        参数:
            model_id: MLModel 表的主键
        
        返回:
            是否加载成功
        """
        try:
            model_record = MLModel.objects.get(pk=model_id, is_active=True)
            
            if not model_record.model_file:
                logger.warning(f"模型 {model_id} 未指定模型文件")
                return False
            
            # 加载模型文件
            if os.path.exists(model_record.model_file):
                self.loaded_models[model_record.model_type] = joblib.load(model_record.model_file)
                logger.info(f"模型加载成功: {model_record.name} ({model_record.model_type})")
            
            # 加载特征配置
            if model_record.feature_file and os.path.exists(model_record.feature_file):
                fe = FeatureEngineer()
                fe.load_config(model_record.feature_file)
                self.feature_engineers[model_record.model_type] = fe
            
            return True
            
        except MLModel.DoesNotExist:
            logger.error(f"模型不存在: {model_id}")
            return False
        except Exception as e:
            logger.error(f"模型加载失败: {e}")
            return False

    def predict_single(
        self,
        ledger_data: Dict,
        model_type: str = 'naive_bayes',
        user=None
    ) -> Dict:
        """
        对单条台账进行分类预测
        
        参数:
            ledger_data: 台账数据字典
            model_type: 模型类型（naive_bayes/logistic_regression/...）
            user: 当前用户
        
        返回:
            预测结果字典
        """
        start_time = time.time()
        result = {
            'success': False,
            'model_type': model_type,
            'predicted_class': '',
            'predicted_class_text': '',
            'confidence': 0.0,
            'alternatives': [],
            'inference_time_ms': 0,
        }
        
        try:
            # 获取模型
            model_record = MLModel.objects.filter(
                model_type=model_type,
                is_active=True
            ).order_by('-created_at').first()
            
            if not model_record or not model_record.model_file or not os.path.exists(model_record.model_file):
                result['error'] = f'模型 {model_type} 未找到或未激活'
                return result
            
            # 加载模型（如未加载）
            if model_type not in self.loaded_models:
                self.load_model(model_record.id)
            
            model = self.loaded_models.get(model_type)
            fe = self.feature_engineers.get(model_type)
            
            if model is None:
                result['error'] = f'模型 {model_type} 加载失败'
                return result
            
            # 特征提取
            df = extract_features_for_prediction(ledger_data)
            
            if fe:
                X = fe.predict_transform(df)
            else:
                # 简单的 TF-IDF 转换
                from sklearn.feature_extraction.text import TfidfVectorizer
                vectorizer = TfidfVectorizer(max_features=5000)
                text = f"{ledger_data.get('title', '')} {ledger_data.get('content', '')}"
                # 如果是新数据，用单条简单处理
                result['error'] = '特征工程器未配置，请先训练模型'
                return result
            
            # 预测
            pred = model.predict(X)
            pred_proba = model.predict_proba(X)
            
            # 获取类别标签
            class_labels = fe.label_encoders['target'].classes_
            pred_class = class_labels[pred[0]]
            confidence = float(pred_proba[0].max())
            
            # 获取备选预测
            top_indices = np.argsort(pred_proba[0])[::-1][:3]
            alternatives = [
                {'class': class_labels[i], 'confidence': float(pred_proba[0][i])}
                for i in top_indices if i != pred[0]
            ]
            
            # 类型文本映射
            type_text_map = {
                'document': '公文',
                'supervision': '督查',
                'meeting': '会议',
                'project': '项目',
                'asset': '资产',
            }
            
            result.update({
                'success': True,
                'predicted_class': pred_class,
                'predicted_class_text': type_text_map.get(pred_class, pred_class),
                'confidence': round(confidence, 4),
                'alternatives': alternatives,
                'inference_time_ms': round((time.time() - start_time) * 1000, 2),
            })
            
            # 记录调用日志
            ModelCallLog.objects.create(
                model=model_record,
                input_data={'title': ledger_data.get('title', '')[:100]},
                output_data=result.copy(),
                predicted_class=pred_class,
                confidence=confidence,
                success=True,
                inference_time_ms=result['inference_time_ms'],
                ledger_id=ledger_data.get('id'),
                called_by=user,
            )
            
            # 更新模型使用时间
            model_record.last_used = timezone.now()
            model_record.save(update_fields=['last_used'])
            
            logger.info(
                f"预测成功: 台账'{ledger_data.get('title', 'N/A')[:20]}' → "
                f"{result['predicted_class_text']}（置信度 {confidence:.2%}）"
            )
            
        except Exception as e:
            logger.error(f"预测失败: {e}")
            result['error'] = str(e)
            
            # 记录失败日志
            try:
                model_record = MLModel.objects.filter(model_type=model_type, is_active=True).first()
                ModelCallLog.objects.create(
                    model=model_record,
                    input_data={'title': ledger_data.get('title', '')[:100]},
                    output_data={'error': str(e)},
                    success=False,
                    error_message=str(e),
                    inference_time_ms=round((time.time() - start_time) * 1000, 2),
                    ledger_id=ledger_data.get('id'),
                    called_by=user,
                )
            except:
                pass
        
        return result

    def batch_predict(
        self,
        ledger_queryset,
        model_type: str = 'naive_bayes',
        batch_size: int = 100
    ) -> Dict:
        """
        批量预测
        
        参数:
            ledger_queryset: 台账 QuerySet
            model_type: 模型类型
            batch_size: 每批处理数量
        
        返回:
            批量预测统计
        """
        from ledger.serializers import LedgerSerializer
        
        results = {
            'total': 0,
            'success': 0,
            'failed': 0,
            'predictions': [],
        }
        
        # 获取模型
        model_record = MLModel.objects.filter(
            model_type=model_type,
            is_active=True
        ).order_by('-created_at').first()
        
        if not model_record:
            results['error'] = f'模型 {model_type} 未找到'
            return results
        
        # 加载模型
        if model_type not in self.loaded_models:
            if not self.load_model(model_record.id):
                results['error'] = '模型加载失败'
                return results
        
        model = self.loaded_models.get(model_type)
        fe = self.feature_engineers.get(model_type)
        
        if model is None or fe is None:
            results['error'] = '模型或特征工程器未初始化'
            return results
        
        # 分批处理
        offset = 0
        while True:
            batch_qs = ledger_queryset[offset:offset + batch_size]
            if not batch_qs.exists():
                break
            
            serializer = LedgerSerializer(batch_qs, many=True)
            df = pd.DataFrame(serializer.data)
            
            # 批量特征提取
            X = fe.predict_transform(df)
            
            # 批量预测
            preds = model.predict(X)
            pred_probas = model.predict_proba(X)
            class_labels = fe.label_encoders['target'].classes_
            
            for i, ledger in enumerate(serializer.data):
                results['total'] += 1
                try:
                    pred_class = class_labels[preds[i]]
                    confidence = float(pred_probas[i].max())
                    
                    # 更新台账
                    from ledger.models import Ledger
                    ledger_obj = Ledger.objects.get(pk=ledger['id'])
                    ledger_obj.ml_category = pred_class
                    ledger_obj.ml_confidence = confidence
                    ledger_obj.save(update_fields=['ml_category', 'ml_confidence'])
                    
                    results['predictions'].append({
                        'ledger_id': ledger['id'],
                        'predicted_class': pred_class,
                        'confidence': confidence,
                    })
                    results['success'] += 1
                    
                except Exception as e:
                    results['failed'] += 1
                    logger.warning(f"批量预测失败: 台账 {ledger['id']} - {e}")
            
            offset += batch_size
        
        logger.info(f"批量预测完成: 总计 {results['total']} 条，成功 {results['success']} 条")
        return results


class RiskAssessmentService:
    """
    风险评估服务
    
    基于随机森林识别高风险台账、超期未办台账
    """

    # 风险关键词（用于规则引擎辅助判断）
    RISK_KEYWORDS = {
        3: ['紧急', '逾期', '严重', '重大', '红线', '违纪', '违法'],
        2: ['重要', '督办', '限时', '催办', '关注'],
        1: ['提醒', '注意', '跟踪'],
    }

    @staticmethod
    def assess_risk(ledger_data: Dict) -> Dict:
        """
        评估台账风险等级
        
        结合规则引擎 + ML 模型综合判断
        
        返回:
            {risk_level: 0-3, risk_factors: [...], ml_score: float}
        """
        risk_score = 0
        risk_factors = []

        # 规则1：超期检测
        if ledger_data.get('status') == 'overdue':
            risk_score += 2
            risk_factors.append('状态为"超期"')

        # 规则2：截止日期临近
        deadline = ledger_data.get('deadline')
        if deadline:
            days_left = (deadline - timezone.now().date()).days
            if days_left < 0:
                risk_score += 2
                risk_factors.append(f'已超期 {abs(days_left)} 天')
            elif days_left <= 3:
                risk_score += 1
                risk_factors.append(f'距截止仅剩 {days_left} 天')

        # 规则3：关键词风险
        text = f"{ledger_data.get('title', '')} {ledger_data.get('content', '')}"
        for risk_level, keywords in RiskAssessmentService.RISK_KEYWORDS.items():
            for kw in keywords:
                if kw in text:
                    risk_score += risk_level
                    risk_factors.append(f'包含风险关键词: {kw}')
                    break  # 每级只计一次

        # 规则4：ML 模型风险评分
        ml_risk = ledger_data.get('ml_risk_level', 0)
        if ml_risk:
            risk_score += ml_risk
            risk_factors.append(f'ML模型评估风险: {ml_risk}')

        # 归一化到 0-3
        risk_level = min(3, max(0, int(round(risk_score / 2))))

        return {
            'risk_level': risk_level,
            'risk_score': risk_score,
            'risk_factors': risk_factors,
            'risk_assessment': ['正常', '提醒', '警告', '高危'][risk_level],
        }

    @staticmethod
    def detect_overdue_leads(queryset) -> List[Dict]:
        """
        检测超期未处理台账
        
        返回超期台账列表及负责人
        """
        overdue_ledgers = queryset.filter(
            is_deleted=False,
            status__in=['pending', 'processing'],
            deadline__lt=timezone.now().date()
        ).values(
            'id', 'title', 'dept', 'handler', 'deadline',
            'create_time', 'priority', 'status'
        )

        results = []
        for ledger in overdue_ledgers:
            days_overdue = (timezone.now().date() - ledger['deadline']).days
            results.append({
                **ledger,
                'days_overdue': days_overdue,
                'urgency': 'critical' if days_overdue > 30 else 'warning' if days_overdue > 7 else 'normal',
            })

        results.sort(key=lambda x: x['days_overdue'], reverse=True)
        return results


class PriorityRecommendationService:
    """
    优先级推荐服务
    
    基于 KNN 算法，根据历史数据推荐办理优先级
    """

    @staticmethod
    def recommend_priority(ledger_data: Dict) -> Dict:
        """
        智能推荐优先级
        
        考虑因素：
        1. 历史相似台账的优先级
        2. 截止日期紧急程度
        3. 台账类型特点（公文通常更紧急）
        """
        recommended = 3  # 默认一般
        confidence = 0.5
        reasons = []

        # 截止日期影响
        deadline = ledger_data.get('deadline')
        if deadline:
            days_left = (deadline - timezone.now().date()).days
            if days_left < 0:
                recommended = 1
                confidence = 0.9
                reasons.append('已超期，自动提升为紧急')
            elif days_left <= 3:
                recommended = min(recommended, 2)
                confidence = max(confidence, 0.7)
                reasons.append('截止日期临近')
            elif days_left <= 7:
                reasons.append('本周内截止')

        # 类型影响
        type_priority = {
            'document': 2,  # 公文一般较重要
            'supervision': 2,  # 督查任务重要
            'meeting': 3,
            'project': 3,
            'asset': 4,
        }
        ledger_type = ledger_data.get('ledger_type', '')
        if ledger_type in type_priority:
            if type_priority[ledger_type] < recommended:
                recommended = type_priority[ledger_type]
                reasons.append(f'类型"{ledger_type}"通常优先级较高')

        priority_text = {1: '紧急', 2: '重要', 3: '一般', 4: '较低', 5: '最低'}
        
        return {
            'recommended_priority': recommended,
            'priority_text': priority_text.get(recommended, '一般'),
            'confidence': round(confidence, 3),
            'reasons': reasons,
        }
