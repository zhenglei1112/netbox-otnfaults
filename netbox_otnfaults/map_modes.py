from django.urls import reverse

LOCATION_MODE_PLUGIN = 'location_mode.js?v=fault-path-highlight-3'

MAP_MODE_DEFAULTS = {
    'basemap': 'network',
    'projection': 'globe',
    'layers': {},
    'controls': ['navigation', 'fullscreen', 'scale'],
    'js_files': [],
    'plugin_file': 'unified_map_core.js' # Fallback
}

MAP_MODES = {
    'fault': {
        'title': '一张图',
        'plugin_file': 'fault_mode.js?v=cutover-layers-1',
        'projection': 'globe',
        'header_actions': [
            {
                'label': '查看列表',
                'url_name': 'plugins:netbox_otnfaults:otnfault_list',
                'icon': 'mdi-format-list-bulleted'
            }
        ],
        'layers': {},
        'js_files': [
            'utils/fault_icons.js?v=cutover-layers-1',      # SVG图标库（必须在fault_mode.js之前）
            'core/config.js',
            'utils/api.js?v=path-pagination-1',
            'services/MapStylePreferenceService.js',
            'services/FaultDataService.js',
            'controls/MapStylePreferenceControl.js',
            'controls/LayerToggleControl.js?v=cutover-default-1',
            'controls/FaultStatisticsControl.js?v=top5-path-reverse-2',
            'controls/FaultLegendControl.js',
            'controls/SearchControl.js'
        ]
    },
    'statistics_cable_break': {
        'title': '光缆中断故障地图',
        'plugin_file': 'statistics_cable_break_mode.js?v=12',
        'projection': 'mercator',
        'header_actions': [],
        'js_files': [
            'core/config.js',
            'utils/api.js',
            'services/MapStylePreferenceService.js',
            'services/FaultDataService.js',
            'controls/MapStylePreferenceControl.js',
            'controls/FaultLegendControl.js',
            'controls/SearchControl.js'
        ],
        'layers': {}
    },
    'location': {
        'title': '位置地图',
        'plugin_file': LOCATION_MODE_PLUGIN,
        'projection': 'mercator',
        'controls': ['navigation', 'fullscreen', 'measures'],
        'layers': {},
        'js_files': [
            'services/MapStylePreferenceService.js',
            'controls/MapStylePreferenceControl.js',
            'controls/SearchControl.js'
        ]
    },
    'path': {
        'title': '路径地图',
        'plugin_file': LOCATION_MODE_PLUGIN,
        'projection': 'mercator',
        'controls': ['navigation', 'fullscreen', 'measures'],
        'layers': {},
        'js_files': [
            'services/MapStylePreferenceService.js',
            'controls/MapStylePreferenceControl.js',
            'controls/SearchControl.js'
        ]
    },
    'pathgroup': {
        'title': '路径组地图',
        'plugin_file': LOCATION_MODE_PLUGIN,
        'projection': 'mercator',
        'controls': ['navigation', 'fullscreen', 'measures'],
        'layers': {},
        'js_files': [
            'services/MapStylePreferenceService.js',
            'controls/MapStylePreferenceControl.js',
            'controls/LayerToggleControl.js?v=pathgroup-overlays-3',
            'controls/SpatialSelectControl.js'
        ]
    },
    'route_editor': {
        'title': 'OTN线路设计器',
        'plugin_file': 'route_editor_mode.js?v=otn-routing-2',
        'projection': 'mercator',
        'controls': ['navigation', 'fullscreen', 'measures'],
        'layers': {},
        'js_files': ['services/RouteSnapperService.js?v=otn-routing-2'],
        'header_actions': []
    }
}

def get_mode_config(mode_name, context=None):
    """
    获取合并后的模式配置
    
    Args:
        mode_name (str): 模式名称
        context (dict): 用于格式化动态字符串的上下文
        
    Returns:
        dict: 合并默认值后的完整配置
    """
    context = context or {}
    mode_config = MAP_MODES.get(mode_name, {}).copy()
    
    # 合并默认值
    config = MAP_MODE_DEFAULTS.copy()
    config.update(mode_config)
    
    # 直接设置模式名称
    config['name'] = mode_name
    
    # 动态处理 header_info (如果定义为格式化字符串)
    # 这里留给视图层处理，但在配置中可以定义模板
    
    return config
