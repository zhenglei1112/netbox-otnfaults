from typing import TYPE_CHECKING

from core.choices import ObjectChangeActionChoices
from core.models import ObjectChange
from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.http import Http404, HttpRequest
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from netbox.plugins import PluginTemplateExtension

from .models import OtnPath, OtnFault, CutoverTask
from .tables import OtnFaultTable, ContractOtnFaultTable

if TYPE_CHECKING:
    from netbox_contract.models import Invoice

class SiteOtnPaths(PluginTemplateExtension):
    """
    在站点详情页注入光缆路径统计信息。
    通过 right_page 方法在右侧面板显示。
    """
    models = ['dcim.site']  # NetBox 4.x: 使用 models (复数) 而非 model
    
    def right_page(self) -> str:
        obj = self.context['object']
        request = self.context['request']
        
        # 使用 Q 对象查询关联的光缆路径（A端或Z端）
        paths_count = OtnPath.objects.restrict(request.user, 'view').filter(
            Q(site_a=obj) | Q(site_z=obj)
        ).count()
        
        return self.render('netbox_otnfaults/inc/site_otn_paths.html', extra_context={
            'paths_count': paths_count,
            'site_id': obj.pk,
        })

class SiteOtnFaults(PluginTemplateExtension):
    """
    在站点详情页注入故障统计信息。
    """
    models = ['dcim.site']  # NetBox 4.x: 使用 models (复数) 而非 model
    
    def right_page(self) -> str:
        obj = self.context['object']
        request = self.context['request']

        # 统计当前用户可见且涉及该站点的故障数量 (A端或Z端)。
        faults_count = OtnFault.objects.restrict(request.user, 'view').filter(
            Q(interruption_location_a=obj) | 
            Q(interruption_location=obj)
        ).distinct().count()
        
        return self.render('netbox_otnfaults/inc/site_otn_faults.html', extra_context={
            'faults_count': faults_count,
            'site_id': obj.pk,
        })


class SiteCutoverTasks(PluginTemplateExtension):
    """在站点相关对象中合并 A/Z 端关联的割接。"""

    models = ['dcim.site']

    def right_page(self) -> str:
        obj = self.context['object']
        request = self.context['request']
        cutovers_count = CutoverTask.objects.restrict(request.user, 'view').filter(
            Q(interruption_location_a=obj) | Q(interruption_location=obj)
        ).distinct().count()
        return self.render('netbox_otnfaults/inc/site_cutover_tasks.html', extra_context={
            'cutovers_count': cutovers_count,
            'site_id': obj.pk,
        })


def _get_contract_payment(request: HttpRequest, contract_id: int) -> 'Invoice':
    payment_id = request.GET['payment'].lstrip('0')
    # Invoice uses a positive BigAutoField primary key.
    if not payment_id.isascii() or not payment_id.isdigit() or len(payment_id) > 19:
        raise Http404
    payment_pk = int(payment_id)
    if payment_pk > 2**63 - 1 or not apps.is_installed('netbox_contract'):
        raise Http404

    invoice_model = apps.get_model('netbox_contract', 'Invoice')
    return get_object_or_404(
        invoice_model.objects.restrict(request.user, 'view').filter(
            contracts=contract_id,
            period_start__isnull=False,
            period_end__isnull=False,
        ).exclude(template=True),
        pk=payment_pk,
    )


def build_contract_fault_context(
    request: HttpRequest, contract_id: int, *, strict_payment: bool = True,
) -> dict[str, object]:
    """Build the related-fault table context for a contract."""
    faults_qs = (
        OtnFault.objects.restrict(request.user, 'view')
        .filter(contract_id=contract_id)
        .select_related('duty_officer', 'interruption_location_a')
        .prefetch_related('interruption_location', 'tags')
    )
    payment = None
    invalid_payment = False
    if 'payment' in request.GET:
        try:
            payment = _get_contract_payment(request, contract_id)
        except Http404:
            if strict_payment:
                raise
            invalid_payment = True
            faults_qs = faults_qs.none()

    fault_start_date = None
    fault_end_date = None
    fault_tag_ids: list[int] = []
    line_manager_name = ''
    if payment is not None:
        fault_start_date = payment.period_start
        fault_end_date = payment.period_end
        fault_tag_ids = list(payment.tags.values_list('pk', flat=True))

        creation = ObjectChange.objects.filter(
            changed_object_type=ContentType.objects.get_for_model(payment),
            changed_object_id=payment.pk,
            action=ObjectChangeActionChoices.ACTION_CREATE,
        ).select_related('user').only(
            'user', 'user__first_name', 'user__last_name', 'user__username',
        ).order_by('time', 'pk').first()
        creator = creation.user if creation else None
        if creator is None:
            faults_qs = faults_qs.none()
        else:
            faults_qs = faults_qs.filter(line_manager_id=creator.pk)
            line_manager_name = creator.get_full_name() or creator.get_username()
    elif not invalid_payment:
        fault_start_date = parse_date(
            request.GET.get('fault_occurrence_time_after', '')
        )
        fault_end_date = parse_date(
            request.GET.get('fault_occurrence_time_before', '')
        )
        fault_tag_ids = [
            int(tag_id)
            for tag_id in request.GET.getlist('fault_tag')
            if tag_id.isdigit()
        ]
    if fault_start_date:
        faults_qs = faults_qs.filter(
            fault_occurrence_time__date__gte=fault_start_date
        )
    if fault_end_date:
        faults_qs = faults_qs.filter(
            fault_occurrence_time__date__lte=fault_end_date
        )
    if fault_tag_ids:
        faults_qs = faults_qs.filter(tags__pk__in=fault_tag_ids).distinct()

    faults_table = ContractOtnFaultTable(faults_qs)
    faults_table.prefix = 'faults_'

    return {
        'faults_table': faults_table,
        'fault_start_date': fault_start_date,
        'fault_end_date': fault_end_date,
        'fault_tag_ids': fault_tag_ids,
        'filter_by_line_manager': payment is not None,
        'invalid_payment': invalid_payment,
        'line_manager_name': line_manager_name,
        'contract_id': contract_id,
    }


class ContractOtnFaults(PluginTemplateExtension):
    """在外购合同详情页注入关联故障列表。"""
    models = ['netbox_contract.contract']

    def right_page(self) -> str:
        obj = self.context['object']
        request = self.context['request']
        context = build_contract_fault_context(request, obj.pk, strict_payment=False)
        return self.render(
            'netbox_otnfaults/inc/contract_otn_faults.html',
            extra_context=context,
        )

template_extensions = [SiteOtnPaths, SiteOtnFaults, SiteCutoverTasks, ContractOtnFaults]
