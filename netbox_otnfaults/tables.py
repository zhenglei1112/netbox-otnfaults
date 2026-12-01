import json
from decimal import Decimal

import django_tables2 as tables
from django.utils.html import format_html
from netbox.tables import NetBoxTable, columns
from .models import (
    OtnFault, OtnFaultImpact, OtnPath, OtnPathGroup, OtnPathGroupSite, 
    PathGroupSiteRoleChoices, BareFiberService, CircuitService,
    FaultCategoryChoices, FaultStatusChoices, UrgencyChoices, 
    MaintenanceModeChoices, RecoveryModeChoices, ResourceTypeChoices, ResourceOwnerChoices,
    CableRouteChoices, CableBreakLocationChoices, ServiceTypeChoices,
    ServiceGroupChoices, BusinessCategoryChoices, CableTypeChoices,
    CutoverTask, CutoverImpact, HeavyDuty, CutoverTypeChoices, CutoverCoordinationStatusChoices,
    HeavyDutyTypeChoices
)
from dcim.models import Site


def _display_or_empty(value: str | None) -> str:
    return value or ''


def _is_planned_cutover(record: object) -> bool:
    return (
        getattr(record, 'interruption_reason', None) == 'cable_rectification'
        and getattr(record, 'interruption_reason_detail', None) == 'planned_reporting'
    )


def _json_export_value(value: object) -> str:
    if value in (None, '', []):
        return ''
    return json.dumps(value, ensure_ascii=False, default=str)


def _duration_export_value(info: dict[str, object] | None) -> str:
    if not info:
        return ''
    return str(info.get('full_text') or info.get('display') or '')


def _timeline_export_value(record: object) -> str:
    timeline: list[tuple[str, object]] = [
        ('故障起始', getattr(record, 'fault_occurrence_time', None)),
        ('处理派发', getattr(record, 'dispatch_time', None)),
        ('维修出发', getattr(record, 'departure_time', None)),
        ('到达现场', getattr(record, 'arrival_time', None)),
        ('故障恢复', getattr(record, 'fault_recovery_time', None)),
    ]
    completed_steps = [label for label, timestamp in timeline if timestamp is not None]
    return ' / '.join(completed_steps)


class OtnPathGroupSiteTable(NetBoxTable):
    """路径组站点关联表"""
    site = tables.Column(
        linkify=True,
        verbose_name='站点'
    )
    role = columns.ChoiceFieldColumn(
        verbose_name='角色'
    )
    position = tables.Column(
        verbose_name='排序'
    )
    
    actions = columns.ActionsColumn(
        actions=('edit', 'delete')
    )

    class Meta(NetBoxTable.Meta):
        model = OtnPathGroupSite
        fields = ('pk', 'id', 'site', 'role', 'position', 'actions')
        default_columns = ('site', 'role', 'position', 'id', 'actions')

    def render_role(self, value, record):
        color = record.get_role_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_role_display())

    def value_role(self, value: str, record: OtnPathGroupSite) -> str:
        return _display_or_empty(record.get_role_display())

