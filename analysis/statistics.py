"""
数据分析模块 - 统计分析引擎
基于 Pandas + NumPy 实现多维度统计、趋势分析、效率评估

统计维度：
1. 基础统计：总量、分布、占比
2. 部门维度：各部门台账数量、办结率、风险排名
3. 类型维度：各类型台账分布、处理效率
4. 时间维度：同比/环比趋势、周期性分析
5. 效率分析：办结时长分布、超期率、处理时效
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

import pandas as pd
import numpy as np
from django.db.models import Count, Avg, Sum, Max, Min, Q, F
from django.utils import timezone

logger = logging.getLogger(__name__)


class StatisticsEngine:
    """
    统计分析引擎
    
    核心技术栈：
    - Pandas：数据聚合、分组、透视表
    - NumPy：数值计算、百分位数、数组操作
    - Django ORM：数据库聚合查询
    """

    def __init__(self, queryset=None):
        """
        初始化统计分析器
        
        参数:
            queryset: Django QuerySet，默认为全部台账
        """
        self.queryset = queryset
        self.df = None
        self.stats = {}

    def load_from_queryset(self, queryset):
        """从 QuerySet 加载数据"""
        from ledger.serializers import LedgerSerializer
        serializer = LedgerSerializer(queryset, many=True)
        self.df = pd.DataFrame(serializer.data)
        self.queryset = queryset

    def get_overview_stats(self) -> Dict:
        """
        基础统计概览
        
        返回:
            dict: {
                total: 总数,
                by_status: 各状态数量,
                by_type: 各类型数量,
                by_dept: 部门分布,
                risk_distribution: 风险分布
            }
        """
        if self.df is None:
            raise ValueError("请先加载数据")

        # 基础数量
        total = len(self.df)
        
        # 各状态分布
        if 'status' in self.df.columns:
            by_status = self.df['status'].value_counts().to_dict()
        else:
            by_status = {}

        # 各类型分布
        if 'ledger_type' in self.df.columns:
            by_type = self.df['ledger_type'].value_counts().to_dict()
        else:
            by_type = {}

        # 部门分布（Top 20）
        if 'dept' in self.df.columns:
            by_dept = self.df['dept'].value_counts().head(20).to_dict()
        else:
            by_dept = {}

        # 风险等级分布
        if 'risk_level' in self.df.columns:
            risk_distribution = self.df['risk_level'].value_counts().to_dict()
        else:
            risk_distribution = {}

        self.stats['overview'] = {
            'total': total,
            'by_status': by_status,
            'by_type': by_type,
            'by_dept': by_dept,
            'risk_distribution': risk_distribution,
        }
        
        return self.stats['overview']

    def get_trend_analysis(self, dimension='day', periods=12) -> Dict:
        """
        趋势分析（同比/环比）
        
        参数:
            dimension: 维度 ('day'/'week'/'month')
            periods: 分析周期数
        
        返回:
            dict: 包含当前期、上期、同比/环比增长率
        """
        if self.df is None or 'create_time' not in self.df.columns:
            return {}

        # 转换时间列
        self.df['create_time'] = pd.to_datetime(self.df['create_time'])
        
        # 设置时间索引
        df_indexed = self.df.set_index('create_time')
        
        # 按维度聚合
        freq_map = {'day': 'D', 'week': 'W', 'month': 'MS'}
        freq = freq_map.get(dimension, 'D')
        
        # 时间分组统计
        trend_data = df_indexed.resample(freq).size()
        
        # 计算同比（去年同期）
        current = trend_data.tail(periods)
        
        if dimension == 'day':
            compare_period = trend_data.tail(periods * 7).iloc[:-periods] if len(trend_data) > periods else pd.Series()
        elif dimension == 'week':
            compare_period = trend_data.tail(periods * 4).iloc[:-periods] if len(trend_data) > periods else pd.Series()
        else:
            compare_period = trend_data.tail(periods).iloc[:-periods] if len(trend_data) > periods else pd.Series()
        
        current_sum = current.sum()
        compare_sum = compare_period.sum() if len(compare_period) > 0 else 0
        
        # 计算增长率
        if compare_sum > 0:
            growth_rate = ((current_sum - compare_sum) / compare_sum) * 100
        else:
            growth_rate = 0

        return {
            'dimension': dimension,
            'periods': periods,
            'current_period_total': int(current_sum),
            'compare_period_total': int(compare_sum),
            'growth_rate': round(growth_rate, 2),
            'trend_series': [
                {'date': str(idx.date()), 'count': int(val)}
                for idx, val in current.items()
            ]
        }

    def get_dept_ranking(self, limit=20) -> List[Dict]:
        """
        部门排名分析
        
        指标：
        - 台账总量
        - 已完成数量
        - 办结率 = 已完成 / 总数
        - 超期率 = 超期数 / 总数
        - 平均处理时长
        """
        if self.df is None:
            return []

        dept_stats = []
        
        if self.df is None or self.df.empty or 'dept' not in self.df.columns:
            return dept_stats
        
        for dept_name, group in self.df.groupby('dept'):
            total = len(group)
            completed = len(group[group['status'] == 'completed'])
            overdue = len(group[group['status'] == 'overdue'])
            completion_rate = (completed / total * 100) if total > 0 else 0
            overdue_rate = (overdue / total * 100) if total > 0 else 0
            
            # 计算平均处理时长（仅已完成）
            if 'complete_time' in self.df.columns and 'create_time' in self.df.columns:
                completed_df = group[group['status'] == 'completed']
                if len(completed_df) > 0:
                    completed_df = completed_df.copy()
                    completed_df['duration'] = (
                        pd.to_datetime(completed_df['complete_time']) - 
                        pd.to_datetime(completed_df['create_time'])
                    ).dt.days
                    avg_duration = completed_df['duration'].mean()
                else:
                    avg_duration = None
            else:
                avg_duration = None
            
            dept_stats.append({
                'dept': dept_name,
                'total': total,
                'completed': completed,
                'pending': len(group[group['status'].isin(['pending', 'processing'])]),
                'overdue': overdue,
                'completion_rate': round(completion_rate, 2),
                'overdue_rate': round(overdue_rate, 2),
                'avg_duration': round(avg_duration, 1) if avg_duration else None,
            })
        
        # 按办结率排序
        dept_stats.sort(key=lambda x: x['completion_rate'], reverse=True)
        return dept_stats[:limit]

    def get_efficiency_analysis(self) -> Dict:
        """
        办结效率分析
        
        分析维度：
        1. 办结时长分布（直方图）
        2. 不同优先级台账的平均处理时长
        3. 不同类型台账的处理效率对比
        4. 超期台账占比趋势
        """
        if self.df is None or 'status' not in self.df.columns:
            return {}

        efficiency = {
            'duration_distribution': {},
            'priority_efficiency': {},
            'type_efficiency': {},
            'overdue_stats': {},
        }

        # 计算办结时长（仅已完成台账）
        if 'complete_time' in self.df.columns and 'create_time' in self.df.columns:
            completed_df = self.df[self.df['status'] == 'completed'].copy()
            if len(completed_df) > 0:
                completed_df['create_time'] = pd.to_datetime(completed_df['create_time'])
                completed_df['complete_time'] = pd.to_datetime(completed_df['complete_time'])
                completed_df['duration_days'] = (
                    completed_df['complete_time'] - completed_df['create_time']
                ).dt.total_seconds() / (24 * 3600)
                
                durations = completed_df['duration_days'].dropna()
                
                if len(durations) > 0:
                    # 时长分布（按区间）
                    bins = [0, 7, 30, 90, 180, 365, float('inf')]
                    labels = ['7天内', '8-30天', '31-90天', '91-180天', '181-365天', '365天以上']
                    efficiency['duration_distribution'] = {
                        label: int(count) for label, count in 
                        pd.cut(durations, bins=bins, labels=labels).value_counts().items()
                    }
                    
                    # 统计指标
                    efficiency['duration_stats'] = {
                        'mean': round(durations.mean(), 1),
                        'median': round(durations.median(), 1),
                        'std': round(durations.std(), 1),
                        'min': round(durations.min(), 1),
                        'max': round(durations.max(), 1),
                        'p25': round(durations.quantile(0.25), 1),
                        'p75': round(durations.quantile(0.75), 1),
                        'p90': round(durations.quantile(0.9), 1),
                    }

        # 优先级效率
        if 'priority' in self.df.columns and len(completed_df) > 0:
            priority_eff = completed_df.groupby('priority')['duration_days'].mean()
            efficiency['priority_efficiency'] = {
                str(k): round(v, 1) for k, v in priority_eff.items()
            }

        # 类型效率
        if 'ledger_type' in self.df.columns and len(completed_df) > 0:
            type_eff = completed_df.groupby('ledger_type')['duration_days'].agg(['mean', 'count']).reset_index()
            efficiency['type_efficiency'] = {
                str(row['ledger_type']): {'avg_days': round(row['mean'], 1), 'count': int(row['count'])}
                for _, row in type_eff.iterrows()
            }

        # 超期统计
        total = len(self.df)
        overdue = len(self.df[self.df['status'] == 'overdue'])
        efficiency['overdue_stats'] = {
            'total': total,
            'overdue_count': overdue,
            'overdue_rate': round(overdue / total * 100, 2) if total > 0 else 0,
        }

        return efficiency

    def get_time_based_heatmap(self) -> List[Dict]:
        """
        生成时间热力图数据
        
        返回每天的台账数量分布，用于 ECharts 热力图展示
        """
        if self.df is None or 'create_time' not in self.df.columns:
            return []

        self.df['create_time'] = pd.to_datetime(self.df['create_time'])
        self.df['date'] = self.df['create_time'].dt.date
        self.df['hour'] = self.df['create_time'].dt.hour
        self.df['weekday'] = self.df['create_time'].dt.dayofweek  # 0=周一
        
        # 按日期聚合
        daily = self.df.groupby('date').size().reset_index(name='count')
        
        return [
            {'date': str(row['date']), 'value': int(row['count'])}
            for _, row in daily.iterrows()
        ]

    def generate_full_report(self) -> Dict:
        """
        生成完整统计分析报告
        
        整合所有统计维度，生成可序列化报告
        """
        report = {
            'generated_at': timezone.now().isoformat(),
            'overview': self.get_overview_stats(),
            'trend': self.get_trend_analysis('month', 12),
            'dept_ranking': self.get_dept_ranking(20),
            'efficiency': self.get_efficiency_analysis(),
            'time_heatmap': self.get_time_based_heatmap(),
        }
        
        logger.info(f"统计分析报告生成完成，共分析 {len(self.df) if self.df is not None else 0} 条数据")
        return report


class ReportGenerator:
    """
    报告生成器
    生成可视化图表数据（ECharts/Matplotlib 格式）
    """

    @staticmethod
    def generate_echarts_options(report: Dict) -> Dict:
        """
        将统计报告转换为 ECharts 图表配置
        
        返回可直接使用的 ECharts options JSON
        """
        options = {}

        # 概览统计 - 数字卡片
        if 'overview' in report:
            overview = report['overview']

            # 状态分布饼图
            if 'by_status' in overview:
                status_map = {
                    'pending': '待办',
                    'processing': '办理中',
                    'completed': '已完成',
                    'overdue': '超期',
                }
                options['status_pie'] = {
                    'title': {'text': '办理状态分布', 'left': 'center'},
                    'tooltip': {'trigger': 'item', 'formatter': '{b}: {c} ({d}%)'},
                    'legend': {'bottom': 10, 'left': 'center'},
                    'series': [{
                        'type': 'pie',
                        'radius': ['40%', '70%'],
                        'avoidLabelOverlap': False,
                        'itemStyle': {
                            'borderRadius': 10,
                            'borderColor': '#fff',
                            'borderWidth': 2
                        },
                        'label': {'show': True, 'formatter': '{b}\n{c}'},
                        'data': [
                            {'name': status_map.get(k, k), 'value': v}
                            for k, v in overview['by_status'].items()
                        ],
                        'color': ['#91CC75', '#5470C6', '#73C0DE', '#EE6666']
                    }]
                }

            # 类型分布柱状图
            if 'by_type' in overview:
                type_map = {
                    'document': '公文',
                    'supervision': '督查',
                    'meeting': '会议',
                    'project': '项目',
                    'asset': '资产',
                }
                options['type_bar'] = {
                    'title': {'text': '台账类型分布', 'left': 'center'},
                    'tooltip': {'trigger': 'axis'},
                    'xAxis': {
                        'type': 'category',
                        'data': [type_map.get(k, k) for k in overview['by_type'].keys()],
                        'axisLabel': {'rotate': 0}
                    },
                    'yAxis': {'type': 'value'},
                    'series': [{
                        'type': 'bar',
                        'data': list(overview['by_type'].values()),
                        'itemStyle': {
                            'color': '#5470C6',
                            'borderRadius': [4, 4, 0, 0]
                        },
                        'label': {'show': True, 'position': 'top'}
                    }]
                }

        # 趋势折线图
        if 'trend' in report and 'trend_series' in report['trend']:
            series = report['trend']['trend_series']
            options['trend_line'] = {
                'title': {'text': '台账创建趋势（近12个月）', 'left': 'center'},
                'tooltip': {'trigger': 'axis'},
                'xAxis': {
                    'type': 'category',
                    'data': [s['date'][:7] for s in series]  # 只显示年月
                },
                'yAxis': {'type': 'value', 'min': 0},
                'series': [{
                    'type': 'line',
                    'smooth': True,
                    'data': [s['count'] for s in series],
                    'areaStyle': {'color': 'rgba(84, 112, 198, 0.3)'},
                    'lineStyle': {'color': '#5470C6', 'width': 2},
                    'itemStyle': {'color': '#5470C6'},
                }]
            }

        # 部门排名柱状图
        if 'dept_ranking' in report:
            dept_data = report['dept_ranking'][:10]  # Top 10
            options['dept_ranking'] = {
                'title': {'text': '部门办结率排名（Top10）', 'left': 'center'},
                'tooltip': {'trigger': 'axis'},
                'xAxis': {
                    'type': 'value',
                    'max': 100,
                    'axisLabel': {'formatter': '{value}%'}
                },
                'yAxis': {
                    'type': 'category',
                    'data': [d['dept'] for d in dept_data][::-1],
                    'axisLabel': {'interval': 0, 'rotate': 0}
                },
                'series': [{
                    'type': 'bar',
                    'data': [d['completion_rate'] for d in dept_data][::-1],
                    'itemStyle': {
                        'color': '#73C0DE',
                        'borderRadius': [0, 4, 4, 0]
                    },
                    'label': {'show': True, 'position': 'right', 'formatter': '{c}%'}
                }]
            }

        # 效率分析 - 时长分布柱状图
        if 'efficiency' in report and 'duration_distribution' in report['efficiency']:
            dist = report['efficiency']['duration_distribution']
            options['duration_dist'] = {
                'title': {'text': '办结时长分布', 'left': 'center'},
                'tooltip': {'trigger': 'axis'},
                'xAxis': {'type': 'category', 'data': list(dist.keys())},
                'yAxis': {'type': 'value'},
                'series': [{
                    'type': 'bar',
                    'data': list(dist.values()),
                    'itemStyle': {
                        'color': '#91CC75',
                        'borderRadius': [4, 4, 0, 0]
                    },
                    'label': {'show': True, 'position': 'top'}
                }]
            }

        return options

    @staticmethod
    def generate_matplotlib_figures(report: Dict, output_dir='media/exports'):
        """
        生成 Matplotlib 静态图表（用于导出 PDF/报告）
        
        返回: 生成的图片路径列表
        """
        import os
        import matplotlib.pyplot as plt
        import matplotlib
        matplotlib.use('Agg')  # 无头模式

        # 设置中文字体
        plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei']
        plt.rcParams['axes.unicode_minus'] = False

        os.makedirs(output_dir, exist_ok=True)
        generated_files = []

        # 图1：状态分布饼图
        if 'overview' in report and 'by_status' in report['overview']:
            fig, ax = plt.subplots(figsize=(8, 6))
            status_map = {'pending': '待办', 'processing': '办理中', 'completed': '已完成', 'overdue': '超期'}
            labels = [status_map.get(k, k) for k in report['overview']['by_status'].keys()]
            sizes = report['overview']['by_status'].values()
            colors = ['#91CC75', '#5470C6', '#73C0DE', '#EE6666']
            ax.pie(sizes, labels=labels, autopct='%1.1f%%', colors=colors, startangle=90)
            ax.set_title('台账办理状态分布', fontsize=14, fontweight='bold')
            plt.tight_layout()
            path = os.path.join(output_dir, 'status_distribution.png')
            plt.savefig(path, dpi=150, bbox_inches='tight')
            plt.close()
            generated_files.append(path)

        # 图2：类型分布柱状图
        if 'overview' in report and 'by_type' in report['overview']:
            fig, ax = plt.subplots(figsize=(8, 6))
            type_map = {'document': '公文', 'supervision': '督查', 'meeting': '会议', 'project': '项目', 'asset': '资产'}
            x = [type_map.get(k, k) for k in report['overview']['by_type'].keys()]
            y = list(report['overview']['by_type'].values())
            bars = ax.bar(x, y, color='#5470C6', edgecolor='white')
            ax.set_title('台账类型分布', fontsize=14, fontweight='bold')
            ax.set_ylabel('数量')
            for bar in bars:
                height = bar.get_height()
                ax.text(bar.get_x() + bar.get_width()/2., height, f'{int(height)}',
                        ha='center', va='bottom', fontsize=10)
            plt.tight_layout()
            path = os.path.join(output_dir, 'type_distribution.png')
            plt.savefig(path, dpi=150, bbox_inches='tight')
            plt.close()
            generated_files.append(path)

        logger.info(f"Matplotlib 图表生成完成: {generated_files}")
        return generated_files
