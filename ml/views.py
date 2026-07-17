"""
机器学习模块 - 视图逻辑
提供模型训练、评估、管理、预测等页面和接口
"""
import os
import json
import logging
import time
from datetime import datetime

from django.shortcuts import render, redirect
from django.http import JsonResponse, HttpResponse
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.conf import settings
from django.utils import timezone
from django.db.models import Avg

from ledger.models import Ledger
from .models import MLModel, ModelTrainingRecord, ModelCallLog, ClassificationResult
from .preprocessing import FeatureEngineer, DataSplitter, load_training_data
from .ml_models import ClassifierRegistry, ModelTrainer, ModelComparator
from .prediction import PredictionService, RiskAssessmentService, PriorityRecommendationService

logger = logging.getLogger(__name__)


@login_required
def ml_index(request):
    """ML模块首页"""
    # 模型统计
    total_models = MLModel.objects.count()
    active_models = MLModel.objects.filter(is_active=True).count()
    
    # 训练记录
    recent_training = ModelTrainingRecord.objects.select_related('model').order_by('-started_at')[:10]
    
    # 调用统计
    total_calls = ModelCallLog.objects.count()
    today_calls = ModelCallLog.objects.filter(
        called_at__date=timezone.now().date()
    ).count()
    
    # 性能统计
    avg_inference_time = ModelCallLog.objects.filter(
        success=True
    ).aggregate(avg=Avg('inference_time_ms'))['avg'] or 0

    # 注册模型列表
    available_models = ClassifierRegistry.list_models()

    context = {
        'page_title': '智能分类管理',
        'total_models': total_models,
        'active_models': active_models,
        'recent_training': recent_training,
        'total_calls': total_calls,
        'today_calls': today_calls,
        'avg_inference_time': round(avg_inference_time, 2),
        'available_models': available_models,
    }
    return render(request, 'ml/index.html', context)


@login_required
def model_list(request):
    """模型列表"""
    queryset = MLModel.objects.all().order_by('-is_active', '-created_at')
    
    # 分页
    paginator = Paginator(queryset, 15)
    page = request.GET.get('page', 1)
    try:
        models = paginator.page(page)
    except:
        models = paginator.page(1)

    context = {
        'models': models,
        'page_title': '模型管理',
    }
    return render(request, 'ml/model_list.html', context)


@login_required
def model_train(request):
    """模型训练页面"""
    if request.method == 'POST':
        return _train_model(request)
    
    # 获取可用模型
    available_models = ClassifierRegistry.list_models()
    
    # 已有模型列表
    trained_models = MLModel.objects.filter(is_active=True).values_list('model_type', flat=True)
    
    # 最近训练记录（分页）
    from django.core.paginator import Paginator
    records_qs = ModelTrainingRecord.objects.select_related('model').order_by('-started_at')
    paginator = Paginator(records_qs, 10)
    page = request.GET.get('page', 1)
    try:
        training_records = paginator.page(page)
    except:
        training_records = paginator.page(1)
    
    context = {
        'page_title': '模型训练',
        'available_models': available_models,
        'trained_models': list(trained_models),
        'training_records': training_records,
    }
    return render(request, 'ml/train.html', context)


