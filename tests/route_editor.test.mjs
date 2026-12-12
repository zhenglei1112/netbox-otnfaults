import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

function loadEditor() {
    const window = { initOTNMap(plugin) { this.editor = plugin; } };
    const context = vm.createContext({ window, document: {}, console });
    for (const file of ['services/RouteSnapperService.js', 'modes/route_editor_mode.js']) {
        const url = new URL('../netbox_otnfaults/static/netbox_otnfaults/js/' + file, import.meta.url);
        vm.runInContext(readFileSync(url, 'utf8'), context);
    }
    return context;
}

test('route requests require an endpoint and CSRF token and stay on the same origin', async () => {
    const context = loadEditor();
    const Service = context.window.RouteSnapperService;
    const calls = [];
    context.fetch = async (...args) => {
        calls.push(args);
        return { status: 403 };
    };
    for (const args of [['', 'test'], ['/route/', '']]) {
        assert.equal((await new Service(...args).calculateRoute([])).success, false);
    }
    assert.equal(calls.length, 0);
    const result = await new Service('/route/', 'test').calculateRoute([]);
    assert.match(result.message, /权限/);
    assert.equal(calls[0][0], '/route/');
    assert.equal(calls[0][1].headers['X-CSRFToken'], 'test');
    assert.equal(calls[0][1].mode, 'same-origin');
});

test('replacing the design during the final request prevents stale writes', async () => {
    const { window: { editor } } = loadEditor();
    editor.designData.sites = [{ coordinates: [112, 33] }, { coordinates: [113, 34] }];
    let finish;
    editor.routeSnapperService = { calculateRoute: () => new Promise(resolve => { finish = resolve; }) };
    let saves = 0;
    editor._saveToLocalStorage = () => saves++;
    const pending = editor._regeneratePaths();
    editor.designData.paths = [];
    finish({ success: false });
    await pending;
    assert.equal(saves, 0);
    assert.equal(editor.designData.paths.length, 0);
});

test('warnings restart the timer even without Bootstrap, a delay, or a close button', () => {
    const { window, document } = loadEditor();
    const timers = new Map();
    const visible = new Set();
    window.setTimeout = (callback, delay) => {
        timers.set(callback, delay);
        return callback;
    };
    window.clearTimeout = callback => timers.delete(callback);
    let bsDelay;
    const template = { content: { firstElementChild: {
        cloneNode() {
            const body = {};
            return {
                dataset: { bsDelay }, classList: { add() {} },
                querySelector: selector => selector === '.toast-body' ? body : null,
                remove() { visible.delete(this); },
            };
        },
    } } };
    const container = { append: toast => visible.add(toast) };
    document.getElementById = id => id === 'django-messages' ? container : template;
    for (const delay of [undefined, 'invalid', '-1', '10000']) {
        bsDelay = delay;
        window.editor._showRouteWarning('warning ' + delay);
        assert.equal(visible.size, 1);
        assert.deepEqual([...timers.values()], [delay === '10000' ? 10000 : 5000]);
        assert.equal([...visible][0].querySelector('.toast-body').textContent, 'warning ' + delay);
    }
    [...timers.keys()][0]();
    assert.equal(visible.size, 0);
});
