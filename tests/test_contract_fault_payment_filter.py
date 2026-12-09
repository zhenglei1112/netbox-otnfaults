import ast
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from django.http import Http404, HttpRequest
from django.template import Context, Engine, Library
from django.utils.datastructures import MultiValueDict
from django.utils.dateparse import parse_date


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "netbox_otnfaults"
EXTENSION_PATH = PACKAGE_ROOT / "template_content.py"
VIEWS_PATH = PACKAGE_ROOT / "views.py"
URLS_PATH = PACKAGE_ROOT / "urls.py"
TEMPLATE_PATH = (
    PACKAGE_ROOT
    / "templates"
    / "netbox_otnfaults"
    / "inc"
    / "contract_otn_faults.html"
)


def test_contract_fault_query_filters_occurrence_date_inclusively() -> None:
    source = EXTENSION_PATH.read_text(encoding="utf-8-sig")

    assert "parse_date(" in source
    assert "request.GET.get('fault_occurrence_time_after', '')" in source
    assert "request.GET.get('fault_occurrence_time_before', '')" in source
    assert "fault_occurrence_time__date__gte=fault_start_date" in source
    assert "fault_occurrence_time__date__lte=fault_end_date" in source
    assert "request.GET.getlist('fault_tag')" in source
    assert "faults_qs.filter(tags__pk__in=fault_tag_ids).distinct()" in source
    assert "'fault_start_date': fault_start_date" in source
    assert "'fault_end_date': fault_end_date" in source
    assert "'fault_tag_ids': fault_tag_ids" in source


def test_contract_fault_query_is_permission_scoped_and_avoids_unused_work() -> None:
    source = EXTENSION_PATH.read_text(encoding="utf-8-sig")

    assert "OtnFault.objects.restrict(request.user, 'view')" in source
    assert ".select_related('duty_officer', 'interruption_location_a')" in source
    assert ".prefetch_related('interruption_location', 'tags')" in source
    assert "faults_qs.count()" not in source


def test_lightweight_contract_fault_fragment_endpoint_is_registered() -> None:
    views = VIEWS_PATH.read_text(encoding="utf-8-sig")
    urls = URLS_PATH.read_text(encoding="utf-8-sig")

    assert "class ContractOtnFaultFragmentView(PermissionRequiredMixin, View):" in views
    assert "permission_required = 'netbox_otnfaults.view_otnfault'" in views
    assert "build_contract_fault_context(request, contract_id)" in views
    assert "'netbox_otnfaults/inc/contract_otn_faults.html'" in views
    assert "'contract-faults/<int:contract_id>/'" in urls
    assert "name='contract_faults_fragment'" in urls


def test_contract_fault_card_clears_filter_through_fragment_endpoint() -> None:
    template = TEMPLATE_PATH.read_text(encoding="utf-8-sig")

    assert "fault_start_date|date:" in template
    assert "fault_tag_ids" in template
    assert "\u5339\u914d\u4ed8\u6b3e\u6807\u7b7e" in template
    assert "fault_end_date|date:" in template
    assert "contract_faults_fragment" in template
    assert 'hx-get="{{ contract_faults_url }}"' in template
    assert 'hx-target="#contract_otn_faults"' in template
    assert 'hx-select="#contract_otn_faults"' not in template
    assert 'hx-swap="outerHTML"' in template
    assert 'hx-push-url="false"' in template
    assert "request.path" not in template
    assert "mdi-filter-remove-outline" in template
    assert "\u6e05\u9664\u6545\u969c\u7b5b\u9009" in template


class ContractFaultPaymentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.apps = Mock()
        self.apps.is_installed.return_value = True
        self.invoices = self.apps.get_model.return_value.objects
        self.visible_invoices = self.invoices.restrict.return_value.filter.return_value.exclude.return_value
        self.lookup = Mock()
        self.faults = Mock()
        self.query = self.faults.restrict.return_value.filter.return_value.select_related.return_value.prefetch_related.return_value
        self.query.filter.return_value = self.query
        self.changes = Mock()
        self.creation = self.changes.filter.return_value.select_related.return_value.only.return_value.order_by.return_value
        self.content_types = Mock()
        self.table = Mock()
        self.request = SimpleNamespace(user=object(), GET=MultiValueDict())

        # Exercise the production functions without importing the NetBox app registry.
        tree = ast.parse(EXTENSION_PATH.read_text(encoding="utf-8-sig"))
        names = {"_get_contract_payment", "build_contract_fault_context", "ContractOtnFaults"}
        definitions = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names
        ]
        scope = {
            "HttpRequest": HttpRequest,
            "Http404": Http404,
            "parse_date": parse_date,
            "apps": self.apps,
            "get_object_or_404": self.lookup,
            "OtnFault": SimpleNamespace(objects=self.faults),
            "ObjectChange": SimpleNamespace(objects=self.changes),
            "ContentType": SimpleNamespace(objects=self.content_types),
            "ObjectChangeActionChoices": SimpleNamespace(ACTION_CREATE="create"),
            "ContractOtnFaultTable": self.table,
            "PluginTemplateExtension": SimpleNamespace,
        }
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(EXTENSION_PATH), "exec"), scope)
        self.build_context = scope["build_contract_fault_context"]
        self.extension = scope["ContractOtnFaults"](
            context={"object": SimpleNamespace(pk=7), "request": self.request},
            render=Mock(),
        )

    def test_payment_uses_scoped_invoice_and_creation_user(self) -> None:
        self.request.GET.update({
            "payment": "0009223372036854775807",
            "fault_occurrence_time_after": "2020-01-01",
            "fault_tag": "99",
        })
        payment = self.lookup.return_value
        payment.pk = 2**63 - 1
        payment.period_start = date(2026, 11, 1)
        payment.period_end = date(2026, 11, 30)
        payment.tags.values_list.return_value = [5, 6]
        creator = self.creation.first.return_value.user
        creator.pk = 11
        creator.get_full_name.return_value = ""
        creator.get_username.return_value = "otn-user"

        context = self.build_context(self.request, 7)

        self.apps.get_model.assert_called_once_with("netbox_contract", "Invoice")
        self.invoices.restrict.assert_called_once_with(self.request.user, "view")
        restricted_invoices = self.invoices.restrict.return_value
        restricted_invoices.filter.assert_called_once_with(
            contracts=7, period_start__isnull=False, period_end__isnull=False,
        )
        restricted_invoices.filter.return_value.exclude.assert_called_once_with(template=True)
        self.lookup.assert_called_once_with(self.visible_invoices, pk=payment.pk)
        self.content_types.get_for_model.assert_called_once_with(payment)
        self.changes.filter.assert_called_once_with(
            changed_object_type=self.content_types.get_for_model.return_value,
            changed_object_id=payment.pk,
            action="create",
        )
        selected_changes = self.changes.filter.return_value.select_related.return_value
        self.changes.filter.return_value.select_related.assert_called_once_with("user")
        selected_changes.only.assert_called_once_with(
            "user", "user__first_name", "user__last_name", "user__username",
        )
        selected_changes.only.return_value.order_by.assert_called_once_with("time", "pk")
        self.assertEqual(self.query.filter.call_args_list, [
            call(line_manager_id=11),
            call(fault_occurrence_time__date__gte=payment.period_start),
            call(fault_occurrence_time__date__lte=payment.period_end),
            call(tags__pk__in=[5, 6]),
        ])
        self.assertTrue(context["filter_by_line_manager"])
        self.assertEqual(context["line_manager_name"], "otn-user")
        self.assertEqual(context["fault_tag_ids"], [5, 6])

    def test_missing_creation_or_deleted_creator_returns_no_faults(self) -> None:
        self.request.GET["payment"] = "42"
        payment = self.lookup.return_value
        payment.period_start = date(2026, 11, 1)
        payment.period_end = date(2026, 11, 30)
        payment.tags.values_list.return_value = []
        empty_query = self.query.none.return_value
        empty_query.filter.return_value = empty_query

        for creation in (None, SimpleNamespace(user=None)):
            with self.subTest(creation=creation):
                self.creation.first.return_value = creation
                context = self.build_context(self.request, 7)
                self.table.assert_called_with(empty_query)
                self.assertTrue(context["filter_by_line_manager"])
                self.assertEqual(context["line_manager_name"], "")
        self.query.filter.assert_not_called()

    def test_invalid_payment_ids_do_not_reach_invoice_lookup(self) -> None:
        for payment_id in ("", "0", "-1", "+1", " 42", "４２", str(2**63), "9" * 5000):
            with self.subTest(payment_id=payment_id[:30]), self.assertRaises(Http404):
                self.request.GET["payment"] = payment_id
                self.build_context(self.request, 7)
        self.apps.get_model.assert_not_called()
        self.lookup.assert_not_called()

    def test_missing_contract_plugin_raises_404_for_fragment(self) -> None:
        self.request.GET["payment"] = "42"
        self.apps.is_installed.return_value = False
        with self.assertRaises(Http404):
            self.build_context(self.request, 7)
        self.apps.get_model.assert_not_called()

    def test_unavailable_invoice_raises_404_for_fragment(self) -> None:
        self.request.GET["payment"] = "42"
        self.lookup.side_effect = Http404
        with self.assertRaises(Http404):
            self.build_context(self.request, 7)
        self.changes.filter.assert_not_called()

    def test_invalid_or_unavailable_payment_only_empties_detail_card(self) -> None:
        self.lookup.side_effect = Http404
        for payment_id in ("", "42"):
            with self.subTest(payment_id=payment_id):
                self.request.GET["payment"] = payment_id
                self.request.GET["fault_occurrence_time_after"] = "2020-01-01"
                self.extension.right_page()
                context = self.extension.render.call_args.kwargs["extra_context"]
                self.table.assert_called_with(self.query.none.return_value)
                self.assertTrue(context["invalid_payment"])
                self.assertFalse(context["filter_by_line_manager"])
                self.assertIsNone(context["fault_start_date"])
        self.query.filter.assert_not_called()
        self.changes.filter.assert_not_called()

    def test_card_renders_filter_badges_and_clear_action_without_date_or_tags(self) -> None:
        engine = Engine()
        table_library = Library()

        @table_library.simple_tag
        def render_table(table: object) -> str:
            return ""

        engine.template_libraries["django_tables2"] = table_library
        template = engine.from_string(TEMPLATE_PATH.read_text(encoding="utf-8-sig"))
        cases = (
            ({"filter_by_line_manager": True, "line_manager_name": "otn-user"}, "线路主管：otn-user", True),
            ({"filter_by_line_manager": True}, "线路主管：无法确认", True),
            ({"invalid_payment": True}, "", True),
            ({}, "", False),
        )
        for context, badge, show_clear in cases:
            with self.subTest(context=context), patch(
                "django.urls.reverse", return_value="/contract-faults/7/",
            ):
                html = template.render(Context(
                    {"contract_id": 7, "faults_table": None, **context},
                    use_l10n=False,
                    use_tz=False,
                ))
                self.assertEqual("清除筛选" in html, show_clear)
                self.assertEqual(
                    '<span class="badge text-bg-warning">付款单筛选无效</span>' in html,
                    bool(context.get("invalid_payment")),
                )
                if badge:
                    self.assertIn(badge, html)
                else:
                    self.assertNotIn("线路主管", html)