def _train_model(request):
    """执行模型训练"""
    try:
        model_type = request.POST.get('model_type')
        purpose = request.POST.get('purpose', 'type_classification')
        note = request.POST.get('note', '')
        
        if not model_type:
            return JsonResponse({'code': 1, 'msg': '请选择模型类型'})
        
        # 检查模型是否在注册表中
        if model_type not in ClassifierRegistry.REGISTRY:
            return JsonResponse({'code': 1, 'msg': f'不支持的模型类型: {model_type}'})
        
        # 获取训练数据
        queryset = Ledger.objects.filter(
            is_deleted=False,
            ledger_type__in=['document', 'supervision', 'meeting', 'project', 'asset']
        )
        
        if queryset.count() < 50:
            return JsonResponse({'code': 1, 'msg': f'训练数据不足，请先导入至少50条台账数据'})
        
        # 加载数据
        df = load_training_data(queryset)
        
        if len(df) < 30:
            return JsonResponse({'code': 1, 'msg': '有效训练数据不足30条'})
        
        # 特征工程
        fe = FeatureEngineer()
        X, y = fe.fit_transform(df, target_column='ledger_type')
        
        # 数据划分
        X_train, X_test, y_train, y_test = DataSplitter.train_test_split_stratified(
            X, y, test_size=0.2, random_state=42
        )
        
        # 训练模型
        trainer = ModelTrainer(model_type)
        result = trainer.train(X_train, y_train, X_test, y_test, cv_folds=5)
        
        if not result.get('success'):
            return JsonResponse({'code': 1, 'msg': f"训练失败: {result.get('error', '未知错误')}"})
        
        # 保存模型文件
        model_dir = settings.MODEL_FILE_PATH
        os.makedirs(model_dir, exist_ok=True)
        
        timestamp = timezone.now().strftime('%Y%m%d%H%M%S')
        model_filename = f'{model_type}_{timestamp}.pkl'
        model_path = os.path.join(model_dir, model_filename)
        trainer.save(model_path)
        
        # 保存特征配置
        feature_filename = f'{model_type}_{timestamp}_features.json'
        feature_path = os.path.join(model_dir, feature_filename)
        fe.save_config(feature_path)
        
        # 注册模型到数据库（所有指标都转为原生类型，避 SQLite/ORM 对 np.* 的序列化问题）
        model_info = ClassifierRegistry.get_model_info(model_type)
        ml_model = MLModel.objects.create(
            name=f'{model_info.get("description", model_type)} - {timestamp}',
            model_type=model_type,
            purpose=purpose,
            version=timestamp,
            model_file=model_path,
            feature_file=feature_path,
            accuracy=float(result['metrics']['accuracy']),
            precision=float(result['metrics']['precision']),
            recall=float(result['metrics']['recall']),
            f1_score=float(result['metrics']['f1_score']),
            train_samples=int(result['train_samples']),
            test_samples=int(result['test_samples']),
            is_active=True,
            created_by=request.user,
        )
        
        # 记录训练历史（confusion_matrix 中含 np.int64，需转为原生类型才能被 JSONField 序列化）
        def _to_native(obj):
            """递归将 numpy / numpy scalar 转为原生 Python 类型，避免 JSONField 序列化失败"""
            if isinstance(obj, dict):
                return {k: _to_native(v) for k, v in obj.items()}
            if isinstance(obj, (list, tuple)):
                return [_to_native(v) for v in obj]
            if hasattr(obj, 'item'):  # numpy scalar
                try:
                    return obj.item()
                except (AttributeError, ValueError):
                    pass
            if type(obj).__name__ in ('int64', 'int32', 'float64', 'float32', 'bool_'):
                try:
                    return obj.item() if hasattr(obj, 'item') else obj
                except Exception:
                    return obj
            return obj

        cm_native = _to_native(result['metrics']['confusion_matrix'])
        ModelTrainingRecord.objects.create(
            model=ml_model,
            config={'model_type': model_type, 'purpose': purpose},
            status='completed',
            train_accuracy=float(result['metrics']['accuracy']),
            test_accuracy=float(result['metrics']['accuracy']),
            test_precision=float(result['metrics']['precision']),
            test_recall=float(result['metrics']['recall']),
            test_f1=float(result['metrics']['f1_score']),
            confusion_matrix=cm_native,
            started_at=timezone.now(),
            completed_at=timezone.now(),
            duration_seconds=int(result['train_time_seconds']),
            note=note,
        )
        
        logger.info(f"模型训练成功: {model_type}, 准确率: {result['metrics']['accuracy']:.4f}")

        def _f(v):
            """numpy / native 转 float"""
            try:
                return float(v)
            except (TypeError, ValueError):
                return 0.0

        def _i(v):
            """numpy / native 转 int"""
            try:
                return int(v)
            except (TypeError, ValueError):
                return 0

        return JsonResponse({
            'code': 0,
            'msg': '训练成功',
            'data': {
                'model_id': ml_model.id,
                'accuracy': _f(result['metrics'].get('accuracy', 0)),
                'precision': _f(result['metrics'].get('precision', 0)),
                'recall': _f(result['metrics'].get('recall', 0)),
                'f1_score': _f(result['metrics'].get('f1_score', 0)),
                'train_samples': _i(result.get('train_samples', 0)),
                'test_samples': _i(result.get('test_samples', 0)),
                'duration_seconds': _i(result.get('train_time_seconds', 0)),
            }
        })
        
    except MemoryError:
        return JsonResponse({'code': 1, 'msg': '内存不足，请减少训练数据量或分批训练'})
    except Exception as e:
        logger.error(f"模型训练异常: {e}")
        return JsonResponse({'code': 1, 'msg': f'训练异常: {str(e)}'})


