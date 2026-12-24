/* 시작: 정책 · 내 정보 불러오기 → 역할(팬 · 아티스트 · 관리자)에 맞는 화면 틀을 붙이고, 주소에 따라 안쪽 화면을 바꾼다 */
import { api, emit, h, icon, on, S } from './core.js';
import { errorBox, toast } from './ui.js';
import { connect, disconnect } from './realtime.js';
import { beep, loadMe, logout, openLink, switchBack } from './session.js';
import { navigate, onRoute, path } from './router.js';
import * as authView from './views/auth.js';
import * as fanView from './views/fan.js';
import * as idolView from './views/idol.js';
import * as adminView from './views/admin.js';
import * as appealView from './views/appeal.js';

const app = document.getElementById('app');
const bars = h('div');
const offline = h('div', { class: 'offline', role: 'status', hidden: true }, '연결이 끊겼어요. 다시 연결하는 중이에요.');
const stage = h('div', { style: 'flex:1;min-height:0;display:flex;flex-direction:column' });
let shell = null;          // { kind, el, route(), destroy() }

function kindOf(me) {
  if (!me) return 'auth';
  if (me.scope === 'appeal') return 'appeal';
  if (me.role === 'admin') return 'admin';
  return me.role === 'idol' ? 'idol' : 'fan';
}
const MODULES = { auth: authView, fan: fanView, idol: idolView, admin: adminView, appeal: appealView };

function render() {
  const kind = kindOf(S.me);
  const p = path();
  // 역할에 맞지 않는 주소는 알맞은 첫 화면으로
  if (kind === 'auth' && !['/login', '/signup', '/demo'].includes(p)) {
    if (p !== '/' && p !== '/admin') sessionStorage.setItem('pulse_next', p + location.search);
    return navigate('/login', { replace: true });
  }
  if (kind === 'auth' && p === '/demo' && !S.policy?.demo) return navigate('/login', { replace: true });
  if (kind !== 'auth' && ['/login', '/signup', '/demo'].includes(p)) return navigate(kind === 'admin' ? '/admin' : '/', { replace: true });
  if (kind === 'admin' && !p.startsWith('/admin')) return navigate('/admin', { replace: true });
  if (kind !== 'admin' && p.startsWith('/admin')) return navigate('/', { replace: true });
  if (kind === 'appeal' && p !== '/appeal') return navigate('/appeal', { replace: true });

  drawBars();
  if (!shell || shell.kind !== kind) {
    shell?.destroy?.();
    stage.replaceChildren();
    shell = { kind, ...MODULES[kind].mount(stage) };
  }
  shell.route(p);
  app.removeAttribute('aria-busy');
}

/* 위쪽 띠: 관리자가 다른 화면을 보는 중 · 시연 모드 */
function drawBars() {
  const me = S.me, out = [];
  if (me?.acting) {
    out.push(h('div', { class: 'bar-top', role: 'status' }, icon('eye', 16),
      h('span', null, `관리자 계정으로 ${me.role === 'idol' ? `아티스트 '${me.name}'` : '팬'} 화면을 보는 중`),
      h('button', { onclick: switchBack }, '관리자 화면으로')));
  } else if (me?.is_demo && S.policy?.demo) {
    out.push(h('div', { class: 'bar-top', role: 'status' },
      h('span', null, '시연 모드 · 결제와 개인정보 없이 둘러보는 중'),
      h('button', { onclick: () => logout({ toDemo: true }) }, '역할 바꾸기')));
  }
  bars.replaceChildren(...out);
}

/* 실시간 연결 상태 · 알림 */
let offTimer = null;
on('rt-status', live => {
  clearTimeout(offTimer);
  if (live) offline.hidden = true;
  else if (S.me) offTimer = setTimeout(() => { offline.hidden = false; }, 5000);
});
addEventListener('offline', () => { offline.hidden = false; offline.textContent = '인터넷 연결이 끊겼어요.'; });
addEventListener('online', () => { offline.hidden = true; offline.textContent = '연결이 끊겼어요. 다시 연결하는 중이에요.'; });

on('rt:notification', d => {
  S.unread += 1;
  emit('unread', S.unread);
  const prefs = S.me?.prefs || {};
  if (document.visibilityState === 'visible') toast(d.text, d.link ? { label: '보기', onClick: () => openLink(d.link) } : null);
  else if (prefs.browser && window.Notification?.permission === 'granted') {
    try { new Notification('Pulse', { body: d.text, tag: 'pulse-' + (d.kind || 'info'), icon: '/icon-192.png' }); } catch (e) { /* 안 되는 브라우저 */ }
  }
  if (prefs.sound) beep();
});
on('logged-out', () => {
  if (!S.me) return;
  S.me = null;
  disconnect();
  toast('로그인이 끝났어요. 다시 로그인해 주세요.');
  render();
});

/* 시작 */
async function boot() {
  app.replaceChildren(bars, offline, stage);
  // 예전 주소(#demo · #error=...)를 새 주소로
  const hash = location.hash;
  let err = null;
  if (hash.startsWith('#error=')) err = decodeURIComponent(hash.slice(7));
  if (hash) history.replaceState(null, '', hash === '#demo' ? '/demo' : location.pathname + location.search);
  try {
    S.policy = await api('/policy');
    await loadMe();
  } catch (e) {
    app.removeAttribute('aria-busy');
    stage.replaceChildren(errorBox(e, () => location.reload()));
    return;
  }
  if (S.me?.scope === 'full') connect();
  onRoute(render);
  render();
  if (err) toast(err);
}
boot();