class OtnFaultTable(NetBoxTable):
    fault_number = tables.Column(
        linkify=True,
        verbose_name='故障编号'
    )
    duty_officer = tables.Column(
        linkify=True,
        verbose_name='值守人员'
    )
    source_cutover_task = tables.Column(
        linkify=True,
        verbose_name='来源割接'
    )
    operations_manager = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name='运维主管'
    )
    contract = tables.Column(
        linkify=True,
        verbose_name='代维合同'
    )
    interruption_location_a = tables.Column(
        linkify=True,
        verbose_name='故障位置A端站点'
    )
    interruption_location = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name='故障位置Z端站点'
    )
    fault_occurrence_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='故障起始时间'
    )
    fault_recovery_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='故障恢复时间'
    )
    fault_category = columns.ChoiceFieldColumn(
        verbose_name='故障分类'
    )
    power_fault_phenomenon = columns.ChoiceFieldColumn(
        verbose_name='供电故障现象'
    )
    power_fault_impact = columns.ChoiceFieldColumn(
        verbose_name='影响情况'
    )
    power_data_type = columns.ChoiceFieldColumn(
        verbose_name='供电设备提供方'
    )
    power_maintenance_mode = columns.ChoiceFieldColumn(
        verbose_name='供电维护方式'
    )
    interruption_reason = columns.ChoiceFieldColumn(
        verbose_name='一级原因'
    )
    interruption_reason_detail = columns.ChoiceFieldColumn(
        verbose_name='二级原因'
    )
    cutover_report_status = columns.ChoiceFieldColumn(
        verbose_name='割接报备情况'
    )
    cutover_report_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='报备时间'
    )
    fault_duration = tables.Column(
        verbose_name='故障历时',
        orderable=False
    )
    progress = tables.Column(
        verbose_name='处理进度',
        orderable=False,
        empty_values=()
    )
    urgency = columns.ChoiceFieldColumn(
        verbose_name='紧急程度'
    )
    first_report_source = columns.ChoiceFieldColumn(
        verbose_name='第一报障来源'
    )

    maintenance_mode = columns.ChoiceFieldColumn(
        verbose_name='维护方式'
    )
    recovery_mode = tables.Column(
        verbose_name='应对措施'
    )
    root_cause_analysis = tables.Column(
        verbose_name='根因分析'
    )
    rectification_status = columns.ChoiceFieldColumn(
        verbose_name='是否整改'
    )
    rectification_measures = tables.Column(
        verbose_name='整改措施'
    )
    rectification_description = tables.Column(
        verbose_name='措施描述'
    )
    rectification_subject = columns.ChoiceFieldColumn(
        verbose_name='整改主体'
    )
    rectification_progress = columns.ChoiceFieldColumn(
        verbose_name='整改进度'
    )
    planned_completion_date = tables.DateColumn(
        format='Y-m-d',
        verbose_name='计划完成时间'
    )
    actual_completion_date = tables.DateColumn(
        format='Y-m-d',
        verbose_name='实际完成时间'
    )
    rectification_completion_description = tables.Column(
        verbose_name='整改完成情况描述'
    )
    resource_type = columns.ChoiceFieldColumn(
        verbose_name='光纤来源'
    )
    resource_owner = columns.ChoiceFieldColumn(
        verbose_name='资源所有者'
    )
    cable_route = columns.ChoiceFieldColumn(
        verbose_name='光缆路由属性'
    )
    cable_break_location = columns.ChoiceFieldColumn(
        verbose_name='光缆中断部位'
    )
    fault_status = columns.ChoiceFieldColumn(
        verbose_name='处理状态'
    )
    bare_fiber_impact_counts = tables.Column(
        verbose_name='裸纤',
        orderable=False,
        empty_values=()
    )
    circuit_impact_counts = tables.Column(
        verbose_name='电路',
        orderable=False,
        empty_values=()
    )
    is_suspended = columns.BooleanColumn(
        verbose_name='挂起'
    )
    manager_reviewed = columns.BooleanColumn(
        verbose_name='线路主管复核'
    )
    manager_reviewer = tables.Column(
        verbose_name='线路主管复核人'
    )
    manager_review_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='线路主管复核时间'
    )
    noc_reviewed = columns.BooleanColumn(
        verbose_name='网管人员复核'
    )
    noc_reviewer = tables.Column(
        verbose_name='网管人员复核人'
    )
    noc_review_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='网管人员复核时间'
    )
    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:otnfault_list'
    )

    class Meta(NetBoxTable.Meta):
        model = OtnFault
        fields = (
            'pk', 'fault_number', 'fault_category', 'power_fault_phenomenon', 'power_fault_impact',
            'power_data_type', 'power_maintenance_mode',
            'source_cutover_task', 'duty_officer', 'interruption_location_a', 'interruption_location',
            'fault_occurrence_time', 'fault_recovery_time', 'fault_duration', 'progress',
            'interruption_reason', 'interruption_reason_detail', 'cutover_report_status', 'cutover_report_time',
            'urgency', 'first_report_source',
            'province', 'line_manager', 'operations_manager', 'resource_type', 'resource_owner', 'cable_route',
            'maintenance_mode', 'dispatch_time', 'departure_time', 'arrival_time',
            'timeout', 'handler', 'fault_details', 'cable_break_location', 'recovery_mode', 'root_cause_analysis',
            'rectification_status', 'rectification_measures', 'rectification_description',
            'rectification_subject', 'rectification_progress', 'planned_completion_date',
            'actual_completion_date', 'rectification_completion_description', 'handling_unit', 'contract',
            'fault_status', 'bare_fiber_impact_counts', 'circuit_impact_counts', 'is_suspended',
            'manager_reviewed', 'manager_reviewer', 'manager_review_time',
            'noc_reviewed', 'noc_reviewer', 'noc_review_time',
            'comments', 'tags', 'actions',
        )
        default_columns = (
            'fault_number', 'fault_category', 'duty_officer', 'interruption_location_a', 'interruption_location',
            'fault_occurrence_time', 'fault_duration', 'fault_status',
            'bare_fiber_impact_counts', 'circuit_impact_counts', 'progress',
            'manager_reviewed', 'noc_reviewed',
        )

    def render_fault_category(self, value, record):
        color = record.get_fault_category_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_fault_category_display())

    def value_fault_category(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_fault_category_display())

    def render_power_fault_phenomenon(self, value, record):
        color = record.get_power_fault_phenomenon_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_power_fault_phenomenon_display())

    def value_power_fault_phenomenon(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_power_fault_phenomenon_display())

    def render_power_fault_impact(self, value, record):
        color = record.get_power_fault_impact_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_power_fault_impact_display())

    def value_power_fault_impact(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_power_fault_impact_display())

    def render_power_data_type(self, value, record):
        color = record.get_power_data_type_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_power_data_type_display())

    def value_power_data_type(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_power_data_type_display())

    def render_power_maintenance_mode(self, value, record):
        color = record.get_power_maintenance_mode_color()
        return format_html(
            '<span class="badge bg-{} text-white">{}</span>',
            color,
            record.get_power_maintenance_mode_display(),
        )

    def value_power_maintenance_mode(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_power_maintenance_mode_display())

    def render_urgency(self, value, record):
        color = record.get_urgency_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_urgency_display())

    def value_urgency(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_urgency_display())

    def render_fault_status(self, value, record):
        color = record.get_fault_status_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_fault_status_display())

    def value_fault_status(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_fault_status_display())

    @staticmethod
    def _bare_fiber_impact_counts(record: OtnFault) -> tuple[int, int]:
        return (
            int(getattr(record, 'bare_fiber_not_interrupted_count', 0) or 0),
            int(getattr(record, 'bare_fiber_interrupted_count', 0) or 0),
        )

    @staticmethod
    def _circuit_impact_counts(record: OtnFault) -> tuple[int, int]:
        return (
            int(getattr(record, 'circuit_not_interrupted_count', 0) or 0),
            int(getattr(record, 'circuit_interrupted_count', 0) or 0),
        )

    @staticmethod
    def _render_impact_count(count: int, color: str, title: str) -> object:
        if count == 0:
            return '-'
        return format_html(
            '<span title="{}" style="color:{};font-weight:600">{}</span>',
            title,
            color,
            count,
        )

    def _render_impact_count_pair(self, not_interrupted_count: int, interrupted_count: int, service_label: str) -> object:
        return format_html(
            '{}'
            '<span class="text-muted mx-1">/</span>'
            '{}',
            self._render_impact_count(not_interrupted_count, '#fd7e14', f'{service_label}业务未中断数'),
            self._render_impact_count(interrupted_count, '#dc3545', f'{service_label}业务中断数'),
        )

    def render_bare_fiber_impact_counts(self, record: OtnFault) -> object:
        not_interrupted_count, interrupted_count = self._bare_fiber_impact_counts(record)
        return self._render_impact_count_pair(not_interrupted_count, interrupted_count, '裸纤')

    def value_bare_fiber_impact_counts(self, record: OtnFault) -> str:
        return '/'.join(str(count) for count in self._bare_fiber_impact_counts(record))

    def render_circuit_impact_counts(self, record: OtnFault) -> object:
        not_interrupted_count, interrupted_count = self._circuit_impact_counts(record)
        return self._render_impact_count_pair(not_interrupted_count, interrupted_count, '电路')

    def value_circuit_impact_counts(self, record: OtnFault) -> str:
        return '/'.join(str(count) for count in self._circuit_impact_counts(record))

    def render_maintenance_mode(self, value, record):
        color = record.get_maintenance_mode_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_maintenance_mode_display())

    def value_maintenance_mode(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_maintenance_mode_display())

    def render_recovery_mode(self, value, record):
        color = record.get_recovery_mode_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_recovery_mode_display())

    def value_recovery_mode(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_recovery_mode_display())

    def render_root_cause_analysis(self, value, record):
        color = record.get_root_cause_analysis_color()
        if not color:
            return '—'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_root_cause_analysis_display())

    def value_root_cause_analysis(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_root_cause_analysis_display())

    def render_rectification_status(self, value, record):
        color = record.get_rectification_status_color()
        if not color:
            return '—'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_rectification_status_display())

    def value_rectification_status(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_rectification_status_display())

    def render_rectification_measures(self, value, record):
        color = record.get_rectification_measures_color()
        if not color:
            return '—'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_rectification_measures_display())

    def value_rectification_measures(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_rectification_measures_display())

    def render_rectification_subject(self, value, record):
        color = record.get_rectification_subject_color()
        if not color:
            return '—'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_rectification_subject_display())

    def value_rectification_subject(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_rectification_subject_display())

    def render_rectification_progress(self, value, record):
        color = record.get_rectification_progress_color()
        if not color:
            return '—'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_rectification_progress_display())

    def value_rectification_progress(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_rectification_progress_display())

    def render_resource_type(self, value, record):
        color = record.get_resource_type_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_resource_type_display())

    def value_resource_type(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_resource_type_display())

    def render_cable_route(self, value, record):
        color = record.get_cable_route_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_cable_route_display())

    def value_cable_route(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_cable_route_display())

    def render_cable_break_location(self, value, record):
        color = record.get_cable_break_location_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_cable_break_location_display())

    def value_cable_break_location(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_cable_break_location_display())

    def render_fault_duration(self, record):
        """渲染故障历时为可视化进度条（使用内联样式）"""
        info = record.fault_duration_info
        if not info:
            return '—'
        
        # 颜色映射
        color_map = {
            'green': 'linear-gradient(90deg, #28a745, #34ce57)',
            'yellow': 'linear-gradient(90deg, #ffc107, #ffda47)',
            'orange': 'linear-gradient(90deg, #fd7e14, #ff9636)',
            'red': 'linear-gradient(90deg, #dc3545, #f34b5b)',
        }
        fill_bg = color_map.get(info['color'], color_map['green'])
        
        # 动态文字颜色：深色文字+白色光晕，在所有背景下都清晰
        
        return format_html(
            '<div style="position:relative;width:120px;height:22px;background:#e9ecef;'
            'border-radius:4px;overflow:hidden;display:inline-block" title="{}">'
            '<div style="position:absolute;left:0;top:0;bottom:0;width:{}%;'
            'border-radius:4px;background:{}"></div>'
            '<span style="position:absolute;width:100%;text-align:center;'
            'font-size:12px;font-weight:400;line-height:22px;color:#000">{}</span>'
            '</div>',
            info['full_text'],
            info['percentage'],
            fill_bg,
            info['display']
        )

    def value_fault_duration(self, record: OtnFault) -> str:
        return _duration_export_value(record.fault_duration_info)

    def render_progress(self, record):
        from django.utils.safestring import mark_safe
        times = [
            record.fault_occurrence_time,
            record.dispatch_time,
            record.departure_time,
            record.arrival_time,
            record.fault_recovery_time
        ]
        icons = ['mdi-flash', 'mdi-account', 'mdi-truck', 'mdi-map-marker', 'mdi-restore-alert']
        titles = ['故障起始', '处理派发', '维修出发', '到达现场', '故障恢复']
        html_parts = []
        for i, t in enumerate(times):
            if t is not None:
                style = "display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 50%; background-color: #28a745; color: white; margin-right: 4px; box-shadow: 0 1px 2px rgba(0,0,0,0.1); vertical-align: middle;"
                html_parts.append(f'<span style="{style}" title="{titles[i]} (已记录)"><i class="mdi {icons[i]}" style="font-size: 12px; line-height: 1;"></i></span>')
            else:
                style = "display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 50%; background-color: #fff; color: #adb5bd; border: 1px solid #dee2e6; margin-right: 4px; vertical-align: middle;"
                html_parts.append(f'<span style="{style}" title="{titles[i]} (未记录)"><i class="mdi {icons[i]}" style="font-size: 12px; line-height: 1;"></i></span>')
        return mark_safe(f'<div style="white-space: nowrap; display: inline-block; vertical-align: -3px;">{"".join(html_parts)}</div>')

    def value_progress(self, record: OtnFault) -> str:
        return _timeline_export_value(record)

