from netbox.views import generic
from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from utilities.views import register_model_view, ViewTab
from django_tables2 import RequestConfig
from .models import (
    OtnFault, OtnFaultImpact, OtnPath, OtnPathGroup, OtnPathGroupSite,
    BareFiberService, CircuitService, CutoverTask, CutoverImpact, HeavyDuty,
    CutoverCoordinationStatusChoices, ServiceTypeChoices, BusinessImpactChoices,
)
from dcim.models import Site
from .forms import (
    OtnFaultForm, OtnFaultImpactForm, OtnFaultFilterForm, OtnFaultImpactFilterForm, 
    OtnFaultBulkEditForm, OtnFaultImpactBulkEditForm, OtnFaultImportForm, OtnFaultImpactImportForm,
    OtnPathForm, OtnPathFilterForm, OtnPathImportForm, OtnPathBulkEditForm,
    OtnPathGroupForm, OtnPathGroupCopyMembersForm, OtnPathGroupFilterForm, OtnPathGroupSiteForm,
    BareFiberServiceForm, BareFiberServiceFilterForm, BareFiberServiceImportForm, BareFiberServiceBulkEditForm,
    CircuitServiceForm, CircuitServiceFilterForm, CircuitServiceImportForm, CircuitServiceBulkEditForm,
    CutoverTaskForm, CutoverTaskFilterForm, CutoverTaskImportForm, CutoverTaskBulkEditForm,
    CutoverImpactForm, CutoverImpactFilterForm, CutoverImpactImportForm, CutoverImpactBulkEditForm,
    CutoverFaultGenerationForm,
    HeavyDutyForm, HeavyDutyFilterForm, HeavyDutyImportForm, HeavyDutyBulkEditForm
)
from .filtersets import OtnFaultFilterSet, OtnFaultImpactFilterSet, OtnPathFilterSet, OtnPathGroupFilterSet, BareFiberServiceFilterSet, CircuitServiceFilterSet, CutoverTaskFilterSet, CutoverImpactFilterSet, HeavyDutyFilterSet
from .tables import (
    OtnFaultTable, OtnFaultImpactTable, OtnPathTable, OtnPathGroupTable,
    OtnPathGroupSiteTable, BareFiberServiceTable, CircuitServiceTable,
    OtnFaultImpactSummaryTable, OtnFaultImpactDetailTable, SiteHistoryFaultTable,
    CutoverTaskTable,
    CutoverImpactTable, CutoverImpactSummaryTable,
    HeavyDutyTable, HeavyDutySiteTable
)
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from datetime import timedelta
from django.views.generic import View
from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db import DatabaseError, transaction
from django.db.models import Count, Q
import json
from typing import Any
from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import PermissionDenied, ValidationError
from django.conf import settings
from django.urls import reverse
from urllib.parse import urlencode
from secrets import token_urlsafe
import logging
from .map_modes import get_mode_config
from .statistics_period import build_period_display
from .statistics_views import (
    _apply_physical_province_filter,
    _parse_selected_provinces,
    _parse_time_range,
    get_cable_break_base_queryset,
    truncate_sla,
)
from .services.map_preferences import (
    build_map_preference_context,
    get_user_map_style_config,
    save_user_map_style_config,
)
from .utils import build_fault_colors_config, get_hex_color
from .template_content import build_contract_fault_context
from .services.fault_map_data import (
    build_fault_map_payload,
    build_statistics_cable_break_map_payload,
    get_sites_data,
    build_cutover_map_payload,
)
from .services.fault_coordinates import (
    path_geometry_coordinates,
    resolve_fault_coordinates,
    resolve_cutover_coordinates,
    resolve_location_coordinates,
)
from .services.cutover_fault_generation import (
    build_fault_initial_data,
    create_fault_from_cutover,
)
from .view_mixins import ExcelFriendlyCSVExportMixin


logger = logging.getLogger(__name__)


def get_plugin_settings():
    """获取插件配置"""
    return settings.PLUGINS_CONFIG.get('netbox_otnfaults', {})


