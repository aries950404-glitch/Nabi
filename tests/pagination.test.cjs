// Run with node --test tests/pagination.test.cjs.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '../apps/teeth/static/teeth/js/pagination.js'), 'utf8');
class Element {
    constructor(tag = 'div') { this.tagName = tag; this.children = []; this.attrs = {}; this.style = {}; this.dataset = {}; this.listeners = {}; this._text = ''; }
    set textContent(value) { this._text = String(value); this.children = []; }
    get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this._text = ''; this.children = children; }
    setAttribute(key, value) { this.attrs[key] = value; }
    addEventListener(event, listener) { this.listeners[event] = listener; }
    click() { if (!this.disabled) this.listeners.click?.(); }
}
function setup(kind, query = '?page=2&keep=yes#records') {
    const root = new Element();
    root.dataset = {kind, endpoint: '/api/list/', totalTarget: 'total'};
    const parts = Object.fromEntries(['items', 'status', 'summary', 'pagination'].map(k => [k, new Element()]));
    root.querySelector = selector => parts[selector.slice(6, -1)];
    const total = new Element();
    const location = {origin: 'http://localhost', href: 'http://localhost/' + query};
    const history = {pushes: [], replacements: [], pushState(a, b, url) { this.pushes.push(String(url)); location.href = String(url); }, replaceState(a, b, url) { this.replacements.push(String(url)); location.href = String(url); }};
    const events = {};
    const pending = [];
    const document = {createElement: tag => new Element(tag), createTextNode: text => { const e = new Element('#text'); e.textContent = text; return e; }, querySelectorAll: () => [root], getElementById: () => total};
    vm.runInNewContext(source, {document, location, history, URL, AbortController, window: {addEventListener: (name, fn) => { events[name] = fn; }}, fetch: (url, options) => new Promise((resolve, reject) => pending.push({url, options, resolve, reject}))});
    return {root, parts, total, location, history, events, pending};
}
const flush = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); };
function payload(kind, page = 2, total = 23) {
    const item = kind === 'rooms' ? {id: 12, name: 'journal', code: '12', notes: '<img src=x onerror=bad()>', progress: 35, days_worn: 10, days_until_visit: null, detail_url: '/rooms/12/', next_visit_edit_url: '/rooms/12/next-visit/'} : {id: 12, date: '2026-11-23', adjustment: 'entry', condition: 'a\nb', notes: '<script>bad()</script>', edit_url: '/edit/', delete_url: '/delete/'};
    return {results: total ? [item] : [], page, page_size: 10, total_count: total, total_pages: total ? 3 : 1, has_previous: page > 1, has_next: page < 3 && total > 0};
}
const respond = async (request, data, status = 200) => { request.resolve({ok: status === 200, status, json: async () => data}); await flush(); };
const all = element => [element, ...element.children.flatMap(all)];
const button = (state, label) => all(state.parts.pagination).find(e => e.tagName === 'button' && e.textContent === label);
for (const kind of ['rooms', 'entries']) {
    test(`${kind}: URL, history, accessible pages and safe content`, async () => {
        const s = setup(kind);
        assert.equal(s.pending[0].url.searchParams.get('page'), '2');
        await respond(s.pending[0], payload(kind));
        assert.equal(s.root.attrs['aria-busy'], 'false');
        assert.match(s.parts.items.textContent, /<(img|script)/);
        assert.equal(all(s.parts.items).some(e => ['img', 'script'].includes(e.tagName)), false);
        assert.equal(button(s, '2').attrs['aria-current'], 'page');
        button(s, '下一頁').click();
        await respond(s.pending[1], payload(kind, 3));
        assert.equal(s.history.pushes.length, 1);
        assert.match(s.location.href, /page=3/);
        assert.match(s.location.href, /keep=yes#records/);
        assert.equal(button(s, '下一頁').disabled, true);
        s.location.href = 'http://localhost/?page=2&keep=yes#records';
        s.events.popstate();
        await respond(s.pending[2], payload(kind, 2));
        assert.equal(s.history.pushes.length, 1);
        assert.match(s.parts.summary.textContent, /2／3/);
    });
    test(`${kind}: network failure retry and history failure`, async () => {
        const s = setup(kind);
        await respond(s.pending[0], payload(kind));
        const text = s.parts.items.textContent;
        button(s, '下一頁').click();
        s.pending[1].reject(new Error('offline')); await flush();
        assert.equal(s.parts.items.textContent, text);
        assert.match(s.location.href, /page=2/);
        const retry = all(s.parts.status).find(e => e.tagName === 'button');
        assert.ok(retry); retry.click();
        assert.equal(s.pending[2].url.searchParams.get('page'), '3');
        await respond(s.pending[2], payload(kind, 3));
        s.location.href = 'http://localhost/?page=1'; s.events.popstate();
        s.pending[3].reject(new Error('offline')); await flush();
        assert.match(s.parts.status.textContent, /尚未載入/);
        assert.match(s.location.href, /page=1/);
    });
    test(`${kind}: obsolete requests cannot overwrite state`, async () => {
        const s = setup(kind);
        await respond(s.pending[0], payload(kind));
        button(s, '3').click(); button(s, '1').click();
        assert.equal(s.pending[1].options.signal.aborted, true);
        await respond(s.pending[2], payload(kind, 1));
        const text = s.parts.summary.textContent;
        await respond(s.pending[1], payload(kind, 3));
        assert.equal(s.parts.summary.textContent, text);
        assert.match(s.location.href, /page=1/);
        assert.equal(s.root.attrs['aria-busy'], 'false');
    });
    test(`${kind}: empty, normalized URL and expired login`, async () => {
        const s = setup(kind, '?page=99&keep=yes#records');
        await respond(s.pending[0], payload(kind, 1, 0));
        assert.match(s.location.href, /page=1/);
        assert.equal(s.history.pushes.length, 0);
        assert.equal(s.parts.pagination.children.length, 0);
        assert.match(s.parts.items.textContent, /還沒有/);
        s.events.popstate();
        await respond(s.pending[1], {error: {code: 'authentication_required', message: '請先登入'}, login_url: '/accounts/login/'}, 401);
        assert.equal(all(s.parts.status).find(e => e.tagName === 'a').href, '/accounts/login/');
    });
}

for (const kind of ['rooms', 'entries']) {
    test(`${kind}: bounded page controls and server errors`, async () => {
        const s = setup(kind);
        const data = payload(kind);
        Object.assign(data, {page: 500, total_pages: 1000, total_count: 10000});
        await respond(s.pending[0], data);
        assert.equal(all(s.parts.pagination).filter(e => e.tagName === 'button').length, 7);
        assert.match(s.parts.pagination.textContent, /…/);
        button(s, '501').click();
        await respond(s.pending[1], {error: {message: 'server error'}}, 500);
        assert.match(s.parts.status.textContent, /重試/);
        assert.match(s.parts.summary.textContent, /500／1000/);
        all(s.parts.status).find(e => e.tagName === 'button').click();
        s.pending[2].resolve({ok: true, status: 200, json: async () => { throw new SyntaxError('invalid JSON'); }});
        await flush();
        assert.match(s.parts.status.textContent, /重試/);
    });
    test(`${kind}: obsolete rejection cannot clear newer loading`, async () => {
        const s = setup(kind);
        await respond(s.pending[0], payload(kind));
        button(s, '3').click(); button(s, '1').click();
        s.pending[1].reject(new Error('old failure')); await flush();
        assert.equal(s.root.attrs['aria-busy'], 'true');
        assert.equal(s.parts.status.textContent, '載入中…');
        await respond(s.pending[2], payload(kind, 1));
        assert.equal(s.root.attrs['aria-busy'], 'false');
    });
}
test('journal cards preserve all reminder branches', async () => {
    const s = setup('rooms');
    const data = payload('rooms');
    const base = data.results[0];
    data.results = [null, 0, 2, 10, -1].map(days => ({...base, next_visit_date: days === null ? null : '2026-11-23', days_until_visit: days}));
    await respond(s.pending[0], data);
    for (const text of ['尚未設定', '還沒有設定下次回診日期', '今天回診', '回診快到囉', '慢慢期待', '已過回診日期', '修改回診日期']) assert.ok(s.parts.items.textContent.includes(text), text);
});