class ContractOtnFaultTable(NetBoxTable):
    """用于在合同详情页精简显示的故障表格"""
    fault_number = tables.Column(
        linkify=True,
        verbose_name='故障编号'
    )
    duty_officer = tables.Column(
        linkify=True,
        verbose_name='值守人员'
    )
    fault_occurrence_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='故障起始时间'
    )
    fault_category = columns.ChoiceFieldColumn(
        verbose_name='故障分类'
    )
    cutover = tables.Column(
        verbose_name='割接',
        orderable=False,
        empty_values=(),
    )
    interruption_location_a = tables.Column(
        linkify=True,
        verbose_name='故障位置A端站点',
    )
    interruption_location = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name='故障位置Z端站点',
    )
    urgency = columns.ChoiceFieldColumn(
        verbose_name='紧急程度'
    )
    fault_status = columns.ChoiceFieldColumn(
        verbose_name='处理状态'
    )
    fault_duration = tables.Column(
        verbose_name='故障历时',
        orderable=False
    )
    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:otnfault_list'
    )

    class Meta(NetBoxTable.Meta):
        model = OtnFault
        exclude = ('id',)
        fields = (
            'fault_number', 'duty_officer', 'fault_occurrence_time',
            'fault_duration', 'fault_category', 'cutover',
            'interruption_location_a', 'interruption_location',
            'urgency', 'fault_status', 'tags',
        )
        default_columns = (
            'fault_number', 'duty_officer', 'fault_occurrence_time',
            'fault_duration', 'fault_category', 'cutover',
            'interruption_location_a', 'interruption_location',
            'urgency', 'fault_status', 'tags',
        )

    def render_cutover(self, record: OtnFault):
        if not _is_planned_cutover(record):
            return ''
        return format_html(
            '<i class="mdi mdi-check-bold text-success" aria-label="{}"></i>',
            '割接',
        )

    def render_fault_category(self, value, record):
        color = record.get_fault_category_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_fault_category_display())

    def value_fault_category(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_fault_category_display())

    def render_urgency(self, value, record):
        color = record.get_urgency_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_urgency_display())

    def value_urgency(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_urgency_display())

    def render_fault_status(self, value, record):
        color = record.get_fault_status_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_fault_status_display())

    def value_fault_status(self, value: str | None, record: OtnFault) -> str:
        return _display_or_empty(record.get_fault_status_display())

    def render_fault_duration(self, record):
        """复用故障历时渲染逻辑"""
        info = record.fault_duration_info
        if not info:
            return '—'
        
        color_map = {
            'green': 'linear-gradient(90deg, #28a745, #34ce57)',
            'yellow': 'linear-gradient(90deg, #ffc107, #ffda47)',
            'orange': 'linear-gradient(90deg, #fd7e14, #ff9636)',
            'red': 'linear-gradient(90deg, #dc3545, #f34b5b)',
        }
        fill_bg = color_map.get(info['color'], color_map['green'])
        
        from django.utils.html import format_html
        # 动态文字颜色：深色文字+白色光晕，在所有背景下都清晰
        
        return format_html(
            '<div style="position:relative;width:120px;height:22px;background:#e9ecef;'
            'border-radius:4px;overflow:hidden;display:inline-block" title="{}">'
            '<div style="position:absolute;left:0;top:0;bottom:0;width:{}%;'
            'border-radius:4px;background:{}"></div>'
            '<span style="position:absolute;width:100%;text-align:center;'
            'font-size:12px;font-weight:400;line-height:22px;color:#000">{}</span>'
            '</div>',
            info['full_text'],
            info['percentage'],
            fill_bg,
            info['display']
        )

    def value_fault_duration(self, record: OtnFault) -> str:
        return _duration_export_value(record.fault_duration_info)

    def render_progress(self, record):
        from django.utils.safestring import mark_safe
        times = [
            record.fault_occurrence_time,
            record.dispatch_time,
            record.departure_time,
            record.arrival_time,
            record.fault_recovery_time
        ]
        icons = ['mdi-flash', 'mdi-account', 'mdi-truck', 'mdi-map-marker', 'mdi-restore-alert']
        titles = ['故障起始', '处理派发', '维修出发', '到达现场', '故障恢复']
        html_parts = []
        for i, t in enumerate(times):
            if t is not None:
                style = "display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 50%; background-color: #28a745; color: white; margin-right: 4px; box-shadow: 0 1px 2px rgba(0,0,0,0.1); vertical-align: middle;"
                html_parts.append(f'<span style="{style}" title="{titles[i]} (已记录)"><i class="mdi {icons[i]}" style="font-size: 12px; line-height: 1;"></i></span>')
            else:
                style = "display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 50%; background-color: #fff; color: #adb5bd; border: 1px solid #dee2e6; margin-right: 4px; vertical-align: middle;"
                html_parts.append(f'<span style="{style}" title="{titles[i]} (未记录)"><i class="mdi {icons[i]}" style="font-size: 12px; line-height: 1;"></i></span>')
        return mark_safe(f'<div style="white-space: nowrap; display: inline-block; vertical-align: -3px;">{"".join(html_parts)}</div>')

    def value_progress(self, record: OtnFault) -> str:
        return _timeline_export_value(record)

