"""Build a routing graph from the geometries of existing optical paths."""

from __future__ import annotations

import logging
import math
from itertools import pairwise
from typing import TYPE_CHECKING, Any, TypedDict

if TYPE_CHECKING:
    from django.db.models import QuerySet

try:
    import networkx as nx
except ImportError:
    nx = None

logger = logging.getLogger(__name__)
Coordinate = tuple[float, float]


class Waypoint(TypedDict):
    lng: float
    lat: float


class OtnPathGraphService:
    def __init__(self, paths: QuerySet) -> None:
        self.versions: list[tuple[int, Any]] = []
        self._graph = self._load_graph(paths) if nx is not None else None

    def _load_graph(self, paths: QuerySet) -> nx.Graph:
        graph = nx.Graph()
        for pk, updated, geometry in paths.values_list('pk', 'last_updated', 'geometry').iterator():
            self.versions.append((pk, updated))
            lines = [geometry]
            if isinstance(geometry, dict):
                if geometry.get('type') == 'LineString':
                    lines = [geometry.get('coordinates')]
                elif geometry.get('type') == 'MultiLineString':
                    lines = geometry.get('coordinates')
                else:
                    continue
            if not isinstance(lines, list):
                continue

            for line in lines:
                if not isinstance(line, list):
                    continue
                for start, end in pairwise(map(self._normalize_node, line)):
                    if start is not None and end is not None and start != end:
                        graph.add_edge(start, end, weight=self._haversine(start, end))

        logger.info('OTN 路径图已加载：%d 个节点，%d 条边', graph.number_of_nodes(), graph.number_of_edges())
        return graph

    @staticmethod
    def _normalize_node(point: Any) -> Coordinate | None:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            return None
        try:
            lng, lat = float(point[0]), float(point[1])
        except (TypeError, ValueError, OverflowError):
            return None
        if -180 <= lng <= 180 and -90 <= lat <= 90:
            return round(lng, 5), round(lat, 5)
        return None

    @staticmethod
    def _haversine(start: Coordinate, end: Coordinate) -> float:
        lng1, lat1 = map(math.radians, start)
        lng2, lat2 = map(math.radians, end)
        a = math.sin((lat2 - lat1) / 2) ** 2 + (
            math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
        )
        return 2 * 6371000 * math.asin(math.sqrt(min(a, 1)))

    def find_nearest_node(self, lng: float, lat: float, max_distance: float = 50000) -> Coordinate | None:
        if not self._graph:
            return None

        nearest = None
        nearest_distance = max_distance
        for node in self._graph:
            distance = self._haversine((lng, lat), node)
            if distance <= max_distance and (nearest is None or distance < nearest_distance):
                nearest = node
                nearest_distance = distance
        return nearest

    def calculate_route(self, waypoints: list[Waypoint]) -> dict[str, Any]:
        if len(waypoints) < 2:
            return {'success': False, 'error': '至少需要两个途经点'}
        if nx is None:
            return self._fallback_straight_line(waypoints, '路由服务缺少 NetworkX 依赖')
        if not self.is_available():
            return self._fallback_straight_line(waypoints, '没有可用于计算路由的光缆路径数据')

        route_nodes = []
        for wp in waypoints:
            node = self.find_nearest_node(wp['lng'], wp['lat'], max_distance=100000)
            if node is None:
                return self._fallback_straight_line(waypoints, '选点附近没有可用光缆路径')
            route_nodes.append(node)

        full_path = [route_nodes[0]]
        total_length = 0.0
        for start, end in pairwise(route_nodes):
            try:
                path = nx.shortest_path(self._graph, start, end, weight='weight')
            except nx.NetworkXNoPath:
                return self._fallback_straight_line(waypoints, '选点之间没有连通的光缆路径')
            full_path.extend(path[1:])
            total_length += sum(self._graph[a][z]['weight'] for a, z in pairwise(path))

        if len(full_path) < 2:
            return self._fallback_straight_line(waypoints, '选点匹配到了同一个光缆路径节点')
        return {
            'success': True,
            'route': {
                'geometry': {'type': 'LineString', 'coordinates': [list(node) for node in full_path]},
                'length_meters': total_length,
            },
        }

    def _fallback_straight_line(self, waypoints: list[Waypoint], reason: str) -> dict[str, Any]:
        coordinates = [(wp['lng'], wp['lat']) for wp in waypoints]
        return {
            'success': True,
            'route': {
                'geometry': {'type': 'LineString', 'coordinates': [list(point) for point in coordinates]},
                'length_meters': sum(self._haversine(start, end) for start, end in pairwise(coordinates)),
            },
            'fallback': True,
            'message': f'{reason}，已使用直线连接。',
        }

    def is_available(self) -> bool:
        return self._graph is not None and self._graph.number_of_edges() > 0


_otn_path_graph_service: OtnPathGraphService | None = None


def get_otn_path_graph_service(user: Any = None) -> OtnPathGraphService:
    from ..models import OtnPath

    global _otn_path_graph_service
    # The offline diagnostic script runs without a request user.
    paths = OtnPath.objects.all() if user is None else OtnPath.objects.restrict(user, 'view')
    paths = paths.exclude(geometry__isnull=True).exclude(geometry={}).exclude(geometry=[]).order_by('pk')
    cached = _otn_path_graph_service
    if cached is not None and cached.versions == list(paths.values_list('pk', 'last_updated')):
        return cached

    service = OtnPathGraphService(paths)
    # Publish only a complete graph. Retry on the next request if no data was available.
    if service.is_available():
        _otn_path_graph_service = service
    return service