def _format_statistics_map_period_label(filter_type, start_date, end_date, now) -> str:
    period = build_period_display(start_date, end_date, now)
    start_text = period.get('start', '').replace('-', '.')
    end_value = period.get('end', '')
    end_text = end_value.replace('-', '.') if end_value else ''

    if filter_type == 'month':
        title = f"月统计 {start_date.year}年{start_date.month}月"
    elif filter_type == 'quarter':
        quarter = ((start_date.month - 1) // 3) + 1
        title = f"季度统计 {start_date.year}年第{quarter}季度"
    elif filter_type == 'half':
        half_label = '上半年' if start_date.month <= 6 else '下半年'
        title = f"半年统计 {start_date.year}年{half_label}"
    elif filter_type == 'week':
        title = f"周统计 {start_date.year}年{start_date.month}月{start_date.day}日"
    else:
        title = f"年统计 {start_date.year}年"

    return f"{title}（{start_text}至{end_text}）"


class OtnFaultListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """OTN故障列表视图"""
    queryset = OtnFault.objects.annotate(
        bare_fiber_not_interrupted_count=Count(
            'impacts',
            filter=Q(
                impacts__service_type=ServiceTypeChoices.BARE_FIBER,
                impacts__business_impact=BusinessImpactChoices.NOT_INTERRUPTED,
            ),
            distinct=True,
        ),
        bare_fiber_interrupted_count=Count(
            'impacts',
            filter=Q(
                impacts__service_type=ServiceTypeChoices.BARE_FIBER,
                impacts__business_impact=BusinessImpactChoices.INTERRUPTED,
            ),
            distinct=True,
        ),
        circuit_not_interrupted_count=Count(
            'impacts',
            filter=Q(
                impacts__service_type=ServiceTypeChoices.CIRCUIT,
                impacts__business_impact=BusinessImpactChoices.NOT_INTERRUPTED,
            ),
            distinct=True,
        ),
        circuit_interrupted_count=Count(
            'impacts',
            filter=Q(
                impacts__service_type=ServiceTypeChoices.CIRCUIT,
                impacts__business_impact=BusinessImpactChoices.INTERRUPTED,
            ),
            distinct=True,
        ),
    )
    table = OtnFaultTable
    filterset = OtnFaultFilterSet
    filterset_form = OtnFaultFilterForm
    template_name = 'netbox_otnfaults/otnfault_list.html'

class OtnFaultBulkImportView(generic.BulkImportView):
    """OTN故障批量导入视图"""
    queryset = OtnFault.objects.all()
    model = OtnFault
    model_form = OtnFaultImportForm
    table = OtnFaultTable

from django.http import JsonResponse

class ContractOtnFaultFragmentView(PermissionRequiredMixin, View):
    """Render only the related-fault card for an HTMX request."""

    permission_required = 'netbox_otnfaults.view_otnfault'

    def get(self, request: HttpRequest, contract_id: int) -> HttpResponse:
        context = build_contract_fault_context(request, contract_id)
        return render(
            request,
            'netbox_otnfaults/inc/contract_otn_faults.html',
            context,
        )

class OtnFaultMapDataView(PermissionRequiredMixin, View):
    """OTN故障地图数据视图 (Async API)"""
    permission_required = 'netbox_otnfaults.view_otnfault'
    
    def get(self, request):
        # 检查请求模式
        mode = request.GET.get('mode', 'fault')
        
        if request.GET.get('cutover_only') == '1':
            cutover_status = request.GET.getlist('cutover_status') or request.GET.getlist('cutover_status[]')
            cutover_time_range = request.GET.get('cutover_time_range', 'all')
            if not cutover_status:
                return JsonResponse({'cutover_data': []})
            cutover_data = build_cutover_map_payload(
                status_list=cutover_status, time_range=cutover_time_range
            )
            return JsonResponse({'cutover_data': cutover_data})

        # 获取站点数据 (所有模式都需要)
        sites_data = get_sites_data()
        
        # 根据模式返回不同数据
        if mode != 'fault':
            # 路径、路径组、位置模式只需要站点数据
            return JsonResponse({
                'sites_data': sites_data
            })
        
        # 解析割接过滤参数
        cutover_status = request.GET.getlist('cutover_status') or request.GET.getlist('cutover_status[]')
        cutover_time_range = request.GET.get('cutover_time_range', 'all')
        
        payload = build_fault_map_payload()
        cutover_data = build_cutover_map_payload(status_list=cutover_status, time_range=cutover_time_range)
        
        return JsonResponse({
            'sites_data': sites_data,
            'heatmap_data': payload['heatmap_data'],
            'marker_data': payload['marker_data'],
            'cutover_data': cutover_data,
        })


class MapPreferenceView(PermissionRequiredMixin, View):
    """Current user's per-map-mode style preference endpoint."""

    permission_required = 'netbox_otnfaults.view_otnfault'

    def get(self, request, map_mode: str):
        return JsonResponse({
            'schema_version': 1,
            'style_config': get_user_map_style_config(request.user, map_mode),
        })

    def post(self, request, map_mode: str):
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': '无效的 JSON 请求体'}, status=400)

        if not isinstance(payload, dict):
            return JsonResponse({'error': '请求体必须是 JSON 对象'}, status=400)

        raw_style_config = payload.get('style_config', payload)
        if not isinstance(raw_style_config, dict):
            return JsonResponse({'error': 'style_config 必须是 JSON 对象'}, status=400)

        try:
            normalized = save_user_map_style_config(request.user, map_mode, raw_style_config)
        except ValidationError as exc:
            return JsonResponse({'error': '; '.join(exc.messages)}, status=400)
        except Exception as exc:
            logger.exception("Failed to save map style preference for user=%s mode=%s", request.user, map_mode)
            if settings.DEBUG:
                message = f"{exc.__class__.__name__}: {exc}"
            else:
                message = "保存地图样式失败，请查看 NetBox 服务端日志。"
            return JsonResponse({'error': message}, status=500)

        return JsonResponse({'schema_version': 1, 'style_config': normalized})

class OtnFaultGlobeMapView(PermissionRequiredMixin, View):
    """OTN一张图（地球模式）视图"""
    permission_required = 'netbox_otnfaults.view_otnfault'

    def get(self, request):
        # 获取插件配置
        plugin_settings = get_plugin_settings()
        
        # 获取模式配置
        mode_config = get_mode_config('fault')
        
        # 构建 header_actions 的实际 URL
        for action in mode_config.get('header_actions', []):
            action['url'] = reverse(action['url_name'])
        
        return render(request, 'netbox_otnfaults/unified_map.html', {
            # 模式配置
            'map_mode': 'fault',
            'mode_config': mode_config,
            'header_info': None,
            'layers_config': json.dumps(mode_config.get('layers', {})),
            'projection': mode_config.get('projection', 'mercator'),
            
            # 基础配置 (API Key, Center, etc.)
            'apikey': plugin_settings.get('map_api_key', ''),
            'map_center': json.dumps(plugin_settings.get('map_default_center', [112.53, 33.00])),
            'map_zoom': plugin_settings.get('map_default_zoom', 4.2),
            'use_local_basemap': plugin_settings.get('use_local_basemap', False),
            'local_tiles_url': plugin_settings.get('local_tiles_url', ''),
            'local_glyphs_url': plugin_settings.get('local_glyphs_url', ''),
            'otn_paths_pmtiles_url': plugin_settings.get('otn_paths_pmtiles_url', ''),
            'path_group_overlays_url': reverse('plugins-api:netbox_otnfaults-api:path-group-map-overlays'),
            
            # 动态数据 URL
            'map_data_url': reverse('plugins:netbox_otnfaults:otnfault_map_data'),

            # 辅助数据
            'fault_list_url': reverse('plugins:netbox_otnfaults:otnfault_list'),
            'colors_config': json.dumps(build_fault_colors_config(), cls=DjangoJSONEncoder),

            # 调试模式参数
            'debug_mode': False,
            'show_debug_panel': False,
            'debug_date': '2025-12-05 00:00:00',
            **build_map_preference_context(request, 'fault'),
        })

class StatisticsCableBreakMapView(PermissionRequiredMixin, View):
    """Map view for cable-break faults selected by the statistics page period."""
    permission_required = 'netbox_otnfaults.view_otnfault'

    def get(self, request):
        plugin_settings = get_plugin_settings()
        mode_config = get_mode_config('statistics_cable_break')

        time_keys = ['filter_type', 'year', 'half', 'quarter', 'month', 'week']
        time_params = {
            key: request.GET.get(key)
            for key in time_keys
            if request.GET.get(key) not in [None, '']
        }
        selected_provinces = _parse_selected_provinces(request)
        query_params = list(time_params.items()) + [('provinces', province) for province in selected_provinces]
        map_data_url = reverse('plugins:netbox_otnfaults:statistics_cable_break_map_data')
        if query_params:
            map_data_url = f"{map_data_url}?{urlencode(query_params)}"

        is_embedded_map = request.GET.get('modal') == 'true'
        start_date, end_date, _prev_start_date, _prev_end_date, _yoy_start_date, _yoy_end_date, filter_type = _parse_time_range(request)
        now = timezone.localtime()

        return render(request, 'netbox_otnfaults/unified_map.html', {
            'map_mode': 'statistics_cable_break',
            'mode_config': mode_config,
            'header_info': None,
            'layers_config': json.dumps(mode_config.get('layers', {})),
            'projection': mode_config.get('projection', 'mercator'),
            'map_data_url': map_data_url,
            'map_period_label': _format_statistics_map_period_label(filter_type, start_date, end_date, now),
            'apikey': plugin_settings.get('map_api_key', ''),
            'map_center': json.dumps(plugin_settings.get('map_default_center', [112.53, 33.00])),
            'map_zoom': plugin_settings.get('map_default_zoom', 4.2),
            'use_local_basemap': plugin_settings.get('use_local_basemap', False),
            'local_tiles_url': plugin_settings.get('local_tiles_url', ''),
            'local_glyphs_url': plugin_settings.get('local_glyphs_url', ''),
            'otn_paths_pmtiles_url': plugin_settings.get('otn_paths_pmtiles_url', ''),
            'fault_list_url': reverse('plugins:netbox_otnfaults:otnfault_list'),
            'colors_config': json.dumps(build_fault_colors_config(), cls=DjangoJSONEncoder),
            'is_picker': False,
            'is_embedded_map': request.GET.get('modal') == 'true',
            'is_minimal_map': is_embedded_map,
            'disable_3d_buildings': True,
            'debug_mode': False,
            'show_debug_panel': False,
            'debug_date': '2025-12-05 00:00:00',
            **build_map_preference_context(request, 'statistics_cable_break'),
        })


class StatisticsCableBreakMapDataAPI(PermissionRequiredMixin, View):
    """Async map data for cable-break faults in the statistics page period."""
    permission_required = 'netbox_otnfaults.view_otnfault'

    def get(self, request):
        start_date, end_date, _prev_start_date, _prev_end_date, _yoy_start_date, _yoy_end_date, _filter_type = _parse_time_range(request)
        now = timezone.localtime()
        selected_provinces = _parse_selected_provinces(request)
        base_qs = _apply_physical_province_filter(
            get_cable_break_base_queryset(start_date, end_date),
            selected_provinces,
        )
        fault_qs = (
            base_qs
            .select_related('province', 'interruption_location_a', 'handling_unit')
            .prefetch_related('interruption_location', 'images', 'impacts', 'secondary_impacts')
        )
        faults = list(fault_qs)

        payload = build_statistics_cable_break_map_payload(faults, end_date, now)
        return JsonResponse({
            'sites_data': get_sites_data(),
            'heatmap_data': payload['heatmap_data'],
            'marker_data': payload['marker_data'],
            'skipped_count': payload['skipped_count'],
            'defaulted_count': payload['defaulted_count'],
        })

@register_model_view(OtnFault)
class OtnFaultView(generic.ObjectView):
    """OTN故障详情视图"""
    queryset = OtnFault.objects.all()

    def get_extra_context(self, request, instance):
        impacts = (instance.impacts.all() | instance.secondary_impacts.all()).distinct()
        table = OtnFaultImpactSummaryTable(impacts, prefix='impact-')
        
        # 获取 per_page，支持 25/50/100/250/500，默认 25
        per_page = request.GET.get('per_page', 25)
        try:
            per_page = int(per_page)
        except ValueError:
            per_page = 25

        # 影响业务分页
        impacts_page = request.GET.get('impacts_page', 1)
        try:
            impacts_page = int(impacts_page)
        except ValueError:
            impacts_page = 1

        RequestConfig(request).configure(table)
        table.paginate(page=impacts_page, per_page=per_page)

        if not (instance.interruption_reason == 'cable_rectification' and instance.interruption_reason_detail == 'planned_reporting'):
            table.exclude = ('coordination_status',)

        # -- 站点历史故障 --
        from django.db.models import Q

        site_ids = set()
        if instance.interruption_location_a_id:
            site_ids.add(instance.interruption_location_a_id)
        site_ids.update(
            instance.interruption_location.values_list('pk', flat=True)
        )

        if site_ids:
            site_faults_qs = OtnFault.objects.filter(
                Q(interruption_location_a__in=site_ids) |
                Q(interruption_location__in=site_ids)
            ).exclude(pk=instance.pk).distinct()
        else:
            site_faults_qs = OtnFault.objects.none()

        site_time_filter = request.GET.get('site_time_filter', 'all')
        now = timezone.localtime()
        if site_time_filter == 'this_week':
            start = (now - timedelta(days=now.weekday())).replace(
                hour=0, minute=0, second=0, microsecond=0)
            site_faults_qs = site_faults_qs.filter(fault_occurrence_time__gte=start)
        elif site_time_filter == 'this_month':
            start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            site_faults_qs = site_faults_qs.filter(fault_occurrence_time__gte=start)
        elif site_time_filter == 'this_year':
            start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            site_faults_qs = site_faults_qs.filter(fault_occurrence_time__gte=start)
        elif site_time_filter == 'last_7_days':
            site_faults_qs = site_faults_qs.filter(
                fault_occurrence_time__gte=now - timedelta(days=7))
        elif site_time_filter == 'last_30_days':
            site_faults_qs = site_faults_qs.filter(
                fault_occurrence_time__gte=now - timedelta(days=30))

        site_fault_count = site_faults_qs.count()
        total_seconds = 0
        recovered_count = 0
        for fault in site_faults_qs:
            if fault.fault_occurrence_time and fault.fault_recovery_time:
                duration = fault.fault_recovery_time - fault.fault_occurrence_time
                total_seconds += duration.total_seconds()
                recovered_count += 1
        site_total_hours = round(total_seconds / 3600, 2)
        site_avg_hours = round(
            total_seconds / recovered_count / 3600, 2
        ) if recovered_count > 0 else 0

        site_faults_table = SiteHistoryFaultTable(site_faults_qs, prefix='site-')
        for col in ('pk', 'id', 'actions', 'duty_officer', 'progress'):
            if col in site_faults_table.columns:
                site_faults_table.columns.hide(col)
        
        # 站点历史故障分页
        site_page = request.GET.get('site_page', 1)
        try:
            site_page = int(site_page)
        except ValueError:
            site_page = 1

        RequestConfig(request).configure(site_faults_table)
        site_faults_table.paginate(page=site_page, per_page=per_page)

        return {
            'impacts_table': table,
            'site_faults_table': site_faults_table,
            'site_time_filter': site_time_filter,
            'site_fault_count': site_fault_count,
            'site_total_hours': site_total_hours,
            'site_avg_hours': site_avg_hours,
            'per_page': per_page,
        }

class OtnFaultEditView(generic.ObjectEditView):
    """OTN故障编辑视图"""
    queryset = OtnFault.objects.all()
    form = OtnFaultForm
    template_name = 'netbox_otnfaults/otnfault_edit.html'

    def get(self, request, *args, **kwargs):
        """
        GET request handler
            Overrides the ObjectEditView function to include form initialization
            with default duty officer as current user

        Args:
            request: The current request
        """
        obj = self.get_object(**kwargs)
        obj = self.alter_object(obj, request, args, kwargs)
        model = self.queryset.model

        initial_data = {}
        # 如果是创建新记录，设置默认值守人员为当前登录用户
        if not obj.pk and request.user.is_authenticated:
            initial_data['duty_officer'] = request.user

        form = self.form(instance=obj, initial=initial_data)

        return render(
            request,
            self.template_name,
            {
                'model': model,
                'object': obj,
                'form': form,
                'return_url': self.get_return_url(request, obj),
                **self.get_extra_context(request, obj),
            },
        )

    def post(self, request, *args, **kwargs):
        obj = self.get_object(**kwargs)
        
        # 1. 检查是不是超级用户
        if not request.user.is_superuser:
            # 拷贝一份 post 数据使其可变，用以修正非主管用户由于 disabled 属性未提交字段时的数据丢失，
            # 或者是强行将其越权提交重置为数据库中的原有值，从而不限制其对其他常规字段的正常保存。
            post_data = request.POST.copy()
            
            if obj.pk:
                # 编辑已有故障
                # 1.1 校验线路主管复核修改权
                if obj.line_manager != request.user:
                    if obj.manager_reviewed:
                        post_data['manager_reviewed'] = 'on'
                    else:
                        post_data.pop('manager_reviewed', None)
                        
                # 1.2 校验网管人员复核修改权
                orig_ops_managers = list(obj.operations_manager.all())
                if request.user not in orig_ops_managers:
                    if obj.noc_reviewed:
                        post_data['noc_reviewed'] = 'on'
                    else:
                        post_data.pop('noc_reviewed', None)
            else:
                # 新建故障时，任何人皆不能勾选复核，强行将其剥除
                post_data.pop('manager_reviewed', None)
                post_data.pop('noc_reviewed', None)
                
            # 将重写后的数据覆盖写回 request.POST
            request.POST = post_data
            
        return super().post(request, *args, **kwargs)

class OtnFaultDeleteView(generic.ObjectDeleteView):
    """OTN故障删除视图"""
    queryset = OtnFault.objects.all()

class OtnFaultBulkDeleteView(generic.BulkDeleteView):
    """OTN故障批量删除视图"""
    queryset = OtnFault.objects.all()
    table = OtnFaultTable

# 使用装饰器注册批量编辑视图
# path='edit' 告诉 NetBox 这是批量编辑视图
# detail=False 表示这不是针对单个对象的视图
@register_model_view(OtnFault, 'bulk_edit', path='edit', detail=False)
class OtnFaultBulkEditView(generic.BulkEditView):
    """OTN故障批量编辑视图"""
    queryset = OtnFault.objects.all()
    filterset = OtnFaultFilterSet
    table = OtnFaultTable
    form = OtnFaultBulkEditForm
    template_name = 'netbox_otnfaults/datetime_bulk_edit.html'
    
    def get_required_permission(self):
        return 'netbox_otnfaults.change_otnfault'
    
    def get_object(self, **kwargs):
        """批量编辑不需要单个对象，返回 None"""
        return None
    
    def get_return_url(self, request, obj=None):
        """返回故障列表页的 URL"""
        from django.urls import reverse
        return reverse('plugins:netbox_otnfaults:otnfault_list')

class OtnFaultImpactListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """故障影响业务列表视图"""
    queryset = OtnFaultImpact.objects.all()
    table = OtnFaultImpactTable
    filterset = OtnFaultImpactFilterSet
    filterset_form = OtnFaultImpactFilterForm
    template_name = 'netbox_otnfaults/otnfaultimpact_list.html'

class OtnFaultImpactBulkImportView(generic.BulkImportView):
    """故障影响业务批量导入视图"""
    queryset = OtnFaultImpact.objects.all()
    model = OtnFaultImpact
    model_form = OtnFaultImpactImportForm
    table = OtnFaultImpactTable

@register_model_view(OtnFaultImpact)
class OtnFaultImpactView(generic.ObjectView):
    """故障影响业务详情视图"""
    queryset = OtnFaultImpact.objects.all()

class OtnFaultImpactEditView(generic.ObjectEditView):
    """故障影响业务编辑视图"""
    queryset = OtnFaultImpact.objects.all()
    form = OtnFaultImpactForm
    template_name = 'netbox_otnfaults/otnfaultimpact_edit.html'

    repeat_session_key = 'otnfaultimpact_addanother'

    def get_repeat_initial(self, request: HttpRequest) -> dict[str, Any]:
        """保留表单原始值（包括空值和多选），仅传递当前业务类型适用的字段。"""
        fields = [
            'otn_fault', 'secondary_faults', 'service_type', 'business_impact',
            'service_interruption_time', 'service_recovery_time',
            'coordination_status', 'comments', 'tags', 'service_site_a', 'service_site_z',
        ]
        if request.POST.get('service_type') == ServiceTypeChoices.CIRCUIT:
            fields.extend(['circuit_business_category', 'circuit_service_group'])
        elif request.POST.get('service_type') == ServiceTypeChoices.BARE_FIBER:
            fields.append('bare_fiber_service')
        multiple_fields = {'secondary_faults', 'service_site_z', 'tags'}
        return {
            name: request.POST.getlist(name) if name in multiple_fields else request.POST.get(name, '')
            for name in fields
        }

    def get_extra_context(self, request, obj):
        return super().get_extra_context(request, obj) or {}

    def get_return_url(self, request, obj=None):
        if obj and getattr(obj, 'pk', None):
            return obj.get_absolute_url()
        return reverse('plugins:netbox_otnfaults:otnfaultimpact_list')

    def get(self, request, *args, **kwargs):
        """
        GET request handler
            Overrides the ObjectEditView function to include form initialization
            with data from the parent fault object

        Args:
            request: The current request
        """
        obj = self.get_object(**kwargs)
        obj = self.alter_object(obj, request, args, kwargs)
        model = self.queryset.model

        # 从URL参数获取初始数据
        initial_data = {}
        otn_fault_id = request.GET.get('otn_fault')
        if otn_fault_id:
            try:
                fault = OtnFault.objects.get(pk=otn_fault_id)
                initial_data['otn_fault'] = otn_fault_id
                
                # 设置时间字段的默认值
                if fault.fault_occurrence_time:
                    initial_data['service_interruption_time'] = fault.fault_occurrence_time
                if fault.fault_recovery_time:
                    initial_data['service_recovery_time'] = fault.fault_recovery_time
                if fault.interruption_location_a_id:
                    initial_data['service_site_a'] = fault.interruption_location_a_id
                z_site_ids = list(fault.interruption_location.values_list('pk', flat=True))
                if z_site_ids:
                    initial_data['service_site_z'] = z_site_ids
                    
            except (OtnFault.DoesNotExist, ValueError):
                pass

        # 会话中的初值只用于下一次新增；普通新增、编辑和切换直接故障不受影响。
        if not obj.pk:
            token = request.GET.get('_repeat')
            repeated = request.session.get(self.repeat_session_key, {}).get(token, {})
            if repeated and repeated.get('otn_fault') == otn_fault_id:
                initial_data.update(repeated)

        form = self.form(instance=obj, initial=initial_data)

        return render(
            request,
            self.template_name,
            {
                'model': model,
                'object': obj,
                'form': form,
                'return_url': self.get_return_url(request, obj),
                **(self.get_extra_context(request, obj) or {}),
            },
        )

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        
        if response.status_code == 302:
            if '_addanother' in request.POST:
                token = token_urlsafe(16)
                # 每次新增独立标识，避免多标签页串值；限制保留数量，防止会话持续增长。
                pending = request.session.get(self.repeat_session_key, {})
                pending[token] = self.get_repeat_initial(request)
                request.session[self.repeat_session_key] = dict(list(pending.items())[-10:])
                query = urlencode({'otn_fault': request.POST.get('otn_fault', ''), '_repeat': token})
                add_url = reverse('plugins:netbox_otnfaults:otnfaultimpact_add')
                response['Location'] = f"{add_url}?{query}"
            else:
                if hasattr(self, 'object') and getattr(self.object, 'pk', None):
                    response['Location'] = self.object.get_absolute_url()
                
        return response

class OtnFaultImpactBulkDeleteView(generic.BulkDeleteView):
    """故障影响业务批量删除视图"""
    queryset = OtnFaultImpact.objects.all()
    table = OtnFaultImpactTable

@register_model_view(OtnFaultImpact, 'bulk_edit', path='edit', detail=False)
class OtnFaultImpactBulkEditView(generic.BulkEditView):
    """故障影响业务批量编辑视图"""
    queryset = OtnFaultImpact.objects.all()
    filterset = OtnFaultImpactFilterSet
    table = OtnFaultImpactTable
    form = OtnFaultImpactBulkEditForm
    template_name = 'netbox_otnfaults/datetime_bulk_edit.html'
    
    def get_required_permission(self):
        return 'netbox_otnfaults.change_otnfaultimpact'
    
    def get_object(self, **kwargs):
        return None
    
    def get_return_url(self, request, obj=None):
        from django.urls import reverse
        return reverse('plugins:netbox_otnfaults:otnfaultimpact_list')

class OtnFaultImpactDeleteView(generic.ObjectDeleteView):
    """故障影响业务删除视图"""
    queryset = OtnFaultImpact.objects.all()

class OtnPathListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """光缆路径列表视图"""
    queryset = OtnPath.objects.all()
    table = OtnPathTable
    filterset = OtnPathFilterSet
    filterset_form = OtnPathFilterForm

@register_model_view(OtnPath)
class OtnPathView(generic.ObjectView):
    """光缆路径详情视图"""
    queryset = OtnPath.objects.all()

class OtnPathEditView(generic.ObjectEditView):
    """光缆路径编辑视图"""
    queryset = OtnPath.objects.all()
    form = OtnPathForm

class OtnPathDeleteView(generic.ObjectDeleteView):
    """光缆路径删除视图"""
    queryset = OtnPath.objects.all()

class OtnPathBulkImportView(generic.BulkImportView):
    """光缆路径批量导入视图"""
    queryset = OtnPath.objects.all()
    model = OtnPath
    model_form = OtnPathImportForm
    table = OtnPathTable

class OtnPathBulkDeleteView(generic.BulkDeleteView):
    """光缆路径批量删除视图"""
    queryset = OtnPath.objects.all()
    table = OtnPathTable

@register_model_view(OtnPath, 'bulk_edit', path='edit', detail=False)
class OtnPathBulkEditView(generic.BulkEditView):
    """光缆路径批量编辑视图 - 支持路径组的批量添加/移除"""
    queryset = OtnPath.objects.all()
    filterset = OtnPathFilterSet
    table = OtnPathTable
    form = OtnPathBulkEditForm

    def post_save_operations(self, form, obj):
        """在对象保存后处理多对多关系的批量添加/移除"""
        # 处理添加到路径组
        add_groups = form.cleaned_data.get('add_groups')
        if add_groups:
            for group in add_groups:
                group.paths.add(obj)

        # 处理从路径组移除
        remove_groups = form.cleaned_data.get('remove_groups')
        if remove_groups:
            for group in remove_groups:
                group.paths.remove(obj)


# ========== 路径组视图 ==========

class OtnPathGroupListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """路径组列表视图"""
    queryset = OtnPathGroup.objects.all()
    table = OtnPathGroupTable
    filterset = OtnPathGroupFilterSet
    filterset_form = OtnPathGroupFilterForm


@register_model_view(OtnPathGroup)
class OtnPathGroupView(generic.ObjectView):
    """路径组详情视图"""
    queryset = OtnPathGroup.objects.all()

    def get_extra_context(self, request, instance):
        # 获取每页数量，默认25
        per_page = request.GET.get('per_page', 25)
        try:
            per_page = int(per_page)
        except ValueError:
            per_page = 25
        
        # 显示该路径组下的所有路径（只读模式，不显示操作按钮）
        paths_table = OtnPathTable(instance.paths.all())
        # 排除复选框和操作按钮列，使表格只读
        paths_table.columns.hide('pk')
        paths_table.columns.hide('actions')
        # 配置路径分页
        RequestConfig(request, paginate={'per_page': per_page}).configure(paths_table)

        # 显示该路径组下的所有站点
        sites_table = OtnPathGroupSiteTable(instance.group_sites.all())
        sites_table.columns.hide('pk') if 'pk' in sites_table.columns else None
        # 配置站点分页（使用独立的页码参数）
        sites_page = request.GET.get('sites_page', 1)
        try:
            sites_page = int(sites_page)
        except ValueError:
            sites_page = 1
        sites_table.paginate(page=sites_page, per_page=per_page)
        
        return {
            'paths_table': paths_table,
            'sites_table': sites_table,
            'per_page': per_page,
        }


class OtnPathGroupEditView(generic.ObjectEditView):
    """路径组编辑视图"""
    queryset = OtnPathGroup.objects.all()
    form = OtnPathGroupForm


class OtnPathGroupClearMembersView(View):
    """清除路径组成员并在详情页显示操作结果。"""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        member_type = request.POST.get('member_type')
        if member_type not in ('paths', 'sites'):
            return HttpResponseBadRequest('无效的路径组成员类型。')

        groups = OtnPathGroup.objects.restrict(request.user, 'view')
        if member_type == 'paths':
            groups = groups.restrict(request.user, 'change')
        elif not request.user.has_perm('netbox_otnfaults.add_otnpathgroupsite'):
            raise PermissionDenied

        group = get_object_or_404(groups, pk=pk)
        try:
            if member_type == 'paths':
                summary = f'成功清除 {group.clear_paths()} 条路径'
            else:
                summary = f'成功清除 {group.clear_sites()} 个站点'
        except DatabaseError:
            logger.exception('Failed to clear %s from path group %s', member_type, pk)
            messages.error(request, '清除失败，请稍后重试。')
        else:
            messages.success(request, summary)

        return redirect(group.get_absolute_url())


class OtnPathGroupCopyMembersView(PermissionRequiredMixin, View):
    """将其他路径组的站点与路径复制到当前路径组"""
    permission_required = 'netbox_otnfaults.change_otnpathgroup'
    template_name = 'netbox_otnfaults/otnpathgroup_copy_members.html'

    def get_target_group(self, pk: int) -> OtnPathGroup:
        return get_object_or_404(OtnPathGroup, pk=pk)

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        target_group = self.get_target_group(pk)
        form = OtnPathGroupCopyMembersForm(target_group=target_group)
        return render(request, self.template_name, {
            'model': OtnPathGroup,
            'object': target_group,
            'form': form,
            'return_url': target_group.get_absolute_url(),
        })

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        target_group = self.get_target_group(pk)
        form = OtnPathGroupCopyMembersForm(target_group=target_group, data=request.POST)

        if not form.is_valid():
            return render(request, self.template_name, {
                'model': OtnPathGroup,
                'object': target_group,
                'form': form,
                'return_url': target_group.get_absolute_url(),
            })

        source_group = form.cleaned_data['source_group']
        mode = form.cleaned_data['mode']
        copied_paths, copied_sites, skipped_paths, skipped_sites = self.copy_members(
            source_group=source_group,
            target_group=target_group,
            mode=mode,
        )
        messages.success(
            request,
            (
                f'已从“{source_group}”复制 {copied_paths} 条路径、{copied_sites} 个站点到“{target_group}”。'
                f' 跳过已存在路径 {skipped_paths} 条、站点 {skipped_sites} 个。'
            )
        )
        return redirect(target_group.get_absolute_url())

    def copy_members(
        self,
        source_group: OtnPathGroup,
        target_group: OtnPathGroup,
        mode: str,
    ) -> tuple[int, int, int, int]:
        with transaction.atomic():
            source_paths = list(source_group.paths.all())
            existing_path_ids = set(target_group.paths.values_list('pk', flat=True))
            existing_site_ids = set(
                target_group.group_sites.values_list('site_id', flat=True)
            )

            if mode == 'replace':
                target_group.paths.clear()
                target_group.group_sites.all().delete()
                existing_path_ids = set()
                existing_site_ids = set()

            target_group.paths.add(*source_group.paths.all())
            copied_paths = sum(1 for path in source_paths if path.pk not in existing_path_ids)
            skipped_paths = len(source_paths) - copied_paths
            copied_sites = 0
            skipped_sites = 0

            for source_site in source_group.group_sites.order_by('position', 'pk'):
                if source_site.site_id in existing_site_ids:
                    skipped_sites += 1
                    continue

                copied_site = OtnPathGroupSite.objects.create(
                    path_group=target_group,
                    site=source_site.site,
                    role=source_site.role,
                    position=source_site.position,
                    comments=source_site.comments,
                )
                copied_site.tags.set(source_site.tags.all())
                existing_site_ids.add(source_site.site_id)
                copied_sites += 1

        return copied_paths, copied_sites, skipped_paths, skipped_sites


class OtnPathGroupDeleteView(generic.ObjectDeleteView):
    """路径组删除视图"""
    queryset = OtnPathGroup.objects.all()


class OtnPathGroupBulkDeleteView(generic.BulkDeleteView):
    """路径组批量删除视图"""
    queryset = OtnPathGroup.objects.all()
    table = OtnPathGroupTable


class OtnPathGroupSiteEditView(generic.ObjectEditView):
    """路径组站点关联编辑视图"""
    queryset = OtnPathGroupSite.objects.all()
    form = OtnPathGroupSiteForm

    def get_return_url(self, request, obj=None):
        if obj and obj.pk:
            return obj.path_group.get_absolute_url()
            
        group_id = request.GET.get('path_group')
        if group_id:
            try:
                return OtnPathGroup.objects.get(pk=group_id).get_absolute_url()
            except OtnPathGroup.DoesNotExist:
                pass
                
        return reverse('plugins:netbox_otnfaults:otnpathgroup_list')

    def get(self, request, *args, **kwargs):
        obj = self.get_object(**kwargs)
        model = self.queryset.model

        initial_data = {}
        group_id = request.GET.get('path_group')
        if group_id:
            initial_data['path_group'] = group_id

        form = self.form(instance=obj, initial=initial_data)

        return render(request, self.template_name, {
            'model': model,
            'object': obj,
            'form': form,
            'return_url': self.get_return_url(request, obj),
        })

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        
        if response.status_code == 302:
            if '_addanother' in request.POST:
                path_group_id = request.POST.get('path_group')
                if path_group_id:
                    location = response['Location']
                    delimiter = '&' if '?' in location else '?'
                    response['Location'] = f"{location}{delimiter}path_group={path_group_id}"
                    
        return response

class OtnPathGroupSiteDeleteView(generic.ObjectDeleteView):
    """路径组站点关联删除视图"""
    queryset = OtnPathGroupSite.objects.all()

    def get_return_url(self, request, obj=None):
        if obj and obj.pk:
            return obj.path_group.get_absolute_url()
        return reverse('plugins:netbox_otnfaults:otnpathgroup_list')


class LocationMapView(PermissionRequiredMixin, View):
    """位置地图视图 - 接受 ?q=lat,lng 参数在地图上显示指定位置
    
    用于替代外部地图链接（如 Apple Maps），在系统内部展示站点、故障等位置。
    支持网络版底图和本地底图两种模式。
    """
    permission_required = 'netbox_otnfaults.view_otnfault'

    def get(self, request: HttpRequest) -> HttpResponse:
        # 解析 ?q=lat,lng 参数
        q = request.GET.get('q', '')
        target_lat, target_lng = self._parse_coordinates(q)
        
        # 解析 picker 参数
        is_picker = request.GET.get('picker') == 'true'
        fault_id = request.GET.get('fault', '')
        a_site_id = request.GET.get('a_site', '')
        z_sites_param = request.GET.get('z_sites', '')
        location_site_ids = []
        a_site_pk = None

        try:
            if a_site_id:
                a_site_pk = int(a_site_id)
                location_site_ids.append(a_site_pk)
            if z_sites_param:
                for sid in z_sites_param.split(','):
                    if sid.strip():
                        location_site_ids.append(int(sid.strip()))
        except ValueError:
            location_site_ids = []
            a_site_pk = None
        
        if target_lat is None and target_lng is None:
            cutover_id = request.GET.get('cutover', '')
            if fault_id:
                try:
                    fault = (
                        OtnFault.objects.select_related('interruption_location_a')
                        .prefetch_related('interruption_location')
                        .get(pk=int(fault_id))
                    )
                    resolved = resolve_fault_coordinates(fault)
                    if resolved is not None:
                        target_lat = resolved.lat
                        target_lng = resolved.lng
                except (OtnFault.DoesNotExist, ValueError):
                    pass
            elif cutover_id:
                try:
                    cutover = (
                        CutoverTask.objects.select_related('interruption_location_a')
                        .prefetch_related('interruption_location')
                        .get(pk=int(cutover_id))
                    )
                    resolved = resolve_cutover_coordinates(cutover)
                    if resolved is not None:
                        target_lat = resolved.lat
                        target_lng = resolved.lng
                except (CutoverTask.DoesNotExist, ValueError):
                    pass

        if target_lat is None and target_lng is None:
            # 如果没有指定 q 坐标，尝试调用通用位置估算服务
            if location_site_ids:
                a_site_obj = Site.objects.filter(pk=a_site_pk).first() if a_site_pk else None
                z_sites_objs = list(Site.objects.filter(id__in=[s for s in location_site_ids if s != a_site_pk]))
                resolved = resolve_location_coordinates(a_site=a_site_obj, z_sites=z_sites_objs)
                if resolved is not None:
                    target_lat = resolved.lat
                    target_lng = resolved.lng
        
        # 解析 ?path_id=xxx 参数（用于单条路径高亮显示）
        path_id = request.GET.get('path_id', '')
        highlight_path_data = None
        path_name = None
        
        if path_id:
            try:
                path = OtnPath.objects.get(pk=int(path_id))
                path_name = path.name
                if path.geometry:
                    # 检查 geometry 是纯坐标数组还是 GeoJSON 对象
                    geom = path.geometry
                    if isinstance(geom, list):
                        # 纯坐标数组格式，转换为 GeoJSON
                        geometry_obj = {
                            'type': 'LineString',
                            'coordinates': geom
                        }
                    else:
                        # GeoJSON 格式
                        geometry_obj = geom
                    
                    # 构建 GeoJSON Feature
                    highlight_path_data = {
                        'type': 'Feature',
                        'properties': {
                            'id': path.pk,
                            'name': path.name,
                            'url': path.get_absolute_url()
                        },
                        'geometry': geometry_obj
                    }
                    # 计算路径中心用于自动缩放
                    coords = path_geometry_coordinates(geom)
                    if coords:
                        lngs = [c[0] for c in coords]
                        lats = [c[1] for c in coords]
                        center_lng = sum(lngs) / len(lngs)
                        center_lat = sum(lats) / len(lats)
                        target_lat, target_lng = center_lat, center_lng
            except (OtnPath.DoesNotExist, ValueError):
                pass
        
        # 解析 ?path_group_id=xxx 参数（用于路径组下所有路径高亮显示）
        path_group_id = request.GET.get('path_group_id', '')
        highlight_paths_data = None
        highlight_sites_data = []
        path_group_name = None
        
        if path_group_id:
            try:
                path_group = OtnPathGroup.objects.get(pk=int(path_group_id))
                path_group_name = path_group.name
                # 优化查询：只获取必要的 geometry 字段，避免加载过多无关字段
                # 注意：geometry 是必须的，但我们可以尝试优化查询方式
                paths_with_geom = path_group.paths.exclude(geometry__isnull=True).exclude(geometry=[])
                
                if paths_with_geom.exists():
                    features = []
                    all_lngs = []
                    all_lats = []
                    
                    for path in paths_with_geom:
                        geom = path.geometry
                        if isinstance(geom, list):
                            geometry_obj = {'type': 'LineString', 'coordinates': geom}
                        else:
                            geometry_obj = geom
                        
                        features.append({
                            'type': 'Feature',
                            'properties': {
                                'id': path.pk,
                                'name': path.name,
                                'url': path.get_absolute_url()
                            },
                            'geometry': geometry_obj
                        })
                        
                        # 收集所有坐标用于计算边界
                        for c in path_geometry_coordinates(geom):
                            all_lngs.append(c[0])
                            all_lats.append(c[1])
                    
                    highlight_paths_data = {
                        'type': 'FeatureCollection',
                        'features': features
                    }
                    
                    # 计算所有路径的中心
                    if all_lngs and all_lats:
                        center_lng = (min(all_lngs) + max(all_lngs)) / 2
                        center_lat = (min(all_lats) + max(all_lats)) / 2
                        target_lat, target_lng = center_lat, center_lng
                    
                    path_name = f"路径组: {path_group_name} ({len(features)} 条路径)"
                    # 使用 FeatureCollection 作为高亮数据
                    highlight_path_data = highlight_paths_data
                
                # 获取路径组包含的站点及其角色颜色
                group_sites = path_group.group_sites.select_related('site').all()
                highlight_sites_data = []
                for gs in group_sites:
                    if gs.site.latitude and gs.site.longitude:
                        role_color = gs.get_role_color() or 'gray'
                        hex_color = get_hex_color(role_color)
                        highlight_sites_data.append({
                            'id': gs.site.pk,
                            'name': gs.site.name,
                            'lat': float(gs.site.latitude),
                            'lng': float(gs.site.longitude),
                            'role': gs.role,
                            'role_display': gs.get_role_display(),
                            'color': hex_color,
                            'url': gs.site.get_absolute_url(),
                            'position': gs.position  # 用于弧形线排序
                        })
            except (OtnPathGroup.DoesNotExist, ValueError):
                pass

        if not path_id and not path_group_id and location_site_ids:
            if fault_id and not is_picker and a_site_pk is not None:
                z_site_ids = set(location_site_ids) - {a_site_pk}
                highlight_path_data = self._get_fault_path_highlight(request, a_site_pk, z_site_ids)

            sites = Site.objects.filter(
                id__in=location_site_ids,
                latitude__isnull=False,
                longitude__isnull=False,
            )
            for site in sites:
                role_display = 'A端' if site.pk == a_site_pk else 'Z端'
                highlight_sites_data.append({
                    'id': site.pk,
                    'name': site.name,
                    'lat': float(site.latitude),
                    'lng': float(site.longitude),
                    'role': 'fault_a' if site.pk == a_site_pk else 'fault_z',
                    'role_display': role_display,
                    'color': '#dc3545' if site.pk == a_site_pk else '#0d6efd',
                    'url': site.get_absolute_url(),
                })
        
        # 获取插件配置
        plugin_settings = get_plugin_settings()
        
        # 确定地图中心和缩放级别
        if target_lat is not None and target_lng is not None:
            map_center = [target_lng, target_lat]
            map_zoom = 10 if highlight_path_data else 12  # 路径使用较小缩放
        else:
            map_center = plugin_settings.get('map_default_center', [112.53, 33.00])
            map_zoom = plugin_settings.get('map_default_zoom', 4.2)
        
        # 根据参数确定子模式
        if path_group_id:
            map_mode = 'pathgroup'
        elif path_id:
            map_mode = 'path'
        else:
            map_mode = 'location'
        
        # 获取模式配置
        mode_context = {
            'path_name': path_name,
            'group_name': path_group_name,
            'path_count': len(highlight_paths_data.get('features', [])) if highlight_paths_data else 0
        }
        mode_config = get_mode_config(map_mode, mode_context)
        
        # 确定 header_info 和返回链接
        header_info = mode_config.get('header_info')
        return_url = None
        return_label = None

        if map_mode == 'path' and path_name:
            header_info = path_name
            # 构建返回链接
            if path_id:
                try:
                    p = OtnPath.objects.get(pk=int(path_id))
                    return_url = p.get_absolute_url()
                    return_label = "返回路径详情"
                except:
                    pass
        elif map_mode == 'pathgroup' and path_group_name:
            header_info = f"路径组: {path_group_name} ({len(highlight_paths_data.get('features', []))} 条路径)" if highlight_paths_data else None
             # 构建返回链接
            if path_group_id:
                try:
                    pg = OtnPathGroup.objects.get(pk=int(path_group_id))
                    return_url = pg.get_absolute_url()
                    return_label = "返回路径组详情"
                except:
                    pass
        
        # 构建地图数据 API URL
        map_data_url = self._build_map_data_url(request, map_mode, path_id, path_group_id)
        
        return render(request, 'netbox_otnfaults/unified_map.html', {
            # 模式配置
            'map_mode': map_mode,
            'mode_config': mode_config,
            'header_info': header_info,
            'return_url': return_url,
            'return_label': return_label,
            'layers_config': json.dumps(mode_config.get('layers', {})),
            'projection': mode_config.get('projection', 'mercator'),
            
            # 共享数据 - 通过 API 动态加载
            'map_data_url': map_data_url,
            'apikey': plugin_settings.get('map_api_key', ''),
            'map_center': json.dumps(map_center),
            'map_zoom': map_zoom,
            'use_local_basemap': plugin_settings.get('use_local_basemap', False),
            'local_tiles_url': plugin_settings.get('local_tiles_url', ''),
            'local_glyphs_url': plugin_settings.get('local_glyphs_url', ''),
            'otn_paths_pmtiles_url': plugin_settings.get('otn_paths_pmtiles_url', ''),
            
            # 位置/路径模式特定数据
            'is_picker': is_picker,
            'is_minimal_map': is_picker,
            'target_lat': target_lat,
            'target_lng': target_lng,
            'highlight_path_data': json.dumps(highlight_path_data, cls=DjangoJSONEncoder) if highlight_path_data else 'null',
            'highlight_sites_data': json.dumps(highlight_sites_data, cls=DjangoJSONEncoder) if highlight_sites_data else '[]',
            'path_name': path_name,
            
            # 路径组模式特定数据 (用于空间选择控件)
            'path_group_id': path_group_id if path_group_id else '',
            'path_group_name': path_group_name if path_group_name else '',
            **build_map_preference_context(request, map_mode),
        })

    @staticmethod
    def _get_fault_path_highlight(
        request: HttpRequest, a_site_id: int, z_site_ids: set[int]
    ) -> dict[str, Any] | None:
        if not z_site_ids:
            return None

        paths = OtnPath.objects.restrict(request.user, 'view').filter(
            Q(site_a_id=a_site_id, site_z_id__in=z_site_ids)
            | Q(site_z_id=a_site_id, site_a_id__in=z_site_ids)
        ).exclude(geometry__isnull=True).values_list('pk', 'geometry')

        features = []
        for path_id, geometry in paths:
            if isinstance(geometry, list):
                geometry = {'type': 'LineString', 'coordinates': geometry}
            if (
                not isinstance(geometry, dict)
                or geometry.get('type') not in ('LineString', 'MultiLineString')
                or not geometry.get('coordinates')
            ):
                continue
            features.append({
                'type': 'Feature',
                'properties': {'id': path_id},
                'geometry': geometry,
            })

        return {'type': 'FeatureCollection', 'features': features} if features else None

    def _parse_coordinates(self, q_param):
        """解析坐标参数 (格式: lat,lng)
        
        Args:
            q_param: 查询参数字符串，如 "26.461652,106.980645"
            
        Returns:
            (lat, lng) 元组，解析失败则返回 (None, None)
        """
        if not q_param:
            return None, None
        
        try:
            parts = q_param.split(',')
            if len(parts) >= 2:
                lat = float(parts[0].strip())
                lng = float(parts[1].strip())
                # 验证坐标范围
                if -90 <= lat <= 90 and -180 <= lng <= 180:
                    return lat, lng
        except (ValueError, IndexError):
            pass
        
        return None, None
    
    def _build_map_data_url(self, request, mode, path_id=None, path_group_id=None):
        """构建地图数据 API URL
        
        Args:
            request: Django request 对象
            mode: 地图模式 ('path', 'pathgroup', 'location')
            path_id: 路径 ID (可选)
            path_group_id: 路径组 ID (可选)
            
        Returns:
            str: 完整的 API URL 带查询参数
        """
        from urllib.parse import urlencode
        
        base_url = reverse('plugins:netbox_otnfaults:otnfault_map_data')
        params = {'mode': mode}
        
        if path_id:
            params['path_id'] = path_id
        if path_group_id:
            params['path_group_id'] = path_group_id
        
        return f"{base_url}?{urlencode(params)}"

class RouteEditorView(PermissionRequiredMixin, View):
    """OTN线路设计器视图"""
    permission_required = 'netbox_otnfaults.view_otnpath'

    def get(self, request: HttpRequest) -> HttpResponse:
        plugin_settings = get_plugin_settings()
        mode_config = get_mode_config('route_editor')
        
        return render(request, 'netbox_otnfaults/unified_map.html', {
            # 模式配置
            'map_mode': 'route_editor',
            'mode_config': mode_config,
            'header_info': 'OTN线路设计器',
            'layers_config': json.dumps(mode_config.get('layers', {})),
            'projection': mode_config.get('projection', 'mercator'),
            
            # 基础配置
            'apikey': plugin_settings.get('map_api_key', ''),
            'map_center': json.dumps(plugin_settings.get('map_default_center', [112.53, 33.00])),
            'map_zoom': plugin_settings.get('map_default_zoom', 4.2),
            'use_local_basemap': plugin_settings.get('use_local_basemap', False),
            'local_tiles_url': plugin_settings.get('local_tiles_url', ''),
            'local_glyphs_url': plugin_settings.get('local_glyphs_url', ''),
            'otn_paths_pmtiles_url': plugin_settings.get('otn_paths_pmtiles_url', ''),
            
            # 数据 API
            'map_data_url': reverse('plugins:netbox_otnfaults:otnfault_map_data') + '?mode=route_editor',
            'route_snapper_url': reverse('plugins-api:netbox_otnfaults-api:route-snapper-calculate'),
            **build_map_preference_context(request, 'route_editor'),
        })


# ========== 裸纤业务视图 ==========

class BareFiberServiceListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """裸纤业务列表视图"""
    queryset = BareFiberService.objects.all()
    table = BareFiberServiceTable
    filterset = BareFiberServiceFilterSet
    filterset_form = BareFiberServiceFilterForm

@register_model_view(BareFiberService)
class BareFiberServiceView(generic.ObjectView):
    """裸纤业务详情视图"""
    queryset = BareFiberService.objects.all()

    def get_extra_context(self, request, instance):
        # 获取每页数量，默认25
        per_page = request.GET.get('per_page', 25)
        try:
            per_page = int(per_page)
        except ValueError:
            per_page = 25

        # 时间过滤
        time_filter = request.GET.get('time_filter', 'all')
        now = timezone.localtime()
        qs = instance.fault_impacts.all()
        
        if time_filter == 'this_week':
            # 本周一 00:00:00
            start_of_week = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
            qs = qs.filter(service_interruption_time__gte=start_of_week)
        elif time_filter == 'this_month':
            # 本月1日 00:00:00
            start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            qs = qs.filter(service_interruption_time__gte=start_of_month)
        elif time_filter == 'this_year':
            # 本年1月1日 00:00:00
            start_of_year = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            qs = qs.filter(service_interruption_time__gte=start_of_year)
        elif time_filter == 'last_7_days':
            qs = qs.filter(service_interruption_time__gte=now - timedelta(days=7))
        elif time_filter == 'last_30_days':
            qs = qs.filter(service_interruption_time__gte=now - timedelta(days=30))

        # 统计数据
        fault_count = qs.count()
        total_seconds = 0
        recovered_count = 0
        
        for impact in qs:
            if impact.service_interruption_time and impact.service_recovery_time:
                duration = impact.service_recovery_time - impact.service_interruption_time
                total_seconds += duration.total_seconds()
                recovered_count += 1
                
        total_duration_hours = total_seconds / 3600
        avg_duration_hours = (total_seconds / recovered_count / 3600) if recovered_count > 0 else 0

        # 本月SLA统计
        import calendar
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        _, last_day = calendar.monthrange(now.year, now.month)
        end_of_month = now.replace(day=last_day, hour=23, minute=59, second=59, microsecond=999999)
        
        # 计算本月总秒数
        month_total_seconds = (end_of_month - start_of_month).total_seconds()
        
        # 获取本月内的所有影响记录
        month_qs = instance.fault_impacts.filter(
            service_interruption_time__lt=end_of_month,
            service_recovery_time__gt=start_of_month
        )
        
        month_fault_seconds = 0
        for impact in month_qs:
            if impact.service_interruption_time and impact.service_recovery_time:
                # 只计算在本月内的时长重叠部分
                overlap_start = max(impact.service_interruption_time, start_of_month)
                overlap_end = min(impact.service_recovery_time, end_of_month)
                if overlap_end > overlap_start:
                    month_fault_seconds += (overlap_end - overlap_start).total_seconds()
        
        sla_this_month = ((month_total_seconds - month_fault_seconds) / month_total_seconds * 100) if month_total_seconds > 0 else 100
        sla_this_month = max(0, min(100, sla_this_month)) # 限制在0-100之间

        # 显示该裸纤业务关联的所有故障影响业务记录
        fault_impacts_table = OtnFaultImpactDetailTable(qs)
        # 排除复选框和操作按钮列，使表格只读
        if 'pk' in fault_impacts_table.columns:
            fault_impacts_table.columns.hide('pk')
        if 'actions' in fault_impacts_table.columns:
            fault_impacts_table.columns.hide('actions')
            
        # 配置分页（使用独立的页码参数 `fault_impacts_page` 或默认 `page`）
        page = request.GET.get('page', 1)
        try:
            page = int(page)
        except ValueError:
            page = 1
            
        fault_impacts_table.paginate(page=page, per_page=per_page)
        
        return {
            'fault_impacts_table': fault_impacts_table,
            'per_page': per_page,
            'time_filter': time_filter,
            'fault_count': fault_count,
            'total_duration_hours': round(total_duration_hours, 2),
            'avg_duration_hours': round(avg_duration_hours, 2),
            'sla_this_month': truncate_sla(sla_this_month),
        }

class BareFiberServiceEditView(generic.ObjectEditView):
    """裸纤业务编辑视图"""
    queryset = BareFiberService.objects.all()
    form = BareFiberServiceForm
    template_name = 'netbox_otnfaults/barefiberservice_edit.html'

class BareFiberServiceDeleteView(generic.ObjectDeleteView):
    """裸纤业务删除视图"""
    queryset = BareFiberService.objects.all()

class BareFiberServiceBulkImportView(generic.BulkImportView):
    """裸纤业务批量导入视图"""
    queryset = BareFiberService.objects.all()
    model = BareFiberService
    model_form = BareFiberServiceImportForm
    table = BareFiberServiceTable

class BareFiberServiceBulkDeleteView(generic.BulkDeleteView):
    """裸纤业务批量删除视图"""
    queryset = BareFiberService.objects.all()
    table = BareFiberServiceTable

@register_model_view(BareFiberService, 'bulk_edit', path='edit', detail=False)
class BareFiberServiceBulkEditView(generic.BulkEditView):
    """裸纤业务批量编辑视图"""
    queryset = BareFiberService.objects.all()
    filterset = BareFiberServiceFilterSet
    table = BareFiberServiceTable
    form = BareFiberServiceBulkEditForm
    template_name = 'netbox_otnfaults/datetime_bulk_edit.html'


# ========== 割接管理视图 ==========

class CutoverTaskListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """割接管理列表视图"""
    queryset = CutoverTask.objects.all()
    table = CutoverTaskTable
    filterset = CutoverTaskFilterSet
    filterset_form = CutoverTaskFilterForm
    template_name = 'netbox_otnfaults/datetime_object_list.html'


class CutoverTaskBulkImportView(generic.BulkImportView):
    """割接管理批量导入视图"""
    queryset = CutoverTask.objects.all()
    model = CutoverTask
    model_form = CutoverTaskImportForm
    table = CutoverTaskTable


@register_model_view(CutoverTask)
class CutoverTaskView(generic.ObjectView):
    """割接管理详情视图"""
    queryset = CutoverTask.objects.all()

    def get_extra_context(self, request, instance):
        # 查询影响业务
        all_impacts = instance.impacts.all().distinct()

        impacts_table = CutoverImpactSummaryTable(all_impacts, prefix='impact-')
        
        # 获取 per_page，支持全局 per_page 或原有的 impact-per_page
        per_page = request.GET.get('per_page', request.GET.get('impact-per_page', 25))
        try:
            per_page = int(per_page)
        except ValueError:
            per_page = 25

        # 影响业务分页页码，支持 page 或原有的 impact-page
        impacts_page = request.GET.get('page', request.GET.get('impact-page', 1))
        try:
            impacts_page = int(impacts_page)
        except ValueError:
            impacts_page = 1

        RequestConfig(request).configure(impacts_table)
        impacts_table.paginate(page=impacts_page, per_page=per_page)

        show_auto_set_pending = request.session.pop('cutover_auto_set_pending', False)

        return {
            'impacts_table': impacts_table,
            'impacts_count': all_impacts.count(),
            'generated_fault': instance.generated_faults.order_by('-created').first(),
            'show_auto_set_pending': show_auto_set_pending,
            'per_page': per_page,
        }





class CutoverTaskGeneratePlannedTimeView(PermissionRequiredMixin, View):
    """Add the current planned cutover time to the task history from detail page."""
    permission_required = 'netbox_otnfaults.change_cutovertask'

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        task = get_object_or_404(CutoverTask, pk=pk)
        raw_time = request.POST.get('planned_cutover_time', '').strip()
        parsed_time = parse_datetime(raw_time)
        if not raw_time or parsed_time is None:
            messages.error(request, '请先输入有效的新割接时间。')
            return redirect(task.get_absolute_url())

        if timezone.is_naive(parsed_time):
            parsed_time = timezone.make_aware(parsed_time, timezone.get_current_timezone())
        task.planned_cutover_time = parsed_time
        new_time = timezone.localtime(parsed_time).strftime('%Y-%m-%d %H:%M:%S')
        task._normalize_json_list_fields()

        if not task.planned_cutover_times or task.planned_cutover_times[-1] != new_time:
            task.planned_cutover_times.append(new_time)
            task.save(update_fields=['planned_cutover_time', 'planned_cutover_times', 'last_updated'])
            task.impacts.all().update(coordination_status=CutoverCoordinationStatusChoices.PENDING)
            messages.success(request, '已生成新的割接时间，并重置所有影响业务协调状态。')
        else:
            messages.info(request, '当前主计划时间已经是最新时间记录。')

        return redirect(task.get_absolute_url())


class CutoverTaskGenerateFaultView(PermissionRequiredMixin, View):
    """Preview and create an OTN fault from one cutover task."""
    permission_required = 'netbox_otnfaults.add_otnfault'
    template_name = 'netbox_otnfaults/cutovertask_generate_fault.html'

    def _context(
        self,
        cutover: CutoverTask,
        form: CutoverFaultGenerationForm,
    ) -> dict[str, Any]:
        return {
            'object': cutover,
            'form': form,
            'existing_fault': cutover.generated_faults.order_by('-created').first(),
            'impacts': cutover.impacts.all(),
        }

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        cutover = get_object_or_404(
            CutoverTask.objects.prefetch_related(
                'generated_faults',
                'impacts',
                'impacts__service_site_z',
                'interruption_location',
            ),
            pk=pk,
        )
        form = CutoverFaultGenerationForm(
            initial=build_fault_initial_data(cutover, request.user)
        )
        return render(request, self.template_name, self._context(cutover, form))

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        cutover = get_object_or_404(
            CutoverTask.objects.prefetch_related(
                'generated_faults',
                'impacts',
                'impacts__service_site_z',
                'interruption_location',
            ),
            pk=pk,
        )
        existing_fault = cutover.generated_faults.order_by('-created').first()
        if existing_fault:
            messages.error(request, '当前割接已经生成过故障。')
            return redirect(existing_fault.get_absolute_url())

        form = CutoverFaultGenerationForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, self._context(cutover, form))

        initial_data = build_fault_initial_data(cutover, request.user)
        fault_data = {
            **initial_data,
            **form.cleaned_data,
        }
        try:
            fault = create_fault_from_cutover(
                cutover=cutover,
                fault_data=fault_data,
                user=request.user,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect(cutover.get_absolute_url())

        messages.success(request, f'已从割接 {cutover.cutover_no} 生成故障 {fault.fault_number}。')
        return redirect(fault.get_absolute_url())


class CutoverTaskEditView(generic.ObjectEditView):
    """割接管理编辑视图"""
    queryset = CutoverTask.objects.all()
    form = CutoverTaskForm
    template_name = 'netbox_otnfaults/cutovertask_edit.html'

    def post(self, request, *args, **kwargs):
        obj = self.get_object(**kwargs)
        old_status = None
        if obj.pk:
            old_status = obj.status

        response = super().post(request, *args, **kwargs)

        if obj.pk:
            obj.refresh_from_db()
            new_status = obj.status
            if old_status != 'pending_implementation' and new_status == 'pending_implementation':
                request.session['cutover_auto_set_pending'] = True
        return response

    def alter_object(self, obj, request, args, kwargs):
        if not obj.pk and not getattr(obj, 'registrant_id', None):
            obj.registrant = request.user
        return super().alter_object(obj, request, args, kwargs) if hasattr(super(), 'alter_object') else obj


class CutoverTaskDeleteView(generic.ObjectDeleteView):
    """割接管理删除视图"""
    queryset = CutoverTask.objects.all()


class CutoverTaskBulkDeleteView(generic.BulkDeleteView):
    """割接管理批量删除视图"""
    queryset = CutoverTask.objects.all()
    table = CutoverTaskTable


@register_model_view(CutoverTask, 'bulk_edit', path='edit', detail=False)
class CutoverTaskBulkEditView(generic.BulkEditView):
    """割接管理批量编辑视图"""
    queryset = CutoverTask.objects.all()
    filterset = CutoverTaskFilterSet
    table = CutoverTaskTable
    form = CutoverTaskBulkEditForm
    template_name = 'netbox_otnfaults/datetime_bulk_edit.html'


# ========== 割接影响业务视图 ==========

class CutoverImpactListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """割接影响业务列表视图"""
    queryset = CutoverImpact.objects.all()
    table = CutoverImpactTable
    filterset = CutoverImpactFilterSet
    filterset_form = CutoverImpactFilterForm
    template_name = 'netbox_otnfaults/datetime_object_list.html'


class CutoverImpactBulkImportView(generic.BulkImportView):
    """割接影响业务批量导入视图"""
    queryset = CutoverImpact.objects.all()
    model = CutoverImpact
    model_form = CutoverImpactImportForm
    table = CutoverImpactTable


@register_model_view(CutoverImpact)
class CutoverImpactView(generic.ObjectView):
    """割接影响业务详情视图"""
    queryset = CutoverImpact.objects.all()


class CutoverImpactEditView(generic.ObjectEditView):
    """割接影响业务编辑视图"""
    queryset = CutoverImpact.objects.all()
    form = CutoverImpactForm
    template_name = 'netbox_otnfaults/cutoverimpact_edit.html'

    def alter_object(self, obj, request, args, kwargs):
        if not obj.pk:
            cutover_task_id = request.GET.get('cutover_task')
            if cutover_task_id:
                obj.cutover_task_id = cutover_task_id
        return super().alter_object(obj, request, args, kwargs) if hasattr(super(), 'alter_object') else obj


class CutoverImpactDeleteView(generic.ObjectDeleteView):
    """割接影响业务删除视图"""
    queryset = CutoverImpact.objects.all()


class CutoverImpactBulkDeleteView(generic.BulkDeleteView):
    """割接影响业务批量删除视图"""
    queryset = CutoverImpact.objects.all()
    table = CutoverImpactTable


@register_model_view(CutoverImpact, 'bulk_edit', path='edit', detail=False)
class CutoverImpactBulkEditView(generic.BulkEditView):
    """割接影响业务批量编辑视图"""
    queryset = CutoverImpact.objects.all()
    filterset = CutoverImpactFilterSet
    table = CutoverImpactTable
    form = CutoverImpactBulkEditForm
    template_name = 'netbox_otnfaults/datetime_bulk_edit.html'


# ========== 电路业务视图 ==========

class CircuitServiceListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """电路业务列表视图"""
    queryset = CircuitService.objects.all()
    table = CircuitServiceTable
    filterset = CircuitServiceFilterSet
    filterset_form = CircuitServiceFilterForm

@register_model_view(CircuitService)
class CircuitServiceView(generic.ObjectView):
    """电路业务详情视图"""
    queryset = CircuitService.objects.all()

    def get_extra_context(self, request, instance):
        # 获取每页数量，默认25
        per_page = request.GET.get('per_page', 25)
        try:
            per_page = int(per_page)
        except ValueError:
            per_page = 25

        # 时间过滤
        time_filter = request.GET.get('time_filter', 'all')
        now = timezone.localtime()
        qs = instance.fault_impacts.all()
        
        if time_filter == 'this_week':
            # 本周一 00:00:00
            start_of_week = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
            qs = qs.filter(service_interruption_time__gte=start_of_week)
        elif time_filter == 'this_month':
            # 本月1日 00:00:00
            start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            qs = qs.filter(service_interruption_time__gte=start_of_month)
        elif time_filter == 'this_year':
            # 本年1月1日 00:00:00
            start_of_year = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            qs = qs.filter(service_interruption_time__gte=start_of_year)
        elif time_filter == 'last_7_days':
            qs = qs.filter(service_interruption_time__gte=now - timedelta(days=7))
        elif time_filter == 'last_30_days':
            qs = qs.filter(service_interruption_time__gte=now - timedelta(days=30))

        # 统计数据
        fault_count = qs.count()
        total_seconds = 0
        recovered_count = 0
        
        for impact in qs:
            if impact.service_interruption_time and impact.service_recovery_time:
                duration = impact.service_recovery_time - impact.service_interruption_time
                total_seconds += duration.total_seconds()
                recovered_count += 1
                
        total_duration_hours = total_seconds / 3600
        avg_duration_hours = (total_seconds / recovered_count / 3600) if recovered_count > 0 else 0

        # 本月SLA统计
        import calendar
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        _, last_day = calendar.monthrange(now.year, now.month)
        end_of_month = now.replace(day=last_day, hour=23, minute=59, second=59, microsecond=999999)
        
        # 计算本月总秒数
        month_total_seconds = (end_of_month - start_of_month).total_seconds()
        
        # 获取本月内的所有影响记录
        month_qs = instance.fault_impacts.filter(
            service_interruption_time__lt=end_of_month,
            service_recovery_time__gt=start_of_month
        )
        
        month_fault_seconds = 0
        for impact in month_qs:
            if impact.service_interruption_time and impact.service_recovery_time:
                # 只计算在本月内的时长重叠部分
                overlap_start = max(impact.service_interruption_time, start_of_month)
                overlap_end = min(impact.service_recovery_time, end_of_month)
                if overlap_end > overlap_start:
                    month_fault_seconds += (overlap_end - overlap_start).total_seconds()
        
        sla_this_month = ((month_total_seconds - month_fault_seconds) / month_total_seconds * 100) if month_total_seconds > 0 else 100
        sla_this_month = max(0, min(100, sla_this_month)) # 限制在0-100之间

        # 显示该电路业务关联的所有故障影响业务记录
        fault_impacts_table = OtnFaultImpactDetailTable(qs)
        # 排除复选框和操作按钮列，使表格只读
        if 'pk' in fault_impacts_table.columns:
            fault_impacts_table.columns.hide('pk')
        if 'actions' in fault_impacts_table.columns:
            fault_impacts_table.columns.hide('actions')
            
        # 配置分页
        page = request.GET.get('page', 1)
        try:
            page = int(page)
        except ValueError:
            page = 1
            
        fault_impacts_table.paginate(page=page, per_page=per_page)
        
        return {
            'fault_impacts_table': fault_impacts_table,
            'per_page': per_page,
            'time_filter': time_filter,
            'fault_count': fault_count,
            'total_duration_hours': round(total_duration_hours, 2),
            'avg_duration_hours': round(avg_duration_hours, 2),
            'sla_this_month': truncate_sla(sla_this_month),
        }

class CircuitServiceEditView(generic.ObjectEditView):
    """电路业务编辑视图"""
    queryset = CircuitService.objects.all()
    form = CircuitServiceForm
    template_name = 'netbox_otnfaults/circuitservice_edit.html'

class CircuitServiceDeleteView(generic.ObjectDeleteView):
    """电路业务删除视图"""
    queryset = CircuitService.objects.all()

class CircuitServiceBulkImportView(generic.BulkImportView):
    """电路业务批量导入视图"""
    queryset = CircuitService.objects.all()
    model = CircuitService
    model_form = CircuitServiceImportForm
    table = CircuitServiceTable

class CircuitServiceBulkDeleteView(generic.BulkDeleteView):
    """电路业务批量删除视图"""
    queryset = CircuitService.objects.all()
    table = CircuitServiceTable

@register_model_view(CircuitService, 'bulk_edit', path='edit', detail=False)
class CircuitServiceBulkEditView(generic.BulkEditView):
    """电路业务批量编辑视图"""
    queryset = CircuitService.objects.all()
    filterset = CircuitServiceFilterSet
    table = CircuitServiceTable
    form = CircuitServiceBulkEditForm
    template_name = 'netbox_otnfaults/datetime_bulk_edit.html'


# ========== 重要保障视图 ==========

class HeavyDutyListView(ExcelFriendlyCSVExportMixin, generic.ObjectListView):
    """重要保障列表视图"""
    queryset = HeavyDuty.objects.all()
    table = HeavyDutyTable
    filterset = HeavyDutyFilterSet
    filterset_form = HeavyDutyFilterForm
    template_name = 'netbox_otnfaults/heavyduty_list.html'


@register_model_view(HeavyDuty)
class HeavyDutyView(generic.ObjectView):
    """重要保障详情视图"""
    queryset = HeavyDuty.objects.all()
    template_name = 'netbox_otnfaults/heavyduty.html'

    def get_extra_context(self, request, instance):
        # 关联站点的分页展示
        sites_table = HeavyDutySiteTable(instance.sites.all(), prefix='site-')
        sites_table.columns.hide('pk') if 'pk' in sites_table.columns else None
        sites_page = request.GET.get('sites_page', 1)
        try:
            sites_page = int(sites_page)
        except ValueError:
            sites_page = 1
        sites_table.paginate(page=sites_page, per_page=10)

        # 关联电路的分页展示
        circuits_table = CircuitServiceTable(instance.circuit_services.all(), prefix='circuit-')
        circuits_table.columns.hide('pk') if 'pk' in circuits_table.columns else None
        circuits_page = request.GET.get('circuits_page', 1)
        try:
            circuits_page = int(circuits_page)
        except ValueError:
            circuits_page = 1
        circuits_table.paginate(page=circuits_page, per_page=10)

        # 关联裸纤的分页展示
        bare_fibers_table = BareFiberServiceTable(instance.bare_fiber_services.all(), prefix='bare-')
        bare_fibers_table.columns.hide('pk') if 'pk' in bare_fibers_table.columns else None
        bare_fibers_page = request.GET.get('bare_fibers_page', 1)
        try:
            bare_fibers_page = int(bare_fibers_page)
        except ValueError:
            bare_fibers_page = 1
        bare_fibers_table.paginate(page=bare_fibers_page, per_page=10)

        return {
            'sites_table': sites_table,
            'circuits_table': circuits_table,
            'bare_fibers_table': bare_fibers_table,
        }


class HeavyDutyEditView(generic.ObjectEditView):
    """重要保障编辑视图"""
    queryset = HeavyDuty.objects.all()
    form = HeavyDutyForm
    template_name = 'netbox_otnfaults/datetime_object_edit.html'


class HeavyDutyDeleteView(generic.ObjectDeleteView):
    """重要保障删除视图"""
    queryset = HeavyDuty.objects.all()


class HeavyDutyBulkImportView(generic.BulkImportView):
    """重要保障批量导入视图"""
    queryset = HeavyDuty.objects.all()
    model = HeavyDuty
    model_form = HeavyDutyImportForm
    table = HeavyDutyTable


class HeavyDutyBulkDeleteView(generic.BulkDeleteView):
    """重要保障批量删除视图"""
    queryset = HeavyDuty.objects.all()
    table = HeavyDutyTable


@register_model_view(HeavyDuty, 'bulk_edit', path='edit', detail=False)
class HeavyDutyBulkEditView(generic.BulkEditView):
    """重要保障批量编辑视图"""
    queryset = HeavyDuty.objects.all()
    filterset = HeavyDutyFilterSet
    table = HeavyDutyTable
    form = HeavyDutyBulkEditForm
    template_name = 'netbox_otnfaults/datetime_bulk_edit.html'

    def get_required_permission(self):
        return 'netbox_otnfaults.change_heavyduty'

    def get_object(self, **kwargs):
        return None

    def get_return_url(self, request, obj=None):
        return reverse('plugins:netbox_otnfaults:heavyduty_list')



