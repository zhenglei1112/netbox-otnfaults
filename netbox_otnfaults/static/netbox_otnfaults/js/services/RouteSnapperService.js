/** Calculate a route along existing OTN paths. */
class RouteSnapperService {
    constructor(apiUrl, csrfToken) {
        this.apiUrl = apiUrl;
        this.csrfToken = csrfToken;
    }

    async calculateRoute(waypoints) {
        if (!this.apiUrl || !this.csrfToken) {
            return { success: false, message: '路由配置缺失，已使用直线连接。请刷新页面重试。' };
        }
        try {
            const response = await fetch(this.apiUrl, {
                method: 'POST',
                mode: 'same-origin',
                headers: {
                    'X-CSRFToken': this.csrfToken,
                    'Accept': 'application/json',
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ waypoints })
            });
            if (response.status === 403) {
                return { success: false, message: '无法访问沿线路由，已使用直线连接。请检查登录状态和路径查看权限。' };
            }
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            return await response.json();
        } catch (error) {
            console.error('[RouteSnapperService] 路由请求失败:', error);
            return { success: false, error: '无法获取沿线路由' };
        }
    }
}

window.RouteSnapperService = RouteSnapperService;