class OtnFaultImpactTable(NetBoxTable):
    otn_fault = tables.Column(
        linkify=True,
        verbose_name='直接故障'
    )
    service_type = columns.ChoiceFieldColumn(
        verbose_name='业务类型'
    )
    service_name = tables.Column(
        verbose_name='业务名称',
        orderable=False,
        empty_values=()
    )
    service_interruption_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='业务故障时间'
    )
    business_impact = columns.ChoiceFieldColumn(
        verbose_name='业务影响'
    )
    service_recovery_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='业务恢复时间'
    )
    service_duration = tables.Column(
        verbose_name='故障历时',
        orderable=False
    )
    secondary_faults = tables.ManyToManyColumn(
        linkify_item=True,
        verbose_name='其他关联故障'
    )
    service_group = tables.Column(
        verbose_name='业务组',
        orderable=False,
        empty_values=()
    )
    coordination_status = columns.ChoiceFieldColumn(
        verbose_name='协调状态'
    )
    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:otnfaultimpact_list'
    )

    class Meta(NetBoxTable.Meta):
        model = OtnFaultImpact
        fields = (
            'pk', 'id', 'service_type', 'service_name', 'business_impact', 'service_interruption_time', 'service_recovery_time',
            'service_duration', 'otn_fault', 'secondary_faults', 'service_group', 'coordination_status',
            'comments', 'tags', 'actions',
        )
        default_columns = (
            'id', 'service_type', 'service_name', 'business_impact', 'service_interruption_time',
            'service_recovery_time', 'service_duration', 'otn_fault', 'coordination_status',
        )

    def render_service_name(self, record):
        from django.utils.html import format_html
        if record.service_type == 'bare_fiber' and record.bare_fiber_service:
            url = record.bare_fiber_service.get_absolute_url()
            name = record.bare_fiber_service.name
            return format_html('<a href="{}">{}</a>', url, name)
        elif record.service_type == 'circuit' and record.circuit_service:
            url = record.circuit_service.get_absolute_url()
            name = str(record.circuit_service)
            return format_html('<a href="{}">{}</a>', url, name)
        return '—'

    def value_service_name(self, record: OtnFaultImpact) -> str:
        if record.service_type == 'bare_fiber' and record.bare_fiber_service:
            return record.bare_fiber_service.name
        if record.service_type == 'circuit' and record.circuit_service:
            return str(record.circuit_service)
        return ''

    def render_service_group(self, record):
        if record.service_type == 'circuit' and record.circuit_service:
            return record.circuit_service.get_service_group_display()
        return '—'

    def render_service_type(self, value, record):
        color = record.get_service_type_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_service_type_display())

    def value_service_type(self, value: str | None, record: OtnFaultImpact) -> str:
        return _display_or_empty(record.get_service_type_display())

    def value_secondary_faults(self, value: object, record: OtnFaultImpact) -> str:
        return ', '.join(str(fault) for fault in record.secondary_faults.all())

    def render_service_duration(self, record):
        """渲染业务中断历时为可视化进度条（使用内联样式）"""
        info = record.service_duration_info
        if not info:
            return '—'
        
        # 颜色映射
        color_map = {
            'green': 'linear-gradient(90deg, #28a745, #34ce57)',
            'yellow': 'linear-gradient(90deg, #ffc107, #ffda47)',
            'orange': 'linear-gradient(90deg, #fd7e14, #ff9636)',
            'red': 'linear-gradient(90deg, #dc3545, #f34b5b)',
        }
        fill_bg = color_map.get(info['color'], color_map['green'])
        
        # 动态文字颜色：深色文字+白色光晕，在所有背景下都清晰
        
        return format_html(
            '<div style="position:relative;width:120px;height:22px;background:#e9ecef;'
            'border-radius:4px;overflow:hidden;display:inline-block" title="{}">'
            '<div style="position:absolute;left:0;top:0;bottom:0;width:{}%;'
            'border-radius:4px;background:{}"></div>'
            '<span style="position:absolute;width:100%;text-align:center;'
            'font-size:12px;font-weight:400;line-height:22px;color:#000">{}</span>'
            '</div>',
            info['full_text'],
            info['percentage'],
            fill_bg,
            info['display']
        )

    def value_service_duration(self, record: OtnFaultImpact) -> str:
        return _duration_export_value(record.service_duration_info)

