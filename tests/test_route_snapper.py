"""Exercise the routing endpoint without importing the NetBox application."""

import ast
import importlib.util
import logging
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch

import django.conf
from django.middleware.csrf import get_token

ROOT = Path(__file__).resolve().parents[1] / 'netbox_otnfaults'
POINTS = [{'lng': 112, 'lat': 33}, {'lng': 112.04, 'lat': 33}]


class RouteSnapperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        settings = django.conf.settings
        if not settings.configured:
            settings.configure(REST_FRAMEWORK={'UNAUTHENTICATED_USER': None}, USE_I18N=False)
        from rest_framework.authentication import SessionAuthentication
        from rest_framework.permissions import IsAuthenticated
        from rest_framework.request import Request
        from rest_framework.response import Response
        from rest_framework.test import APIRequestFactory
        from rest_framework.views import APIView

        cls.factory = APIRequestFactory(enforce_csrf_checks=True)
        spec = importlib.util.spec_from_file_location(
            'route_test.services.otn_path_graph', ROOT / 'services/otn_path_graph.py'
        )
        cls.graph = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.graph)
        source = ROOT / 'api/views.py'
        tree = ast.parse(source.read_text(encoding='utf-8'))
        view = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'RouteSnapperView')
        namespace = dict(locals(), __package__='route_test.api', logger=logging.getLogger(__name__))
        exec(compile(ast.Module(body=[view], type_ignores=[]), str(source), 'exec'), namespace)
        cls.endpoint = staticmethod(namespace['RouteSnapperView'].as_view())

    def setUp(self) -> None:
        self.graph._otn_path_graph_service = None
        self.manager = Mock()
        models = ModuleType('route_test.models')
        models.OtnPath = SimpleNamespace(objects=self.manager)
        modules = patch.dict(sys.modules, {
            'route_test.models': models,
            self.graph.__name__: self.graph,
        })
        modules.start()
        self.addCleanup(modules.stop)
        self.user = SimpleNamespace(is_active=True, is_authenticated=True, has_perm=Mock(return_value=True))

    def post(self, points: list[Any], *, anonymous: bool = False, csrf: bool = True) -> Any:
        request = self.factory.post('/', {'waypoints': points}, format='json')
        if not anonymous:
            request.user = self.user
        if csrf:
            request.META['HTTP_X_CSRFTOKEN'] = get_token(request)
            request.COOKIES[django.conf.settings.CSRF_COOKIE_NAME] = request.META['CSRF_COOKIE']
        return self.endpoint(request)

    def test_session_csrf_and_permission_precede_graph_load(self) -> None:
        self.assertEqual(self.post(POINTS, anonymous=True).status_code, 403)
        self.assertEqual(self.post(POINTS, csrf=False).status_code, 403)
        self.user.has_perm.return_value = False
        self.assertEqual(self.post(POINTS).status_code, 403)
        self.user.has_perm.assert_called_once_with('netbox_otnfaults.view_otnpath')
        self.assertFalse(self.manager.mock_calls)

    def test_invalid_points_do_not_trigger_graph_load(self) -> None:
        for point in [None, {}, {'lng': 'nan', 'lat': 33}, {'lng': 112, 'lat': 91}]:
            self.assertEqual(self.post([POINTS[0], point]).status_code, 400)
        self.assertFalse(self.manager.mock_calls)

    def test_geometry_and_visibility_changes(self) -> None:
        rows = [
            (1, 1, [[112, 33], [112.01, 33.01]]),
            (2, 1, {'type': 'LineString', 'coordinates': [[112.01, 33.01], [112.02, 33]]}),
            (3, 1, {'type': 'MultiLineString', 'coordinates': [
                [[112.02, 33], [112.03, 33.01], [112.04, 33]],
                [[112.2, 33], [112.3, 33]],
            ]}),
            (4, 1, [[112, 33], None, [112.04, 33]]),
        ]
        paths = self.manager.restrict.return_value
        paths.exclude.return_value = paths.order_by.return_value = paths
        paths.values_list.side_effect = lambda *fields: (
            SimpleNamespace(iterator=lambda: iter(rows)) if 'geometry' in fields
            else [row[:2] for row in rows]
        )
        result = self.post(POINTS).data
        self.manager.restrict.assert_called_once_with(self.user, 'view')
        self.assertEqual(result['route']['geometry']['coordinates'], [
            [112, 33], [112.01, 33.01], [112.02, 33], [112.03, 33.01], [112.04, 33],
        ])
        self.assertTrue(self.post([POINTS[0], {'lng': 112.3, 'lat': 33}]).data['fallback'])
        rows[0] = (1, 2, [[112, 33], [112.005, 33.02], [112.01, 33.01]])
        self.assertEqual(self.post(POINTS).data['route']['geometry']['coordinates'][1], [112.005, 33.02])
        rows.pop(1)
        self.assertTrue(self.post(POINTS).data['fallback'])