@login_required
def model_evaluate(request):
    """模型评估页面"""
    if request.method == 'POST':
        return _evaluate_model(request)
    
    # 获取所有活跃模型
    models = MLModel.objects.filter(is_active=True).order_by('-created_at')
    
    # 获取最新训练记录（用于指标展示）
    latest_record = ModelTrainingRecord.objects.filter(
        model__in=models
    ).select_related('model').order_by('-started_at').first()
    
    # 获取所有评估记录（分页）
    records_qs = ModelTrainingRecord.objects.select_related('model').order_by('-started_at')
    paginator = Paginator(records_qs, 15)
    page = request.GET.get('page', 1)
    try:
        training_records = paginator.page(page)
    except:
        training_records = paginator.page(1)
    
    context = {
        'models': models,
        'latest_record': latest_record,
        'training_records': training_records,
        'page_title': '模型评估',
    }
    return render(request, 'ml/evaluate.html', context)


def _evaluate_model(request):
    """执行模型评估/对比"""
    try:
        model_ids = request.POST.getlist('model_ids')
        
        # 获取数据
        queryset = Ledger.objects.filter(
            is_deleted=False,
            ledger_type__in=['document', 'supervision', 'meeting', 'project', 'asset']
        )
        
        if queryset.count() < 20:
            return JsonResponse({'code': 1, 'msg': '数据不足，无法进行评估'})
        
        df = load_training_data(queryset)
        fe = FeatureEngineer()
        X, y = fe.fit_transform(df, target_column='ledger_type')
        X_train, X_test, y_train, y_test = DataSplitter.train_test_split_stratified(
            X, y, test_size=0.2, random_state=42
        )
        
        # 对比
        comparator = ModelComparator()
        compare_result = comparator.compare(
            X_train, y_train, X_test, y_test,
            model_ids=model_ids if model_ids else None,
            cv_folds=5
        )
        
        comparison_table = comparator.generate_comparison_table()
        
        return JsonResponse({
            'code': 0,
            'data': {
                'comparison': comparison_table,
                'best_model': compare_result['best_model_id'],
            }
        })
        
    except Exception as e:
        logger.error(f"模型评估失败: {e}")
        return JsonResponse({'code': 1, 'msg': f'评估失败: {str(e)}'})


@login_required
def model_predict(request):
    """单条台账预测"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    ledger_id = request.POST.get('ledger_id')
    model_type = request.POST.get('model_type', 'naive_bayes')
    
    if ledger_id:
        try:
            ledger = Ledger.objects.get(pk=ledger_id, is_deleted=False)
            ledger_data = {
                'id': ledger.id,
                'title': ledger.title,
                'content': ledger.content,
                'ledger_type': ledger.ledger_type,
                'dept': ledger.dept,
                'priority': ledger.priority,
                'risk_level': ledger.risk_level,
            }
        except Ledger.DoesNotExist:
            return JsonResponse({'code': 1, 'msg': '台账不存在'})
    else:
        # 直接传入数据
        title = request.POST.get('title', '')
        content = request.POST.get('content', '')
        if not title:
            return JsonResponse({'code': 1, 'msg': '请提供台账标题'})
        ledger_data = {
            'title': title,
            'content': content,
        }
    
    service = PredictionService()
    result = service.predict_single(ledger_data, model_type, request.user)
    
    return JsonResponse({'code': 0 if result['success'] else 1, 'data': result})


@login_required
def model_batch_predict(request):
    """批量预测"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    model_type = request.POST.get('model_type', 'naive_bayes')
    queryset = Ledger.objects.filter(is_deleted=False, ml_category='')
    
    if not queryset.exists():
        return JsonResponse({'code': 1, 'msg': '没有需要预测的台账'})
    
    service = PredictionService()
    result = service.batch_predict(queryset, model_type)
    
    return JsonResponse({'code': 0, 'data': result})