class OtnFaultImpactDetailTable(NetBoxTable):
    """用于业务详情页的故障详情化显示表格（镜像故障列表样式）"""
    otn_fault = tables.Column(
        linkify=True,
        verbose_name='故障编号'
    )
    # 通过关联获取主故障字段
    fault_category = tables.Column(
        accessor='otn_fault',
        verbose_name='故障分类'
    )
    interruption_location_a = tables.Column(
        accessor='otn_fault__interruption_location_a',
        linkify=True,
        verbose_name='故障位置A端站点'
    )
    interruption_location = columns.ManyToManyColumn(
        accessor='otn_fault__interruption_location',
        linkify_item=True,
        verbose_name='故障位置Z端站点'
    )
    # 业务级时间与历时
    service_interruption_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='业务中断时间'
    )
    business_impact = columns.ChoiceFieldColumn(
        verbose_name='业务影响'
    )
    service_recovery_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='业务恢复时间'
    )
    service_duration = tables.Column(
        verbose_name='业务中断历时',
        orderable=False
    )

    def render_fault_category(self, value):
        """显示关联故障的分类标签"""
        color = value.get_fault_category_color()
        return format_html(
            '<span class="badge bg-{} text-white">{}</span>',
            color,
            value.get_fault_category_display()
        )

    def value_fault_category(self, value: OtnFault) -> str:
        return _display_or_empty(value.get_fault_category_display())

    class Meta(NetBoxTable.Meta):
        model = OtnFaultImpact
        fields = (
            'otn_fault', 'fault_category', 'interruption_location_a', 'interruption_location',
            'business_impact', 'service_interruption_time', 'service_recovery_time', 'service_duration', 'actions',
        )
        default_columns = (
            'otn_fault', 'fault_category', 'interruption_location_a', 'interruption_location',
            'business_impact', 'service_interruption_time', 'service_recovery_time', 'service_duration',
        )

    def render_service_duration(self, record):
        """复用进度条渲染逻辑"""
        info = record.service_duration_info
        if not info:
            return '—'
        
        color_map = {
            'green': 'linear-gradient(90deg, #28a745, #34ce57)',
            'yellow': 'linear-gradient(90deg, #ffc107, #ffda47)',
            'orange': 'linear-gradient(90deg, #fd7e14, #ff9636)',
            'red': 'linear-gradient(90deg, #dc3545, #f34b5b)',
        }
        fill_bg = color_map.get(info['color'], color_map['green'])
        
        # 动态文字颜色：深色文字+白色光晕，在所有背景下都清晰
        
        return format_html(
            '<div style="position:relative;width:120px;height:22px;background:#e9ecef;'
            'border-radius:4px;overflow:hidden;display:inline-block" title="{}">'
            '<div style="position:absolute;left:0;top:0;bottom:0;width:{}%;'
            'border-radius:4px;background:{}"></div>'
            '<span style="position:absolute;width:100%;text-align:center;'
            'font-size:12px;font-weight:400;line-height:22px;color:#000">{}</span>'
            '</div>',
            info['full_text'],
            info['percentage'],
            fill_bg,
            info['display']
        )

    def value_service_duration(self, record: OtnFaultImpact) -> str:
        return _duration_export_value(record.service_duration_info)

class OtnFaultImpactSummaryTable(OtnFaultImpactTable):
    """故障详情页关联业务的精简表格渲染"""
    class Meta(OtnFaultImpactTable.Meta):
        fields = (
            'id', 'service_type', 'service_name',
            'service_interruption_time', 'service_recovery_time', 'service_duration',
            'secondary_faults', 'business_impact', 'actions',
        )
        default_columns = (
            'id', 'service_type', 'service_name',
            'service_interruption_time', 'service_recovery_time', 'service_duration',
            'secondary_faults', 'business_impact',
        )
        exclude = ('otn_fault', 'service_group', 'comments', 'tags', 'pk')

class OtnPathTable(NetBoxTable):
    name = tables.Column(
        linkify=True,
        verbose_name='名称'
    )
    groups_count = tables.Column(
        verbose_name='所属路径组',
        orderable=False
    )
    cable_type = columns.ChoiceFieldColumn(
        verbose_name='光缆类型'
    )
    site_a = tables.Column(
        linkify=True,
        verbose_name='A端站点'
    )
    site_z = tables.Column(
        linkify=True,
        verbose_name='Z端站点'
    )
    calculated_length = tables.Column(
        verbose_name='长度'
    )
    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:otnpath_list'
    )

    class Meta(NetBoxTable.Meta):
        model = OtnPath
        fields = (
            'pk', 'name', 'groups_count', 'cable_type', 'site_a', 'site_z',
            'calculated_length', 'description', 'comments', 'tags', 'actions',
        )
        default_columns = (
            'name', 'cable_type', 'site_a', 'site_z', 'calculated_length', 'tags',
        )

    def render_cable_type(self, value, record):
        color = record.get_cable_type_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_cable_type_display())

    def value_cable_type(self, value: str | None, record: OtnPath) -> str:
        return _display_or_empty(record.get_cable_type_display())

    def render_groups_count(self, record):
        count = record.groups.count()
        return f'{count} 个' if count else '—'


class OtnPathGroupTable(NetBoxTable):
    """路径组表格"""
    name = tables.Column(
        linkify=True,
        verbose_name='名称'
    )
    slug = tables.Column(
        verbose_name='缩写'
    )
    description = tables.Column(
        verbose_name='描述'
    )
    path_count = tables.Column(
        verbose_name='路径数量',
        orderable=False
    )
    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:otnpathgroup_list'
    )

    class Meta(NetBoxTable.Meta):
        model = OtnPathGroup
        fields = (
            'pk', 'name', 'slug', 'description', 'path_count', 'comments', 'tags', 'actions',
        )
        default_columns = (
            'name', 'slug', 'description', 'path_count', 'tags',
        )

    def render_path_count(self, record):
        return record.paths.count()


