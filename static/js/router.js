/* 주소(경로)에 따라 화면을 고른다. 뒤로 가기 · 새로 고침 · 주소 공유가 그대로 된다. */
const routes = [];
let handler = null;

export function route(pattern, fn) {
  const keys = [];
  const rx = new RegExp('^' + pattern.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '/?$');
  routes.push({ rx, keys, fn });
}
export function match(path) {
  for (const r of routes) {
    const m = path.match(r.rx);
    if (m) return { fn: r.fn, params: Object.fromEntries(r.keys.map((k, i) => [k, decodeURIComponent(m[i + 1])])) };
  }
  return null;
}
export function onRoute(fn) { handler = fn; }
export function navigate(path, { replace = false } = {}) {
  if (path === location.pathname + location.search && !replace) return handler?.();
  history[replace ? 'replaceState' : 'pushState'](null, '', path);
  handler?.();
}
export const path = () => location.pathname;
export const query = () => Object.fromEntries(new URLSearchParams(location.search));

window.addEventListener('popstate', () => handler?.());
document.addEventListener('click', e => {
  const a = e.target.closest('a[data-link]');
  if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  navigate(a.getAttribute('href'));
});