@login_required
def risk_assessment(request):
    """风险评估"""
    if request.method == 'POST':
        ledger_id = request.POST.get('ledger_id')
        
        if ledger_id:
            try:
                ledger = Ledger.objects.get(pk=ledger_id, is_deleted=False)
                ledger_data = {
                    'title': ledger.title,
                    'content': ledger.content,
                    'status': ledger.status,
                    'deadline': ledger.deadline,
                    'priority': ledger.priority,
                    'ledger_type': ledger.ledger_type,
                    'ml_risk_level': ledger.ml_risk_level,
                }
            except Ledger.DoesNotExist:
                return JsonResponse({'code': 1, 'msg': '台账不存在'})
        else:
            return JsonResponse({'code': 1, 'msg': '请提供台账ID'})
        
        result = RiskAssessmentService.assess_risk(ledger_data)
        return JsonResponse({'code': 0, 'data': result})
    
    # 获取高风险台账列表
    high_risk_ledgers = Ledger.objects.filter(
        is_deleted=False,
        risk_level__gte=2
    ).order_by('-risk_level', '-create_time')[:50]
    
    # 超期台账
    overdue_leads = RiskAssessmentService.detect_overdue_leads(Ledger.objects)
    
    context = {
        'page_title': '风险智能识别',
        'high_risk_ledgers': high_risk_ledgers,
        'overdue_leads': overdue_leads[:20],
        'high_risk_count': high_risk_ledgers.count(),
        'overdue_count': len(overdue_leads),
    }
    return render(request, 'ml/risk_assessment.html', context)


@login_required
def priority_recommend(request):
    """优先级智能推荐"""
    if request.method == 'POST':
        ledger_id = request.POST.get('ledger_id')
        
        try:
            ledger = Ledger.objects.get(pk=ledger_id, is_deleted=False)
            ledger_data = {
                'title': ledger.title,
                'content': ledger.content,
                'ledger_type': ledger.ledger_type,
                'deadline': ledger.deadline,
                'priority': ledger.priority,
            }
        except Ledger.DoesNotExist:
            return JsonResponse({'code': 1, 'msg': '台账不存在'})
        
        result = PriorityRecommendationService.recommend_priority(ledger_data)
        return JsonResponse({'code': 0, 'data': result})
    
    return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})


@login_required
def model_delete(request, pk):
    """删除模型"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    try:
        ml_model = MLModel.objects.get(pk=pk)
        
        # 删除模型文件
        if ml_model.model_file and os.path.exists(ml_model.model_file):
            os.remove(ml_model.model_file)
        if ml_model.feature_file and os.path.exists(ml_model.feature_file):
            os.remove(ml_model.feature_file)
        
        ml_model.delete()
        return JsonResponse({'code': 0, 'msg': '模型已删除'})
        
    except MLModel.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '模型不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


@login_required
def model_set_default(request, pk):
    """设置默认模型"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '仅支持POST请求'})
    
    try:
        ml_model = MLModel.objects.get(pk=pk)
        
        # 取消其他默认
        MLModel.objects.filter(is_default=True).update(is_default=False)
        
        ml_model.is_default = True
        ml_model.is_active = True
        ml_model.save()
        
        return JsonResponse({'code': 0, 'msg': '已设为默认模型'})
        
    except MLModel.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '模型不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'设置失败: {str(e)}'})