class BareFiberServiceTable(NetBoxTable):
    """裸纤业务列表表格"""
    name = tables.Column(
        linkify=True,
        verbose_name='名称'
    )
    slug = tables.Column(
        verbose_name='缩写'
    )
    tenant_group = tables.Column(
        linkify=True,
        verbose_name='租户组'
    )
    business_manager = tables.Column(
        linkify=True,
        verbose_name='业务主管'
    )
    billing_start_time = tables.DateColumn(
        format='Y年n月j日',
        verbose_name='计费起始时间'
    )
    billing_end_time = tables.DateColumn(
        format='Y年n月j日',
        verbose_name='计费结束时间'
    )
    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:barefiberservice_list'
    )

    class Meta(NetBoxTable.Meta):
        model = BareFiberService
        fields = (
            'pk', 'name', 'slug', 'tenant_group', 'business_manager', 'billing_start_time', 'billing_end_time', 'tags', 'actions',
        )
        default_columns = (
            'name', 'slug', 'tenant_group', 'business_manager', 'billing_start_time', 'billing_end_time', 'tags',
        )


class CoordinateColumn(tables.Column):
    def render(self, value: Decimal) -> str:
        return f'{value:.6f}'

    def value(self, value: Decimal) -> Decimal:
        return value


class CutoverTaskTable(NetBoxTable):
    """割接管理列表表格"""
    cutover_no = tables.Column(linkify=True, verbose_name='割接编号')
    status = columns.ChoiceFieldColumn(verbose_name='状态')
    cutover_type = columns.ChoiceFieldColumn(verbose_name='割接类型')
    registrant = tables.Column(linkify=True, verbose_name='登记人')
    planned_cutover_time = tables.DateTimeColumn(format='Y-m-d H:i', verbose_name='计划割接时间')
    planned_cutover_times = tables.Column(verbose_name='计划割接时间记录')
    cutover_location = tables.Column(verbose_name='割接具体地点')
    interruption_location_a = tables.Column(linkify=True, verbose_name='割接位置A端站点')
    interruption_location = columns.ManyToManyColumn(linkify_item=True, verbose_name='割接位置Z端站点')
    cutover_longitude = CoordinateColumn(verbose_name='割接位置经度')
    cutover_latitude = CoordinateColumn(verbose_name='割接位置纬度')
    resource_type = columns.ChoiceFieldColumn(verbose_name='光纤来源')
    cable_route = columns.ChoiceFieldColumn(verbose_name='光缆路由属性')
    resource_owner = columns.ChoiceFieldColumn(verbose_name='资源所有者')
    maintenance_mode = columns.ChoiceFieldColumn(verbose_name='维护方式')
    handling_unit = tables.Column(linkify=True, verbose_name='代维方/租赁方')
    contract = tables.Column(linkify=True, verbose_name='代维/租赁合同')
    management_unit = columns.ChoiceFieldColumn(verbose_name='割接管理单位')
    implementation_unit = tables.Column(verbose_name='割接实施单位')
    cutover_contact = tables.Column(verbose_name='割接联系人')
    customer_approval_detail = tables.Column(verbose_name='客户审核明细')
    started_at = tables.DateTimeColumn(format='Y-m-d H:i', verbose_name='割接开始时间')
    completed_at = tables.DateTimeColumn(format='Y-m-d H:i', verbose_name='割接完成时间')
    closed_at = tables.DateTimeColumn(format='Y-m-d H:i', verbose_name='割接封包时间')
    cutover_result = columns.ChoiceFieldColumn(verbose_name='割接效果')
    is_timeout = columns.ChoiceFieldColumn(verbose_name='割接是否超时')
    rectification_status = columns.ChoiceFieldColumn(verbose_name='是否整改')
    rectification_measures = tables.Column(verbose_name='整改措施')
    rectification_subject = columns.ChoiceFieldColumn(verbose_name='整改主体')
    rectification_progress = columns.ChoiceFieldColumn(verbose_name='整改进度')
    planned_completion_time = tables.DateTimeColumn(format='Y-m-d H:i', verbose_name='计划完成时间')
    actual_completion_time = tables.DateTimeColumn(format='Y-m-d H:i', verbose_name='实际完成时间')
    line_supervisor = tables.Column(linkify=True, verbose_name='线路主管')
    registered_at = tables.DateTimeColumn(format='Y-m-d H:i', verbose_name='登记时间')
    re_cutover = tables.Column(linkify=True, verbose_name='再次割接')
    tags = columns.TagColumn(url_name='plugins:netbox_otnfaults:cutovertask_list')

    class Meta(NetBoxTable.Meta):
        model = CutoverTask
        fields = (
            'pk', 'cutover_no', 'status', 'cutover_type', 'registered_at', 'registrant',
            'management_unit', 'management_unit_name', 'cutover_reason',
            'province', 'cutover_location', 'interruption_location_a', 'interruption_location',
            'cutover_longitude', 'cutover_latitude',
            'implementation_unit', 'cutover_contact', 'cutover_contact_phone', 'line_supervisor',
            'planned_cutover_time', 'planned_cutover_times', 'planned_impact_minutes',
            'resource_type', 'cable_route', 'resource_owner', 'maintenance_mode',
            'handling_unit', 'contract',
            'started_at', 'completed_at', 'closed_at',
            'customer_approval_detail', 'is_timeout', 'timeout_reason', 'cutover_result',
            'remaining_issues',
            'rectification_status', 'rectification_measures', 'rectification_description',
            'rectification_subject', 'rectification_progress', 'planned_completion_time',
            'actual_completion_time', 'rectification_completion_description', 're_cutover',
            'comments', 'tags', 'actions',
        )
        default_columns = (
            'cutover_no', 'status', 'cutover_type', 'planned_cutover_time', 'province', 'cutover_location',
            'management_unit', 'implementation_unit', 'cutover_contact', 'cutover_result',
            'is_timeout', 'line_supervisor',
        )

    def value_status(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_status_display())

    def render_status(self, value, record):
        color = record.get_status_color() or 'secondary'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_status_display())

    def value_cutover_type(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_cutover_type_display())

    def render_cutover_type(self, value, record):
        color = record.get_cutover_type_color() or 'secondary'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_cutover_type_display())

    def value_cutover_result(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_cutover_result_display())

    def value_is_timeout(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_is_timeout_display())

    def value_resource_type(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_resource_type_display())

    def value_cable_route(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_cable_route_display())

    def value_resource_owner(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_resource_owner_display())

    def value_maintenance_mode(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_maintenance_mode_display())

    def value_rectification_status(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_rectification_status_display())

    def value_rectification_subject(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_rectification_subject_display())

    def value_rectification_progress(self, value: str | None, record: CutoverTask) -> str:
        return _display_or_empty(record.get_rectification_progress_display())

    @staticmethod
    def _rectification_measures_display(record: CutoverTask) -> str:
        values = record.rectification_measures or []
        model_field = record._meta.get_field('rectification_measures')
        choice_map = dict(model_field.base_field.flatchoices)
        return '、'.join(str(choice_map.get(item, item)) for item in values)

    def render_rectification_measures(
        self,
        value: list[str] | None,
        record: CutoverTask,
    ) -> str:
        return self._rectification_measures_display(record)

    def value_rectification_measures(
        self,
        value: list[str] | None,
        record: CutoverTask,
    ) -> str:
        return self._rectification_measures_display(record)

    def render_planned_cutover_times(self, value: list[object] | None) -> str:
        return _json_export_value(value)

    def value_planned_cutover_times(self, value: list[object] | None) -> str:
        return _json_export_value(value)

    def render_customer_approval_detail(self, value: list[object] | None) -> str:
        return _json_export_value(value)

    def value_customer_approval_detail(self, value: list[object] | None) -> str:
        return _json_export_value(value)


