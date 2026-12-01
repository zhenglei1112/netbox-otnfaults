import ast
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock


REPO_ROOT = Path(__file__).resolve().parents[1]
VIEWS_PATH = REPO_ROOT / "netbox_otnfaults" / "views.py"
LOCATION_MODE_PATH = (
    REPO_ROOT
    / "netbox_otnfaults"
    / "static"
    / "netbox_otnfaults"
    / "js"
    / "modes"
    / "location_mode.js"
)


class LocationMapFaultSitesViewTestCase(unittest.TestCase):
    def test_fault_location_map_includes_a_and_all_z_sites_in_view_bounds(self) -> None:
        views_source = VIEWS_PATH.read_text(encoding="utf-8")
        location_source = LOCATION_MODE_PATH.read_text(encoding="utf-8")

        self.assertIn("if location_site_ids:", views_source)
        self.assertIn("role_display = 'A端' if site.pk == a_site_pk else 'Z端'", views_source)
        self.assertIn("highlight_sites_data.append({", views_source)
        self.assertIn("_fitHighlightedSitesBounds(sitesData)", location_source)
        self.assertIn("bounds.extend([site.lng, site.lat]);", location_source)
        self.assertIn("map.fitBounds(bounds, { padding: 80, maxZoom: 12 });", location_source)


class LocationMapFaultPathsTest(unittest.TestCase):
    def setUp(self) -> None:
        try:
            from django.core.serializers.json import DjangoJSONEncoder
            from django.db.models import Q
            from django.http import HttpRequest, HttpResponse
        except ImportError:
            self.skipTest('Django is required to exercise the path filters')

        tree = ast.parse(VIEWS_PATH.read_text(encoding='utf-8'))
        view = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'LocationMapView')
        view.bases.clear()
        names = {'get', '_parse_coordinates', '_get_fault_path_highlight'}
        view.body = [node for node in view.body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.paths = Mock()
        namespace = {
            'Any': Any, 'HttpRequest': HttpRequest, 'HttpResponse': HttpResponse,
            'DjangoJSONEncoder': DjangoJSONEncoder, 'Q': Q, 'json': json,
            'OtnPath': SimpleNamespace(objects=self.paths),
            'Site': SimpleNamespace(objects=Mock(**{'filter.return_value': []})),
            'get_plugin_settings': dict,
            'get_mode_config': Mock(return_value={}),
            'build_map_preference_context': Mock(return_value={}),
            'render': Mock(side_effect=lambda request, template, context: context),
        }
        exec(compile(ast.Module(body=[view], type_ignores=[]), str(VIEWS_PATH), 'exec'), namespace)
        coords_path = VIEWS_PATH.parent / 'services/fault_coordinates.py'
        coords_tree = ast.parse(coords_path.read_text(encoding='utf-8'))
        coordinates = next(node for node in coords_tree.body if isinstance(node, ast.FunctionDef)
                           and node.name == 'path_geometry_coordinates')
        exec(compile(ast.Module(body=[coordinates], type_ignores=[]), str(coords_path), 'exec'), namespace)
        self.groups = Mock()
        namespace['OtnPathGroup'] = SimpleNamespace(objects=self.groups)
        self.view = namespace['LocationMapView']()
        self.view._build_map_data_url = Mock(return_value='')
        self.query = self.paths.restrict.return_value
        self.rows = self.query.filter.return_value.exclude.return_value.values_list
        self.rows.return_value = []
        self.user = object()

    def test_matches_both_directions_and_all_distinct_z_sites(self) -> None:
        from django.db.models import Q

        line = [[125, 44], [126, 45]]
        multiline = {'type': 'MultiLineString', 'coordinates': [line, [[126, 45], [128, 46]]]}
        self.rows.return_value = [(1, line), (2, multiline), (3, [])]

        context = self.view.get(SimpleNamespace(
            user=self.user, GET={'fault': '1', 'a_site': '10', 'z_sites': '10,20,30,20', 'q': '44,125'},
        ))

        self.paths.restrict.assert_called_once_with(self.user, 'view')
        self.query.filter.assert_called_once_with(
            Q(site_a_id=10, site_z_id__in={20, 30}) | Q(site_z_id=10, site_a_id__in={20, 30}),
        )
        features = json.loads(context['highlight_path_data'])['features']
        self.assertEqual([feature['properties']['id'] for feature in features], [1, 2])
        self.assertEqual(features[0]['geometry'], {'type': 'LineString', 'coordinates': line})
        self.assertEqual(features[1]['geometry'], multiline)
        self.assertEqual((context['target_lat'], context['target_lng']), (44, 125))

    def test_skips_self_loop_single_ended_picker_and_generic_maps(self) -> None:
        for params in (
            {'fault': '1', 'a_site': '10', 'z_sites': '10'},
            {'fault': '1', 'a_site': '10'},
            {'fault': '1', 'z_sites': '20'},
            {'fault': '1', 'a_site': '10', 'z_sites': '20', 'picker': 'true'},
            {'a_site': '10', 'z_sites': '20'},
        ):
            with self.subTest(params=params):
                request = SimpleNamespace(user=self.user, GET={'q': '0,125', **params})
                context = self.view.get(request)
                self.assertIsNone(json.loads(context['highlight_path_data']))
                self.assertEqual(context['target_lat'], 0)
                self.paths.restrict.assert_not_called()

    def test_multiline_geometry_contributes_all_points_to_path_and_group_centers(self) -> None:
        geometry = {
            'type': 'MultiLineString',
            'coordinates': [[[120, 30], [121, 31]], [[122, 32], [126, 36]]],
        }
        path = SimpleNamespace(pk=1, name='Path', geometry=geometry, get_absolute_url=lambda: '/path/')
        self.paths.get.return_value = path
        group = self.groups.get.return_value
        group.name = 'Group'
        group.get_absolute_url.return_value = '/group/'
        group.group_sites.select_related.return_value.all.return_value = []
        paths = group.paths.exclude.return_value.exclude.return_value
        paths.exists.return_value = True
        paths.__iter__ = Mock(return_value=iter([path]))

        path_context = self.view.get(SimpleNamespace(GET={'q': '0,0', 'path_id': '1'}))
        group_context = self.view.get(SimpleNamespace(GET={'q': '0,0', 'path_group_id': '1'}))

        self.assertEqual(json.loads(path_context['map_center']), [122.25, 32.25])
        self.assertEqual(json.loads(group_context['map_center']), [123, 33])


if __name__ == "__main__":
    unittest.main()