class ExtraFieldColumn(tables.Column):
    def __init__(self, field_name, *args, **kwargs):
        self.field_name = field_name
        kwargs['accessor'] = 'extra_fields'
        super().__init__(*args, **kwargs)

    def render(self, value, record):
        if isinstance(value, dict):
            return value.get(self.field_name, '')
        return ''

    def value(self, value, record):
        if isinstance(value, dict):
            return value.get(self.field_name, '')
        return ''


class CircuitServiceTable(NetBoxTable):
    """电路业务列表表格"""
    special_line_name = tables.Column(
        linkify=True,
        verbose_name='专线名称'
    )
    name = tables.Column(
        verbose_name='电路编号'
    )
    slug = tables.Column(
        verbose_name='缩写'
    )
    service_group = columns.ChoiceFieldColumn(
        verbose_name='业务组'
    )
    business_category = columns.ChoiceFieldColumn(
        verbose_name='业务门类'
    )
    bandwidth = tables.Column(
        verbose_name='带宽(Mbps)'
    )
    business_manager = tables.Column(
        linkify=True,
        verbose_name='业务主管'
    )
    is_external_business = tables.Column(
        verbose_name='对部服务'
    )
    ring_protection = tables.Column(
        verbose_name='环网保护'
    )
    operation_status = columns.ChoiceFieldColumn(
        verbose_name='运行状态'
    )
    sla_level = columns.ChoiceFieldColumn(
        verbose_name='SLA等级'
    )
    billing_start_time = tables.DateColumn(
        format='Y年n月j日',
        verbose_name='计费起始时间'
    )
    billing_end_time = tables.DateColumn(
        format='Y年n月j日',
        verbose_name='计费结束时间'
    )
    created = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='创建时间'
    )
    last_updated = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='修改时间'
    )
    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:circuitservice_list'
    )
    is_important = tables.BooleanColumn(
        verbose_name='是否重要业务'
    )

    # 动态注入扩展列
    for field_name, verbose_name in CircuitService.EXTRA_FIELD_DEFINITIONS:
        locals()[field_name] = ExtraFieldColumn(
            field_name=field_name,
            verbose_name=verbose_name,
            orderable=False
        )

    class Meta(NetBoxTable.Meta):
        model = CircuitService
        fields = (
            'pk', 'special_line_name', 'name', 'slug', 'service_group', 'business_category', 'bandwidth', 'business_manager', 'is_external_business', 'is_important', 'ring_protection', 'operation_status', 'sla_level', 'billing_start_time', 'billing_end_time', 'created', 'last_updated', 'tags',
            *dict(CircuitService.EXTRA_FIELD_DEFINITIONS).keys(),
            'actions',
        )
        default_columns = (
            'business_category', 'service_group', 'special_line_name', 'name', 'bandwidth', 'business_manager', 'is_external_business', 'is_important', 'ring_protection', 'operation_status', 'sla_level',
        )

    def render_service_group(self, value, record):
        return record.get_service_group_display()

    def value_service_group(self, value: str | None, record: CircuitService) -> str:
        return _display_or_empty(record.get_service_group_display())

    def render_business_category(self, value, record):
        if not value:
            return ''
        return record.get_business_category_display()

    def value_business_category(self, value: str | None, record: CircuitService) -> str:
        return _display_or_empty(record.get_business_category_display())

    def render_is_external_business(self, value, record):
        if record.is_external_business:
            return format_html('<span class="badge bg-success text-white">{}</span>', '是')
        return format_html('<span class="badge bg-secondary text-white">{}</span>', '否')

    def value_is_external_business(self, value: bool | None, record: CircuitService) -> str:
        return '是' if record.is_external_business else '否'

    def render_ring_protection(self, value, record):
        if record.ring_protection:
            return format_html('<span class="badge bg-success text-white">{}</span>', '是')
        return format_html('<span class="badge bg-secondary text-white">{}</span>', '否')

    def value_ring_protection(self, value: bool | None, record: CircuitService) -> str:
        return '是' if record.ring_protection else '否'

    def render_operation_status(self, value, record):
        color = record.get_operation_status_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_operation_status_display())

    def value_operation_status(self, value: str | None, record: CircuitService) -> str:
        return _display_or_empty(record.get_operation_status_display())

    def render_sla_level(self, value, record):
        color = record.get_sla_level_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_sla_level_display())

    def value_sla_level(self, value: str | None, record: CircuitService) -> str:
        return _display_or_empty(record.get_sla_level_display())


class SiteHistoryFaultTable(ContractOtnFaultTable):
    """站点历史故障表格 - 用于故障详情页展示同站点发生的历史故障"""
    location_pair = tables.TemplateColumn(
        template_name='netbox_otnfaults/inc/site_history_location_pair.html',
        verbose_name='故障位置（A/Z端站点）',
        orderable=False,
    )
    progress = tables.Column(
        verbose_name='处理进度',
        orderable=False,
        empty_values=(),
    )

    class Meta(ContractOtnFaultTable.Meta):
        exclude = ('id', 'interruption_location_a', 'interruption_location')
        fields = (
            'pk', 'fault_number', 'fault_category', 'location_pair',
            'fault_occurrence_time', 'fault_duration', 'fault_status', 'progress',
        )
        default_columns = (
            'fault_number', 'fault_category', 'location_pair',
            'fault_occurrence_time', 'fault_duration', 'fault_status', 'progress',
        )


class CutoverImpactTable(NetBoxTable):
    """割接影响业务表格"""
    cutover_task = tables.Column(
        linkify=True,
        verbose_name='割接任务'
    )
    service_type = columns.ChoiceFieldColumn(
        verbose_name='业务类型'
    )
    service_name = tables.Column(
        verbose_name='业务名称',
        orderable=False,
        empty_values=()
    )
    service_group = tables.Column(
        verbose_name='业务组',
        orderable=False,
        empty_values=()
    )
    service_site_a = tables.Column(
        linkify=True,
        verbose_name='业务站点A'
    )
    service_site_z = tables.ManyToManyColumn(
        linkify_item=True,
        verbose_name='业务站点Z'
    )
    service_interruption_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='业务中断时间'
    )
    business_impact = columns.ChoiceFieldColumn(
        verbose_name='业务影响'
    )
    service_recovery_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='业务恢复时间'
    )
    service_duration = tables.Column(
        verbose_name='中断历时',
        orderable=False
    )
    coordination_status = columns.ChoiceFieldColumn(
        verbose_name='协调状态'
    )

    tags = columns.TagColumn(
        url_name='plugins:netbox_otnfaults:cutoverimpact_list'
    )

    class Meta(NetBoxTable.Meta):
        model = CutoverImpact
        fields = (
            'pk', 'id', 'cutover_task', 'service_type', 'service_name', 'service_group',
            'service_site_a', 'service_site_z', 'coordination_status',
            'service_duration', 'comments', 'tags', 'actions',
        )
        default_columns = (
            'id', 'cutover_task', 'service_type', 'service_name', 'business_impact',
            'service_interruption_time', 'service_recovery_time', 'coordination_status', 'service_duration',
        )

    def render_service_name(self, record):
        if record.service_type == 'bare_fiber' and record.bare_fiber_service:
            url = record.bare_fiber_service.get_absolute_url()
            name = record.bare_fiber_service.name
            return format_html('<a href="{}">{}</a>', url, name)
        elif record.service_type == 'circuit' and record.circuit_service:
            url = record.circuit_service.get_absolute_url()
            name = str(record.circuit_service)
            return format_html('<a href="{}">{}</a>', url, name)
        return '—'

    def value_service_name(self, record: CutoverImpact) -> str:
        if record.service_type == 'bare_fiber' and record.bare_fiber_service:
            return record.bare_fiber_service.name
        if record.service_type == 'circuit' and record.circuit_service:
            return str(record.circuit_service)
        return ''

    def render_service_group(self, record):
        if record.service_type == 'circuit' and record.circuit_service:
            return record.circuit_service.get_service_group_display()
        return '—'

    def render_service_type(self, value, record):
        color = record.get_service_type_color()
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_service_type_display())

    def value_service_type(self, value: str | None, record: CutoverImpact) -> str:
        return _display_or_empty(record.get_service_type_display())

    def render_coordination_status(self, value, record):
        color = record.get_coordination_status_color() or 'secondary'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_coordination_status_display())

    def value_coordination_status(self, value: str | None, record: CutoverImpact) -> str:
        return _display_or_empty(record.get_coordination_status_display())


    def render_service_duration(self, record):
        info = record.service_duration_info
        if not info:
            return '—'
        color_map = {
            'green': 'linear-gradient(90deg, #28a745, #34ce57)',
            'yellow': 'linear-gradient(90deg, #ffc107, #ffda47)',
            'orange': 'linear-gradient(90deg, #fd7e14, #ff9636)',
            'red': 'linear-gradient(90deg, #dc3545, #f34b5b)',
        }
        fill_bg = color_map.get(info['color'], color_map['green'])
        return format_html(
            '<div style="position:relative;width:120px;height:22px;background:#e9ecef;'
            'border-radius:4px;overflow:hidden;display:inline-block" title="{}">'
            '<div style="position:absolute;left:0;top:0;bottom:0;width:{}%;'
            'border-radius:4px;background:{}"></div>'
            '<span style="position:absolute;width:100%;text-align:center;'
            'font-size:12px;font-weight:400;line-height:22px;color:#000">{}</span>'
            '</div>',
            info['full_text'],
            info['percentage'],
            fill_bg,
            info['display']
        )

    def value_service_duration(self, record: CutoverImpact) -> str:
        return _duration_export_value(record.service_duration_info)


class CutoverImpactSummaryTable(CutoverImpactTable):
    """割接详情页嵌入的精简影响业务表格"""
    class Meta(CutoverImpactTable.Meta):
        fields = (
            'id', 'service_type', 'service_name',
            'service_interruption_time', 'service_recovery_time', 'service_duration',
            'business_impact', 'service_site_a', 'service_site_z', 'coordination_status', 'actions',
        )
        default_columns = (
            'id', 'service_type', 'service_name',
            'service_interruption_time', 'service_recovery_time', 'service_duration', 'coordination_status',
        )
        exclude = ('cutover_task', 'service_group', 'comments', 'tags', 'pk')


class HeavyDutyTable(NetBoxTable):
    """重要保障表格"""
    name = tables.Column(
        linkify=True,
        verbose_name='重保标题'
    )
    type = columns.ChoiceFieldColumn(verbose_name='类型')
    start_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='开始时间'
    )
    end_time = tables.DateTimeColumn(
        format='Y-m-d H:i:s',
        verbose_name='结束时间'
    )
    description = tables.Column(
        verbose_name='重保描述/通知'
    )
    sites = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name='保障站点'
    )
    circuit_services = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name='保障电路'
    )
    bare_fiber_services = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name='保障裸纤'
    )
    actions = columns.ActionsColumn()

    class Meta(NetBoxTable.Meta):
        model = HeavyDuty
        fields = (
            'pk', 'id', 'name', 'type', 'start_time', 'end_time', 'description',
            'sites', 'circuit_services', 'bare_fiber_services', 'actions'
        )
        default_columns = (
            'name', 'type', 'start_time', 'end_time', 'description', 'actions'
        )

    def render_type(self, value, record):
        color = record.get_type_color() or 'secondary'
        return format_html('<span class="badge bg-{} text-white">{}</span>', color, record.get_type_display())

    def value_type(self, value: str | None, record: HeavyDuty) -> str:
        return _display_or_empty(record.get_type_display())


class HeavyDutySiteTable(NetBoxTable):
    """重保详情页关联站点的精简表格"""
    name = tables.Column(
        linkify=True,
        verbose_name='站点名称'
    )
    region = tables.Column(
        verbose_name='区域/省份'
    )
    status = tables.Column(
        verbose_name='状态'
    )

    class Meta(NetBoxTable.Meta):
        model = Site
        fields = ('pk', 'name', 'region', 'status')
        default_columns = ('name', 'region', 'status')
