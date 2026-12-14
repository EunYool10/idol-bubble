/* Pulse — 팬 / 아이돌 / 관리자 클라이언트 */
const $app = document.getElementById('app');
const S = { token: localStorage.getItem('token') || '', me: null, policy: null, view: 'chats', id: null, back: null, timer: null, adminTab: 'dash' };

/* ───────── 아이콘 ───────── */
const I = {
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4A1.5 1.5 0 0 1 4 14.5z"/></svg>',
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg>',
  user: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="8.5" r="4"/><path d="M4.5 20c1.2-3.6 4-5.2 7.5-5.2s6.3 1.6 7.5 5.2" stroke-linecap="round"/></svg>',
  back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 5-7 7 7 7"/></svg>',
  menu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
  smile: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><path d="M8.5 14c.9 1.3 2.1 2 3.5 2s2.6-.7 3.5-2"/><circle cx="9.2" cy="10" r=".6" fill="currentColor"/><circle cx="14.8" cy="10" r=".6" fill="currentColor"/></svg>',
  mail: '<svg viewBox="0 0 24 24" fill="#8a8a8f"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h15A1.5 1.5 0 0 1 21 6.5v.3l-9 5.6-9-5.6zM3 8.6l9 5.6 9-5.6v8.9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z"/></svg>',
  kakao: '<svg viewBox="0 0 24 24"><path fill="#3c1e1e" d="M12 4C7 4 3 7.1 3 11c0 2.5 1.7 4.7 4.2 6l-.9 3.4c-.1.3.3.6.6.4l4-2.7h1.1c5 0 9-3.1 9-7s-4-7.1-9-7.1z"/></svg>',
  naver: '<svg viewBox="0 0 24 24"><path fill="#fff" d="M14.6 12.6 9.2 5H5v14h4.4v-7.6L14.8 19H19V5h-4.4z"/></svg>',
  google: '<svg viewBox="0 0 48 48"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>',
};
const svg = n => { const s = document.createElement('span'); s.style.display = 'contents'; s.innerHTML = I[n]; return s; };

/* ───────── 유틸 ───────── */
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'style') el.style.cssText = v;
    else if (k === 'value') el.value = v;
    else if (v !== false && v != null) el.setAttribute(k === 'cls' ? 'class' : k, v);
  }
  for (const c of kids.flat(3)) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(c));
  return el;
}
async function api(path, body) {
  const res = await fetch('/api' + path, {
    method: body ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json', ...(S.token ? { Authorization: 'Bearer ' + S.token } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && S.token) { setToken(''); render(); }
  if (!res.ok) throw new Error(data.error || '오류가 발생했어요');
  return data;
}
function setToken(t) { S.token = t; S.me = null; t ? localStorage.setItem('token', t) : localStorage.removeItem('token'); }
function toast(msg) { document.querySelector('.toast')?.remove(); const t = h('div', { cls: 'toast' }, msg); document.body.append(t); setTimeout(() => t.remove(), 2600); }
function sheet(title, text, ok = '확인', cancel = '취소', extra = null) {
  return new Promise(res => {
    const close = v => { d.remove(); res(v); };
    const d = h('div', { cls: 'dim', onclick: e => e.target === d && close(false) },
      h('div', { cls: 'sheet' }, h('h3', {}, title), text && h('p', {}, text), extra,
        h('div', { cls: 'row' }, cancel && h('button', { cls: 'btn line', onclick: () => close(false) }, cancel),
          h('button', { cls: 'btn', onclick: () => close(true) }, ok))));
    document.body.append(d);
    d.querySelector('input')?.focus();
  });
}
async function ask(title, placeholder, value = '') {
  const inp = h('input', { cls: 'inp', placeholder, value, style: 'margin-bottom:12px;height:46px;font-size:15px' });
  return (await sheet(title, '', '확인', '취소', inp)) ? inp.value.trim() : null;
}
const won = n => (n || 0).toLocaleString('ko-KR') + '원';
const pad = n => String(n).padStart(2, '0');
const clock = ts => { const d = new Date(ts * 1000), hr = d.getHours(); return `${hr < 12 ? '오전' : '오후'} ${hr % 12 || 12}:${pad(d.getMinutes())}`; };
const dayLabel = ts => { const d = new Date(ts * 1000); return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 ${'일월화수목금토'[d.getDay()]}요일`; };
const fullDate = ts => { const d = new Date(ts * 1000); return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`; };
function shortDate(ts, now) {
  const d = new Date(ts * 1000), n = new Date(now * 1000);
  if (d.toDateString() === n.toDateString()) return clock(ts);
  const y = new Date(n); y.setDate(n.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return '어제';
  return `${d.getMonth() + 1}월 ${d.getDate()}일`;
}
function left(sec) {
  if (sec <= 0) return '곧';
  const d = Math.floor(sec / 86400), hr = Math.floor(sec % 86400 / 3600);
  return d ? `${d}일 ${hr}시간` : hr ? `${hr}시간` : `${Math.max(1, Math.floor(sec / 60))}분`;
}
function stopPoll() { clearInterval(S.timer); S.timer = null; }
function go(view, id = null) { stopPoll(); S.view = view; S.id = id; render(); window.scrollTo(0, 0); }
function avatar(i, size) {
  return h('div', { cls: 'av' + (i.status === 'banned' ? ' off' : ''), style: `width:${size}px;height:${size}px;font-size:${size * .4}px;background:${i.color || '#c7c7d1'}` },
    i.avatar ? h('img', { src: i.avatar, alt: '', style: 'width:100%;height:100%;object-fit:cover' }) : (i.name || '?')[0]);
}

/* ───────── 관리자 빠른 계정 전환 ───────── */
const adminToken = () => localStorage.getItem('admin_token') || '';
async function switchTo(target) {
  const base = S.me?.role === 'admin' ? S.token : adminToken();
  try {
    const res = await fetch('/api/admin/switch', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + base }, body: JSON.stringify({ target }) });
    const r = await res.json();
    if (!res.ok) throw new Error(r.error || '전환 실패');
    localStorage.setItem('admin_token', base);
    setToken(r.token); S.view = target === 'fan' ? 'chats' : 'idol'; render();
  } catch (e) { toast(e.message); }
}
function backToAdmin() { setToken(adminToken()); localStorage.removeItem('admin_token'); S.view = 'admin'; render(); }
async function switchSheet() {
  let idols = [];
  try {
    const res = await fetch('/api/admin/overview', { headers: { Authorization: 'Bearer ' + (S.me?.role === 'admin' ? S.token : adminToken()) } });
    idols = ((await res.json()).idols || []).filter(i => i.status === 'active');
  } catch (e) { /* 목록 없이 진행 */ }
  const d = h('div', { cls: 'dim', onclick: e => e.target === d && d.remove() });
  const pick = f => () => { d.remove(); f(); };
  d.append(h('div', { cls: 'sheet', style: 'padding:18px 0 20px;max-height:80vh;overflow-y:auto' },
    h('h3', { style: 'padding:0 20px 6px' }, '계정 전환'),
    S.me?.role !== 'admin' && h('div', { cls: 'item', onclick: pick(backToAdmin) }, h('div', { cls: 'av', style: 'width:40px;height:40px;background:#16171b;font-size:14px' }, 'A'), h('div', { cls: 'mid' }, h('div', { cls: 't' }, '관리자'), h('div', { cls: 's' }, '관리자 화면으로 돌아가기'))),
    h('div', { cls: 'item', onclick: pick(() => switchTo('fan')) }, h('div', { cls: 'av', style: 'width:40px;height:40px;background:#c7c7d1;font-size:14px' }, '팬'), h('div', { cls: 'mid' }, h('div', { cls: 't' }, '일반 사용자(팬) 화면'), h('div', { cls: 's' }, '관리자 전용 팬 계정으로 보기'))),
    h('div', { cls: 'sec' }, '아티스트'),
    idols.map(i => h('div', { cls: 'item', onclick: pick(() => switchTo(i.id)) }, avatar(i, 40), h('div', { cls: 'mid' }, h('div', { cls: 't' }, i.name), h('div', { cls: 's' }, i.agency?.name || '개인 활동'))))));
  document.body.append(d);
}
/* ───────── 시연 모드: 역할 선택 ───────── */
const isDemo = () => { try { return sessionStorage.getItem('pulse_demo') === '1'; } catch (e) { return false; } };
const ROLE_NAME = { fan: '일반인', idol: '아티스트', admin: '관리자' };
async function chooseArtist() {
  let list = [];
  try { list = (await api('/demo/artists')).artists; } catch (e) { return toast(e.message); }
  const d = h('div', { cls: 'dim', onclick: e => e.target === d && d.remove() });
  d.append(h('div', { cls: 'sheet', style: 'padding:22px 0 16px;max-height:82vh;overflow-y:auto' },
    h('h3', { style: 'padding:0 20px' }, '어떤 아티스트로 볼까요?'),
    h('p', { style: 'padding:0 20px;margin-bottom:8px' }, '고른 아티스트 계정으로 메시지를 보내고 팬들의 답장을 확인해요.'),
    list.map(a => h('div', { cls: 'item' + (a.status === 'active' ? '' : ' off'), style: a.status === 'active' ? '' : 'opacity:.45;cursor:not-allowed', onclick: () => {
      if (a.status !== 'active') return toast('정지된 아티스트는 선택할 수 없어요');
      d.remove(); enterDemo('idol', a.id);
    } }, avatar(a, 46), h('div', { cls: 'mid' }, h('div', { cls: 't', style: 'font-weight:700;display:flex;gap:6px;align-items:center' }, a.name,
        a.demo && a.status === 'active' && h('span', { cls: 'tag blue' }, '자동 답장'), a.status !== 'active' && h('span', { cls: 'tag red' }, '정지')),
      h('div', { cls: 's' }, a.bio || `구독자 ${a.subscribers}명`)), h('div', { cls: 'r', style: 'font-size:20px' }, '›')))));
  document.body.append(d);
}
async function enterDemo(role, idolId) {
  if (role === 'idol' && !idolId) return chooseArtist();
  try {
    const r = await api('/auth/demo-as', { role, idol_id: idolId });
    setToken(r.token); localStorage.removeItem('admin_token');
    try { sessionStorage.setItem('pulse_demo', '1'); } catch (e) { /* 무시 */ }
    if (role === 'fan') {
      const j = (await api('/idols')).idols.find(i => i.name === '중순' && i.subscription);
      return j ? go('room', j.id) : go('chats');
    }
    S.adminTab = 'dash';
    go(role === 'idol' ? 'idol' : 'admin');
  } catch (e) { toast(e.message); }
}
function pickRole() { api('/logout', {}).catch(() => {}); setToken(''); localStorage.removeItem('admin_token'); go('demo-pick'); }
function demoPickScreen() {
  const card = (role, icon, color, title, desc, tag) => h('button', { cls: 'demo-card', onclick: () => enterDemo(role) },
    h('div', { cls: 'demo-ic', style: `background:${color}` }, icon),
    h('div', { cls: 'demo-tx' }, h('b', {}, title, tag && h('span', {}, tag)), h('p', {}, desc)),
    h('i', {}, '›'));
  return h('div', { cls: 'screen demo-pick' },
    h('div', { cls: 'demo-head' },
      h('img', { src: '/icon-192.png', alt: '', width: 64, height: 64, style: 'border-radius:18px' }),
      h('div', { cls: 'demo-badge' }, '시연 모드'),
      h('h2', {}, '어떤 화면으로 볼까요?'),
      h('p', {}, '팬 · 아티스트 · 관리자 화면을 모두 체험할 수 있어요')),
    h('div', { cls: 'demo-list' },
      card('fan', '팬', 'linear-gradient(135deg,#ffd84d,#ffb800)', '일반인 (팬)', '중순의 메시지를 받고 답장해요. 보내면 중순이 자동으로 답장해요. 정지된 방과 환불 내역도 볼 수 있어요.', '추천'),
      card('idol', '★', 'linear-gradient(135deg,#7c6cff,#ff6b9a)', '아티스트', '중순·은율·예찬 등 원하는 아티스트를 골라 팬들에게 메시지를 보내요. 정지까지 남은 시간과 팬들의 답장도 확인해요.'),
      card('admin', 'A', 'linear-gradient(135deg,#2b2d36,#111218)', '관리자', '잠수 감시 대시보드, 아티스트·소속사 정지와 환불, 정책 변경과 시간 이동 테스트를 해요.')),
    h('button', { cls: 'link', style: 'margin:8px auto 30px;display:block', onclick: () => { try { sessionStorage.removeItem('pulse_demo'); } catch (e) { /* 무시 */ } go('login'); } }, '실제 로그인 화면으로 가기'));
}

function adminBar() {
  if (isDemo() && S.me && !adminToken()) {
    document.body.style.setProperty('--bt', '34px');
    return h('div', { cls: 'admin-bar demo' }, h('span', {}, `시연 모드 · ${S.me.role === 'idol' ? S.me.name : ROLE_NAME[S.me.role] || ''} 화면`),
      S.me.role === 'idol' && h('button', { onclick: chooseArtist }, '다른 아티스트'), h('button', { onclick: pickRole }, '역할 바꾸기'));
  }
  if (!adminToken() || !S.me || S.me.role === 'admin') { document.body.style.setProperty('--bt', '0px'); return null; }
  document.body.style.setProperty('--bt', '34px');
  return h('div', { cls: 'admin-bar' }, h('span', {}, `관리자 모드 · ${S.me.name}`),
    h('button', { onclick: switchSheet }, '전환'), h('button', { onclick: backToAdmin }, '관리자로'));
}
function actText(i, now) {
  if (i.status !== 'active') return '정지된 계정';
  const a = i.activity;
  return a.chars_7d >= a.min_chars ? `최근 ${a.window_days}일 ${a.chars_7d}자 작성` : `최근 ${a.window_days}일 ${a.chars_7d}/${a.min_chars}자 · ${left(a.deadline - now)} 남음`;
}
function actColor(i, now) {
  const a = i.activity; if (!a) return '#ccc';
  if (a.chars_7d >= a.min_chars) return '#34c759';
  return a.deadline - now < 2 * 86400 ? '#ff3b30' : '#ff9f0a';
}
const actPct = i => i.activity ? Math.min(100, i.activity.chars_7d / i.activity.min_chars * 100) : 0;
async function logout() { if (await sheet('로그아웃', '로그아웃 할까요?', '로그아웃')) { api('/logout', {}).catch(() => {}); setToken(''); localStorage.removeItem('admin_token'); const d = isDemo(); S.view = d ? 'demo-pick' : 'chats'; render(); } }

/* ───────── 로그인 ───────── */
function heroArt() {
  return h('div', { style: 'position:relative;width:190px;height:190px' }, (() => {
    const s = document.createElement('div');
    s.innerHTML = `<svg viewBox="0 0 200 200" width="190" height="190">
      <defs><linearGradient id="g1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c9d9ff"/><stop offset="1" stop-color="#eef2ff"/></linearGradient></defs>
      <rect x="38" y="14" width="124" height="172" rx="62" fill="#f4f4f6"/>
      <rect x="50" y="26" width="100" height="148" rx="50" fill="url(#g1)"/>
      <rect x="64" y="62" width="62" height="30" rx="15" fill="#fff"/><circle cx="80" cy="77" r="3" fill="#b0b6c8"/><circle cx="95" cy="77" r="3" fill="#b0b6c8"/><circle cx="110" cy="77" r="3" fill="#b0b6c8"/>
      <rect x="74" y="104" width="64" height="28" rx="14" fill="#fee500"/><path d="M128 128l10 8-2-10z" fill="#fee500"/>
      <rect x="86" y="116" width="40" height="4" rx="2" fill="#3c1e1e" opacity=".55"/>
      <g transform="translate(140 128)"><circle r="26" fill="#ff5d8f"/><path d="M0 9-11-2a6.5 6.5 0 0 1 11-7 6.5 6.5 0 0 1 11 7z" fill="#fff"/></g>
      <circle cx="166" cy="70" r="4" fill="#ff9fbd"/><circle cx="176" cy="56" r="2.5" fill="#ffc2d4"/><circle cx="30" cy="60" r="5" fill="#ffe27a"/>
    </svg>`;
    return s.firstChild;
  })());
}
async function socialLogin(p) {
  const names = { kakao: '카카오', naver: '네이버', google: '구글' };
  if (S.policy?.providers?.[p]) { location.href = `/auth/${p}/start`; return; }
  if (!S.policy?.login_test) return toast(`${names[p]} 로그인은 준비 중이에요.`);
  if (!await sheet(`${names[p]} 로그인 키 미설정`, `config.json에 ${names[p]} 개발자 키를 넣으면 실제 ${names[p]} 로그인이 됩니다.\n지금은 테스트 계정으로 들어갈까요?`, '테스트로 계속')) return;
  const r = await api('/auth/demo', { provider: p }); setToken(r.token); go('chats');
}
function loginScreen() {
  // 배포 사이트(테스트 로그인 꺼짐)에서는 키가 설정된 소셜 로그인만 보여주고 '둘러보기'를 숨김
  const test = !!S.policy?.login_test;
  const show = p => test || !!S.policy?.providers?.[p];
  const socials = [
    show('kakao') && h('button', { cls: 'circle', title: '카카오로 시작', style: 'background:#FEE500', onclick: () => socialLogin('kakao') }, svg('kakao')),
    show('naver') && h('button', { cls: 'circle', title: '네이버로 시작', style: 'background:#03C75A', onclick: () => socialLogin('naver') }, svg('naver')),
    show('google') && h('button', { cls: 'circle', title: '구글로 시작', style: 'background:#fff;border:1px solid #e3e3e6', onclick: () => socialLogin('google') }, svg('google')),
  ].filter(Boolean);
  return h('div', { cls: 'screen' },
    h('div', { cls: 'login-top', style: 'position:relative' }, 'PULSE',
      test && h('button', { style: 'position:absolute;right:20px;background:none;border:0;color:#b0b0b5;font-size:14px;cursor:pointer;font-weight:500', onclick: async () => {
        try { const r = await api('/auth/browse', {}); setToken(r.token); go('chats'); } catch (e) { toast(e.message); }
      } }, '둘러보기')),
    h('div', { cls: 'hero' }, heroArt(),
      h('h2', {}, '지금 펄스에서', h('br'), '최애와 대화를 시작하세요!'),
      h('p', {}, '매일 도착하는 아티스트의 프라이빗 메시지')),
    h('div', { cls: 'social' },
      socials.length && h('div', { cls: 'tip' }, '3초만에 시작하기'),
      socials.length && h('div', { cls: 'circles' }, socials),
      h('button', { cls: socials.length ? 'email-btn' : 'btn', style: socials.length ? '' : 'max-width:290px', onclick: () => go('login-id') }, socials.length && svg('mail'), '아이디(이메일)로 로그인'),
      h('div', { cls: 'links' }, h('button', { onclick: () => go('signup') }, '회원가입'), h('span', {}, '|'),
        h('button', { onclick: () => sheet('문의하기', '서비스 문의는 운영팀 이메일로 보내주세요.', '닫기', null) }, '문의하기'))));
}
function idLoginScreen(signup) {
  const u = h('input', { cls: 'field', placeholder: signup ? '아이디 (한글/영문/숫자)' : '아이디 또는 이메일', autocomplete: 'username' });
  const nick = signup ? h('input', { cls: 'field', placeholder: '닉네임 (선택)' }) : null;
  const p = h('input', { cls: 'field', placeholder: '비밀번호 (4자 이상)', type: 'password' });
  const submit = async () => {
    try {
      const r = await api(signup ? '/signup' : '/login', { username: u.value, password: p.value, nickname: nick?.value });
      setToken(r.token); S.view = r.role === 'idol' ? 'idol' : r.role === 'admin' ? 'admin' : 'chats'; render();
    } catch (e) { toast(e.message); }
  };
  p.onkeydown = e => e.key === 'Enter' && submit();
  return h('div', { cls: 'screen' },
    h('div', { cls: 'top', style: 'padding-left:4px' }, h('button', { cls: 'ib', onclick: () => go('login') }, svg('back')), h('h1', { style: 'font-size:17px' }, signup ? '회원가입' : '로그인')),
    h('div', { style: 'padding:30px 28px' },
      h('div', { style: 'font-size:24px;font-weight:800;margin-bottom:30px;line-height:1.35' }, signup ? ['반가워요!', h('br'), '계정을 만들어 주세요'] : ['다시 만나서', h('br'), '반가워요']),
      u, nick, p,
      h('button', { cls: 'btn', style: 'margin-top:22px', onclick: submit }, signup ? '가입하기' : '로그인'),
      !signup && h('div', { style: 'font-size:12.5px;color:var(--sub);margin-top:18px;line-height:1.6' }, '아티스트·관리자 계정도 여기서 로그인합니다.')));
}

/* ───────── 팬: 채팅 목록 ───────── */
async function chatsTab(body) {
  const r = await api('/idols');
  const mine = r.idols.filter(i => i.subscription);
  if (!mine.length) return body.append(h('div', { cls: 'empty' }, '아직 구독한 아티스트가 없어요.', h('br'), h('br'), h('button', { cls: 'btn sm', onclick: () => go('find') }, '아티스트 찾아보기')));
  mine.sort((a, b) => roomPref('pin', b.id) - roomPref('pin', a.id) || (b.status === 'active') - (a.status === 'active') || (b.last_message?.created_at || 0) - (a.last_message?.created_at || 0));
  const favs = mine.filter(i => roomPref('fav', i.id));
  if (favs.length) {
    body.append(h('div', { cls: 'sec', style: 'padding-top:6px' }, '즐겨찾기'));
    body.append(h('div', { cls: 'fav-row' }, favs.map(i => h('div', { onclick: () => go('room', i.id) }, avatar(i, 52), h('span', {}, i.name)))));
    body.append(h('div', { cls: 'sec' }, '채팅'));
  }
  for (const i of mine) {
    const lm = i.last_message;
    const unread = lm && i.status === 'active' && +(localStorage.getItem('seen_' + i.id) || 0) < lm.id;
    const pv = i.status === 'banned' ? '운영정책에 따라 정지된 아티스트입니다.' : !i.subscribed ? '구독이 종료되었어요.' : lm ? lm.content : '아직 도착한 메시지가 없어요.';
    body.append(h('div', { cls: 'row-i', onclick: () => go('room', i.id) }, avatar(i, 52),
      h('div', { cls: 'mid' }, h('div', { cls: 'nm' }, i.name, roomPref('pin', i.id) && h('span', { cls: 'nm-ic', title: '상단 고정' }, mIcon('pin', true)),
        roomPref('mute', i.id) && h('span', { cls: 'nm-ic', title: '알림 꺼짐' }, mIcon('bellOff')), i.status === 'banned' && h('span', { cls: 'tag red' }, '정지')), h('div', { cls: 'pv' }, pv)),
      h('div', { cls: 'rt' }, lm ? shortDate(lm.created_at, r.now) : '', unread ? h('span', { cls: 'unread' }, 'N') : h('span', { style: 'height:19px' }))));
  }
}

/* ───────── 팬: 찾기 ───────── */
async function findTab(body) {
  const r = await api('/idols');
  body.append(h('div', { cls: 'sec' }, '아티스트'));
  body.append(h('div', { cls: 'grid' }, r.idols.filter(i => i.status === 'active').map(i => h('div', { cls: 'tile', onclick: () => go(i.subscription ? 'room' : 'profile', i.id) },
    h('div', { cls: 'ph', style: `background:${i.color}` }, i.name[0]), h('div', { cls: 't1' }, i.name),
    h('div', { cls: 't2' }, i.subscribed ? '구독 중' : (i.agency ? i.agency.name : '개인 활동'))))));
  const banned = r.idols.filter(i => i.status === 'banned');
  if (banned.length) {
    body.append(h('div', { cls: 'sec' }, '정지된 아티스트'));
    for (const i of banned) body.append(h('div', { cls: 'row-i', style: 'cursor:default' }, avatar(i, 44),
      h('div', { cls: 'mid' }, h('div', { cls: 'nm', style: 'font-size:14.5px' }, i.name, h('span', { cls: 'tag' }, i.agency ? i.agency.name : '개인')), h('div', { cls: 'pv', style: 'font-size:12.5px' }, i.ban_reason))));
  }
}

/* ───────── 팬: 프로필(구독 전) ───────── */
async function profileScreen() {
  const { idol: i } = await api('/idols/' + S.id);
  if (i.subscription) return go('room', i.id);
  const p = S.policy;
  return h('div', { cls: 'screen' },
    h('div', { cls: 'top', style: 'padding-left:4px' }, h('button', { cls: 'ib', onclick: () => go('find') }, svg('back')), h('h1')),
    h('div', { cls: 'profile' }, avatar(i, 112), h('div', { cls: 'nm' }, i.name), i.bio && h('div', { style: 'margin-top:6px;font-size:14.5px' }, i.bio), h('div', { style: 'color:var(--sub);margin-top:4px;font-size:13px' }, i.agency ? i.agency.name : '개인 활동'),
      h('div', { cls: 'stats' },
        h('div', {}, h('b', {}, i.subscribers.toLocaleString()), h('span', {}, '구독자')),
        h('div', {}, h('b', {}, i.activity ? `${i.activity.chars_7d}자` : '-'), h('span', {}, `최근 ${p.window_days}일 작성`)),
        h('div', {}, h('b', {}, won(i.price)), h('span', {}, `${p.sub_days}일 이용권`))),
      h('div', { cls: 'note' }, h('b', { style: 'color:var(--text)' }, '활동 보장'), h('br'),
        `아티스트가 ${p.window_days}일 동안 ${p.min_chars}자 이상 메시지를 보내지 않으면 구독료를 전액 환불해 드립니다. 해당 아티스트는 영구 정지되며, 소속사가 있으면 소속사 전체가 함께 정지됩니다.`),
      h('div', { cls: 'note' }, h('b', { style: 'color:var(--text)' }, '이용 안내'), h('br'),
        '아티스트 메시지 1개당 답장 3번 · 답장 글자 수는 구독 기간이 길어질수록 늘어나요 · 아티스트가 내 닉네임을 불러줘요')),
    h('div', { cls: 'bottom-cta' }, h('button', { cls: 'btn', disabled: i.status !== 'active', onclick: async () => {
      if (!await sheet(`${i.name} 구독`, `${won(i.price)} · ${p.sub_days}일 이용\n테스트 환경이라 실제 결제는 되지 않아요.`, '결제하기')) return;
      try {
        await api(`/idols/${i.id}/subscribe`, {});
        const nick = await ask(`${i.name}에게 불릴 닉네임`, '닉네임 (1~10자)', S.me?.name || '');
        if (nick) await api(`/idols/${i.id}/nickname`, { nickname: nick }).catch(e => toast(e.message));
        go('room', i.id);
      } catch (e) { toast(e.message); }
    } }, i.status === 'active' ? `${won(i.price)}에 구독하기` : '구독할 수 없는 아티스트')));
}

/* ───────── 공용: 메시지 렌더 (메신저 스타일) ───────── */
/* 길게 누르기(모바일) / 우클릭(PC) → 수정·삭제·복사 */
function onLongPress(el, fn) {
  let timer = null, sx = 0, sy = 0;
  const cancel = () => { clearTimeout(timer); timer = null; el.classList.remove('pressing'); };
  el.addEventListener('pointerdown', e => {
    if (e.button === 2) return;
    sx = e.clientX; sy = e.clientY; el.classList.add('pressing');
    timer = setTimeout(() => { cancel(); if (navigator.vibrate) navigator.vibrate(15); fn(); }, 480);
  });
  el.addEventListener('pointermove', e => { if (timer && Math.hypot(e.clientX - sx, e.clientY - sy) > 8) cancel(); });
  ['pointerup', 'pointerleave', 'pointercancel'].forEach(ev => el.addEventListener(ev, cancel));
  el.addEventListener('contextmenu', e => { e.preventDefault(); cancel(); fn(); });
}
function messageMenu(x, { maxLen, reload }) {
  const items = [];
  if (x.kind === 'text') items.push(['복사', async () => { try { await navigator.clipboard.writeText(x.content); toast('복사했어요'); } catch (e) { toast('복사할 수 없어요'); } }]);
  if (x.kind === 'text') items.push(['수정', async () => {
    const ta = h('textarea', { cls: 'inp', rows: 3, style: 'resize:none;font-size:15px;margin-bottom:6px' });
    ta.value = x.content;
    const cnt = h('div', { style: 'font-size:12px;color:var(--sub);text-align:right;margin-bottom:10px' }, `${ta.value.length}/${maxLen()}`);
    ta.oninput = () => { cnt.textContent = `${ta.value.length}/${maxLen()}`; };
    if (!await sheet('메시지 수정', '', '수정', '취소', h('div', {}, ta, cnt))) return;
    try { await api(`/messages/${x.id}/edit`, { content: ta.value }); toast('수정했어요'); reload(); } catch (e) { toast(e.message); }
  }]);
  items.push(['삭제', async () => {
    if (!await sheet('메시지 삭제', '삭제하면 상대방 화면에서도 "삭제된 메시지입니다"로 표시돼요.', '삭제')) return;
    try { await api(`/messages/${x.id}/delete`, {}); toast('삭제했어요'); reload(); } catch (e) { toast(e.message); }
  }, true]);
  const d = h('div', { cls: 'dim', onclick: e => e.target === d && d.remove() }, h('div', { cls: 'sheet', style: 'padding:10px 0 18px' },
    h('div', { style: 'margin:6px 20px 10px;padding:10px 12px;background:var(--soft);border-radius:12px;font-size:13.5px;color:#555;max-height:72px;overflow:hidden;white-space:pre-wrap' }, x.kind === 'emoticon' ? '(이모티콘)' : x.content),
    items.map(([t, f, danger]) => h('div', { cls: 'item', onclick: () => { d.remove(); f(); } }, h('div', { cls: 't', style: danger ? 'color:var(--red)' : '' }, t)))));
  document.body.append(d);
}

function botIcon() {
  const s = document.createElement('span'); s.style.display = 'contents';
  s.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="8" width="14" height="11" rx="3"/><path d="M12 4v4M9.5 13h.01M14.5 13h.01M10 16h4"/></svg>';
  return s;
}
function renderMessages(list, { mineSender, otherName, otherAvatar, fanNames, onAction, query }) {
  const out = [];
  let lastDay = '', lastKey = '', lastMin = -1;
  for (const x of list) {
    const dl = dayLabel(x.created_at);
    if (dl !== lastDay) { out.push(h('div', { cls: 'day' }, h('span', {}, dl))); lastDay = dl; lastKey = ''; }
    if (x.sender === 'system') {
      out.push(h('div', { cls: 'm first bot' }, h('div', { cls: 'av bot-av', style: 'width:40px;height:40px' }, botIcon()),
        h('div', {}, h('div', { cls: 'who' }, '시스템 봇'), h('div', { cls: 'ln' }, h('div', { cls: 'b bot-b' }, x.content), h('span', { cls: 'tm' }, clock(x.created_at))))));
      lastKey = 'system'; continue;
    }
    const me = x.sender === mineSender;
    const key = x.sender + ':' + (x.user_id || '');
    const min = Math.floor(x.created_at / 60);
    const first = key !== lastKey || min !== lastMin;
    lastKey = key; lastMin = min;
    const content = x.kind === 'deleted' ? h('div', { cls: 'b del' }, '삭제된 메시지입니다')
      : x.kind === 'emoticon' ? h('div', { cls: 'b e' }, h('img', { cls: 'emo', src: x.emoticon, alt: '이모티콘' })) : h('div', { cls: 'b' }, highlightText(x.content, query));
    if (me && onAction && x.kind !== 'deleted') onLongPress(content, () => onAction(x));
    const line = h('div', { cls: 'ln' }, content, h('span', { cls: 'tm' }, x.edited ? h('span', { style: 'display:block' }, '수정됨') : null, clock(x.created_at)));
    if (me) { out.push(h('div', { cls: 'm me' + (first ? ' first' : '') }, line)); continue; }
    const name = fanNames ? (x.fan_name || '팬') : otherName;
    const av = fanNames ? avatar({ name, color: '#9fb3c8', avatar: x.fan_avatar }, 40) : otherAvatar();
    out.push(h('div', { cls: 'm' + (first ? ' first' : '') }, first ? av : h('div', { cls: 'gap' }), h('div', {}, first && h('div', { cls: 'who' }, name), line)));
  }
  return out;
}

/* 공용: 입력창 + 이모티콘 패널 */
function composer({ maxLen, onSend, metaLeft, extraChips }) {
  const ta = h('textarea', { rows: 1, placeholder: '메시지 입력' });
  const sendB = h('button', { cls: 'sendb', disabled: true }, '전송');
  const meta = h('div', { cls: 'c-meta' }, h('span', {}, metaLeft || ''), h('span', {}, `0/${maxLen()}`));
  const panel = h('div', { cls: 'emo-panel', style: 'display:none' });
  const emoBtn = h('button', { cls: 'ib', title: '이모티콘' }, svg('smile'));
  const sync = () => {
    ta.style.height = 'auto'; ta.style.height = Math.min(110, ta.scrollHeight) + 'px';
    const n = ta.value.length, m = maxLen();
    meta.lastChild.textContent = `${n}/${m}`; meta.lastChild.style.color = n > m ? 'var(--red)' : '';
    sendB.disabled = !ta.value.trim() || n > m;
  };
  ta.oninput = sync;
  const send = async () => { const v = ta.value.trim(); if (!v || v.length > maxLen()) return; if (await onSend({ content: v })) { ta.value = ''; sync(); } };
  sendB.onclick = send;
  ta.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } };
  const loadEmo = async () => {
    const r = await api('/emoticons');
    panel.replaceChildren(h('div', { cls: 'e add', onclick: () => { S.back = { view: S.view, id: S.id }; go('studio'); } }, h('b', {}, '+'), '만들기'),
      ...r.emoticons.map(e => h('div', { cls: 'e', title: e.name, onclick: async () => { if (await onSend({ emoticon_id: e.id })) panel.style.display = 'none', emoBtn.classList.remove('on'); } }, h('img', { src: e.url, alt: e.name }))));
  };
  emoBtn.onclick = () => {
    const open = panel.style.display === 'none';
    panel.style.display = open ? 'grid' : 'none'; emoBtn.classList.toggle('on', open);
    if (open) { loadEmo(); setTimeout(() => window.scrollTo(0, document.body.scrollHeight)); }
  };
  const insert = txt => { const s = ta.selectionStart ?? ta.value.length; ta.value = ta.value.slice(0, s) + txt + ta.value.slice(s); ta.focus(); sync(); };
  return {
    el: h('div', { cls: 'dock' }, meta, extraChips ? h('div', { style: 'display:flex;gap:6px;padding:6px 12px 0' }, extraChips(insert)) : null,
      h('div', { cls: 'composer' }, emoBtn, ta, sendB), panel),
    setMeta: t => { meta.firstChild.textContent = t; sync(); },
    setLocked: text => {
      ta.disabled = !!text; emoBtn.disabled = !!text;
      ta.placeholder = text || '메시지 입력';
      if (text) { ta.value = ''; panel.style.display = 'none'; sendB.disabled = true; meta.firstChild.textContent = '🚫 채팅 제한 중'; meta.firstChild.style.color = 'var(--red)'; }
      else meta.firstChild.style.color = '';
    },
  };
}

/* ───────── 메신저식 드롭다운 메뉴 ───────── */
const MI = {
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>',
  drawer: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M10 14h4"/>',
  user: '<circle cx="12" cy="8.5" r="3.8"/><path d="M5 20c1.1-3.4 3.8-5 7-5s5.9 1.6 7 5"/>',
  tag: '<path d="M4 12V5a1 1 0 0 1 1-1h7l8 8-8 8z"/><circle cx="8.5" cy="8.5" r="1.2"/>',
  smile: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 14c.9 1.3 2.1 2 3.5 2s2.6-.7 3.5-2M9.2 10h.01M14.8 10h.01"/>',
  doc: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
  out: '<path d="M14 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 16l-4-4 4-4M6 12h10"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
  bellOff: '<path d="M6 16V11a6 6 0 0 1 9.5-4.9M18 11v5l1.5 2H8"/><path d="M10 20a2 2 0 0 0 4 0M4 4l16 16"/>',
  star: '<path d="m12 4 2.4 5 5.4.6-4 3.7 1.1 5.4L12 16l-4.9 2.7 1.1-5.4-4-3.7 5.4-.6z"/>',
  pin: '<path d="M9 4h6l-1 5 3 3v2H7v-2l3-3zM12 14v6"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  img: '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="m20 16-5-5-8 8"/>',
};
const mIcon = (n, filled) => { const s = document.createElement('span'); s.className = 'mi'; s.innerHTML = `<svg viewBox="0 0 24 24" fill="${filled ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${MI[n]}</svg>`; return s; };
function dropMenu(anchor, groups, footer = []) {
  document.querySelector('.dd-wrap')?.remove();
  const close = () => wrap.remove();
  const r = anchor.getBoundingClientRect();
  const box = h('div', { cls: 'dd', style: `top:${r.bottom + 4}px;right:${Math.max(8, window.innerWidth - r.right)}px` },
    groups.filter(g => g.length).map((g, gi) => h('div', { cls: 'dd-g' + (gi ? ' sep' : '') }, g.map(it => h('button', { cls: 'dd-i' + (it.danger ? ' danger' : ''), onclick: () => { close(); it.onClick(); } },
      mIcon(it.icon), h('span', { cls: 'dd-t' }, it.label), it.arrow && h('span', { cls: 'dd-arrow' }, '›'), it.check != null && h('span', { cls: 'dd-check' }, it.check ? '✓' : ''))))),
    footer.length && h('div', { cls: 'dd-foot' }, footer.map(f => h('button', { title: f.title, cls: f.on ? 'on' : '', onclick: () => { close(); f.onClick(); } }, mIcon(f.icon, f.on)))));
  const wrap = h('div', { cls: 'dd-wrap', onclick: e => e.target === wrap && close() }, box);
  document.body.append(wrap);
}
/* 채팅방별 개인 설정(이 기기에만 저장): 알림 끄기 / 즐겨찾기 / 상단 고정 */
const roomPref = (k, id) => { try { return localStorage.getItem(`${k}_${id}`) === '1'; } catch (e) { return false; } };
const toggleRoomPref = (k, id) => { const v = !roomPref(k, id); try { v ? localStorage.setItem(`${k}_${id}`, '1') : localStorage.removeItem(`${k}_${id}`); } catch (e) { /* 무시 */ } return v; };

/* 채팅방 서랍: 이모티콘 · 링크 모아보기 */
function openDrawer(title, list) {
  const emos = list.filter(x => x.kind === 'emoticon');
  const links = list.filter(x => x.kind === 'text').flatMap(x => (x.content.match(/https?:\/\/[^\s]+/g) || []).map(u => ({ u, x })));
  const body = h('div', { cls: 'drawer-body' });
  let tab = 'emo';
  const tabs = h('div', { cls: 'drawer-tabs' });
  const draw = () => {
    tabs.replaceChildren(...[['emo', `이모티콘 ${emos.length}`], ['link', `링크 ${links.length}`]].map(([k, t]) => h('button', { cls: tab === k ? 'on' : '', onclick: () => { tab = k; draw(); } }, t)));
    if (tab === 'emo') body.replaceChildren(emos.length ? h('div', { cls: 'drawer-grid' }, emos.slice().reverse().map(x => h('div', {}, h('img', { src: x.emoticon, alt: '' }), h('span', {}, fullDate(x.created_at)))))
      : h('div', { cls: 'empty' }, '주고받은 이모티콘이 없어요.'));
    else body.replaceChildren(links.length ? links.slice().reverse().map(({ u, x }) => h('a', { cls: 'drawer-link', href: u, target: '_blank', rel: 'noopener' }, mIcon('link'), h('div', {}, h('b', {}, u), h('span', {}, fullDate(x.created_at)))))
      : h('div', { cls: 'empty' }, '주고받은 링크가 없어요.'));
  };
  draw();
  const d = h('div', { cls: 'drawer' }, h('div', { cls: 'top', style: 'padding-left:4px' }, h('button', { cls: 'ib', onclick: () => d.remove() }, svg('back')), h('h1', { style: 'font-size:17px' }, '채팅방 서랍'), h('span', { style: 'font-size:13px;color:var(--sub);margin-right:12px' }, title)), tabs, body);
  document.body.append(d);
}
function exportChat(title, list, nameOf) {
  const lines = [`${title} 대화 내보내기 · ${new Date().toLocaleString('ko-KR')}`, ''];
  let day = '';
  for (const x of list) {
    const dl = dayLabel(x.created_at);
    if (dl !== day) { lines.push('', `--- ${dl} ---`); day = dl; }
    const body = x.kind === 'emoticon' ? '(이모티콘)' : x.kind === 'deleted' ? '(삭제된 메시지)' : x.content;
    lines.push(`[${clock(x.created_at)}] ${nameOf(x)}: ${body}`);
  }
  const a = h('a', { href: URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' })), download: `${title}_대화.txt` });
  document.body.append(a); a.click(); a.remove();
  toast('대화 내용을 파일로 저장했어요');
}
function highlightText(text, q) {
  if (!q) return text;
  const out = []; const low = text.toLowerCase(), ql = q.toLowerCase();
  let i = 0, k;
  while ((k = low.indexOf(ql, i)) !== -1) { out.push(text.slice(i, k), h('mark', {}, text.slice(k, k + q.length))); i = k + q.length; }
  out.push(text.slice(i));
  return out;
}
function searchBar(onChange, onClose) {
  const inp = h('input', { placeholder: '대화 내용 검색' });
  const cnt = h('span', { cls: 'sb-cnt' });
  inp.oninput = () => onChange(inp.value.trim(), n => { cnt.textContent = inp.value.trim() ? `${n}건` : ''; });
  const bar = h('div', { cls: 'search-bar' }, mIcon('search'), inp, cnt, h('button', { onclick: () => { bar.remove(); onClose(); } }, '닫기'));
  setTimeout(() => inp.focus());
  return bar;
}

function artistSheet(i) {
  const d = h('div', { cls: 'dim', onclick: e => e.target === d && d.remove() }, h('div', { cls: 'sheet', style: 'text-align:center;padding-top:30px' },
    h('div', { style: 'display:flex;justify-content:center' }, avatar(i, 96)),
    h('h3', { style: 'margin:14px 0 4px' }, i.name), i.bio && h('p', { style: 'margin:0 0 6px' }, i.bio),
    h('div', { style: 'font-size:13px;color:var(--sub);margin-bottom:18px' }, `${i.agency ? i.agency.name : '개인 활동'} · 구독자 ${i.subscribers}명`),
    h('button', { cls: 'btn line', onclick: () => d.remove() }, '닫기')));
  document.body.append(d);
}

/* ───────── 팬: 채팅방 ───────── */
async function roomScreen() {
  const r0 = await api('/idols/' + S.id), i = r0.idol;
  if (!i.subscription) return go('profile', i.id);
  let room = null, idolNow = i;
  const st = h('div', { cls: 'st' });
  const barI = h('i');
  const stripTxt = h('span');
  const strip = h('div', { cls: 'room-strip' }, stripTxt, h('div', { cls: 'bar' }, barI));
  const head = (idol, now) => {
    idolNow = idol;
    stripTxt.textContent = actText(idol, now);
    barI.style.width = actPct(idol) + '%'; barI.style.background = actColor(idol, now);
    st.textContent = room ? `구독 ${room.day_count}일째 · ${room.nickname}` : '';
  };
  const scr = h('div', { cls: 'screen room' },
    h('div', { cls: 'top' }, h('button', { cls: 'ib', onclick: () => go('chats') }, svg('back')),
      h('div', { cls: 'rt-title' }, h('div', { cls: 'nm' }, i.name, h('span', { style: 'font-size:13px;color:#4a5b6c;font-weight:500' }, i.subscribers)), st),
      h('button', { cls: 'ib', onclick: e => roomMenu(e.currentTarget) }, svg('menu'))),
    strip);
  let lastMsgs = [], query = '', onCount = null;
  function roomMenu(anchor) {
    const sub = idolNow.subscribed;
    dropMenu(anchor, [
      [{ icon: 'search', label: '대화 검색', onClick: () => {
          scr.querySelector('.search-bar')?.remove();
          strip.after(searchBar((q, cb) => { query = q; onCount = cb; load(true); }, () => { query = ''; onCount = null; load(true); }));
        } },
       { icon: 'drawer', label: '채팅방 서랍', arrow: true, onClick: () => openDrawer(i.name, lastMsgs) }],
      [{ icon: 'user', label: '아티스트 프로필', onClick: () => artistSheet(idolNow) },
       ...(sub ? [{ icon: 'tag', label: '내 닉네임 변경', onClick: async () => {
          const n = await ask(`${i.name}에게 불릴 닉네임`, '1~10자', room?.nickname || '');
          if (n) { try { await api(`/idols/${i.id}/nickname`, { nickname: n }); toast('닉네임이 바뀌었어요'); load(true); } catch (e) { toast(e.message); } }
        } }] : []),
       { icon: 'smile', label: '이모티콘 만들기', onClick: () => { S.back = { view: 'room', id: i.id }; go('studio'); } }],
      [{ icon: 'doc', label: '대화 내용 내보내기', arrow: true, onClick: () => exportChat(i.name, lastMsgs, x => x.sender === 'fan' ? (room?.nickname || '나') : i.name) }],
      sub ? [{ icon: 'out', label: '구독 해지', danger: true, onClick: async () => {
          if (await sheet('구독 해지', '해지 후에는 새 메시지를 받을 수 없어요.\n일반 해지는 환불되지 않습니다.', '해지하기')) { await api(`/idols/${i.id}/unsubscribe`, {}); toast('해지되었어요'); go('room', i.id); }
        } }] : [],
    ], [
      { icon: roomPref('mute', i.id) ? 'bellOff' : 'bell', title: '알림 끄기/켜기', on: roomPref('mute', i.id), onClick: () => toast(toggleRoomPref('mute', i.id) ? '이 채팅방 알림을 껐어요' : '알림을 켰어요') },
      { icon: 'star', title: '즐겨찾기', on: roomPref('fav', i.id), onClick: () => toast(toggleRoomPref('fav', i.id) ? '즐겨찾기에 추가했어요' : '즐겨찾기에서 뺐어요') },
      { icon: 'pin', title: '채팅방 상단 고정', on: roomPref('pin', i.id), onClick: () => toast(toggleRoomPref('pin', i.id) ? '채팅 목록 맨 위에 고정했어요' : '고정을 해제했어요') },
      { icon: 'gear', title: '설정', onClick: () => go('settings') },
    ]);
  }
  head(i, r0.now);
  const msgs = h('div', { cls: 'msgs' });
  scr.append(msgs);
  let sig = '';
  let comp = null;
  async function load(force) {
    let m;
    try { m = await api(`/idols/${i.id}/messages`); } catch (e) { stopPoll(); return toast(e.message); }
    room = m.room; head(m.idol, m.now);
    if (comp) {
      if (room.muted_until) comp.setLocked(`욕설 사용으로 ${clock(room.muted_until)}까지 채팅이 제한됐어요`);
      else { comp.setLocked(null); comp.setMeta(room.replies_left > 0 ? `답장 ${room.replies_left}/${room.replies_per_msg}회 남음` : '아티스트의 다음 메시지를 기다려 주세요'); }
    }
    lastMsgs = m.messages;
    const nsig = m.messages.map(x => x.id + x.kind + (x.edited ? 'e' : '') + x.content.length).join(',') + m.idol.status + room.nickname + '|' + query;
    if (nsig === sig && !force) return;
    sig = nsig;
    const atBottom = window.innerHeight + window.scrollY >= document.body.scrollHeight - 120;
    const sub = m.idol.subscription;
    const out = [h('div', { cls: 'sys' }, h('span', {}, `${m.idol.name}님의 메시지를 구독했어요.`, h('br'), `${S.policy.window_days}일간 ${S.policy.min_chars}자 미만 활동 시 구독료 전액 환불`))];
    const shown = query ? m.messages.filter(x => x.kind === 'text' && x.content.toLowerCase().includes(query.toLowerCase())) : m.messages;
    if (onCount) onCount(shown.length);
    if (query && !shown.length) out.push(h('div', { cls: 'sys' }, h('span', {}, `'${query}' 검색 결과가 없어요.`)));
    out.push(...renderMessages(shown, { query, mineSender: 'fan', otherName: m.idol.name, otherAvatar: () => avatar(m.idol, 40),
      onAction: m.idol.status === 'active' ? x => messageMenu(x, { maxLen: () => room?.reply_limit || 20, reload: () => load(true) }) : null }));
    if (m.idol.status === 'banned') out.push(h('div', { cls: 'sys' }, h('span', {}, '운영정책에 따라 영구 정지된 아티스트입니다.', h('br'), m.idol.ban_reason,
      sub?.status === 'refunded' ? [h('br'), h('b', {}, `구독료 ${won(sub.amount)}이 환불되었어요.`)] : null)));
    msgs.replaceChildren(...out);
    const lastIdol = [...m.messages].reverse().find(x => x.sender === 'idol');
    if (lastIdol) localStorage.setItem('seen_' + i.id, lastIdol.id);
    if ((atBottom || force) && !query) requestAnimationFrame(() => window.scrollTo(0, document.body.scrollHeight));
  }
  if (i.subscribed) {
    comp = composer({
      maxLen: () => room?.reply_limit || 20,
      onSend: async body => {
        try {
          const r = await api(`/idols/${i.id}/reply`, body);
          if (r.muted) toast(`욕설 ${r.profanity}회 사용으로 5시간 동안 채팅이 제한돼요`);
          else if (r.profanity) toast(`[시스템] 욕설을 ${r.profanity}회 사용했습니다`);
          await load(true); return true;
        } catch (e) { toast(e.message); return false; }
      },
    });
    scr.append(comp.el);
  } else scr.append(h('div', { cls: 'locked dock' }, i.status === 'banned' ? '정지된 아티스트에게는 메시지를 보낼 수 없어요.' : '구독이 종료되어 메시지를 보낼 수 없어요.'));
  setTimeout(async () => { await load(true); S.timer = setInterval(load, 3000); });
  return scr;
}

/* ───────── 이모티콘 스튜디오 ───────── */
async function studioScreen() {
  const SIZE = 360;
  const cv = h('canvas', { width: SIZE, height: SIZE });
  const ctx = cv.getContext('2d');
  ctx.lineCap = ctx.lineJoin = 'round';
  const st = { tool: 'pen', color: '#191919', size: 10, hist: [] };
  const snap = () => { st.hist.push(ctx.getImageData(0, 0, SIZE, SIZE)); if (st.hist.length > 30) st.hist.shift(); };
  const pos = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * SIZE / r.width, (e.clientY - r.top) * SIZE / r.height]; };
  let drawing = false, last = null;
  cv.onpointerdown = async e => {
    const [x, y] = pos(e);
    if (st.tool === 'text') {
      const t = await ask('글자 넣기', '예) 사랑해, 고마워');
      if (!t) return;
      snap();
      const fs = Math.max(24, st.size * 4);
      ctx.font = `900 ${fs}px Pretendard, sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.lineWidth = fs / 6; ctx.strokeStyle = '#fff'; ctx.strokeText(t, x, y);
      ctx.fillStyle = st.color; ctx.fillText(t, x, y);
      return;
    }
    if (st.tool === 'stamp') {
      snap();
      const r = Math.max(14, st.size * 3);
      ctx.fillStyle = st.color; ctx.beginPath();
      ctx.moveTo(x, y + r * .9);
      ctx.bezierCurveTo(x - r * 1.6, y - r * .1, x - r * .7, y - r * 1.3, x, y - r * .45);
      ctx.bezierCurveTo(x + r * .7, y - r * 1.3, x + r * 1.6, y - r * .1, x, y + r * .9);
      ctx.fill();
      return;
    }
    snap(); drawing = true; last = [x, y]; cv.setPointerCapture(e.pointerId);
    ctx.globalCompositeOperation = st.tool === 'eraser' ? 'destination-out' : 'source-over';
    ctx.beginPath(); ctx.arc(x, y, st.size / 2, 0, Math.PI * 2); ctx.fillStyle = st.color; ctx.fill();
  };
  cv.onpointermove = e => {
    if (!drawing) return;
    const [x, y] = pos(e);
    ctx.strokeStyle = st.color; ctx.lineWidth = st.size;
    ctx.beginPath(); ctx.moveTo(...last); ctx.lineTo(x, y); ctx.stroke(); last = [x, y];
  };
  cv.onpointerup = cv.onpointercancel = () => { drawing = false; ctx.globalCompositeOperation = 'source-over'; };

  const toolBtns = {};
  const toolDef = [['pen', '✎', '펜'], ['eraser', '⌫', '지우개'], ['text', 'T', '글자'], ['stamp', '♥', '하트']];
  const tools = h('div', { cls: 'tools' }, toolDef.map(([k, ic, t]) => toolBtns[k] = h('button', { cls: 'tool' + (k === st.tool ? ' on' : ''), onclick: () => {
    st.tool = k; Object.entries(toolBtns).forEach(([kk, b]) => b.classList.toggle('on', kk === k));
  } }, h('i', {}, ic), t)));
  const file = h('input', { type: 'file', accept: 'image/*', style: 'display:none', onchange: () => {
    const f = file.files[0]; if (!f) return;
    const img = new Image();
    img.onload = () => {
      snap();
      const s = Math.max(SIZE / img.width, SIZE / img.height);
      ctx.drawImage(img, (SIZE - img.width * s) / 2, (SIZE - img.height * s) / 2, img.width * s, img.height * s);
      URL.revokeObjectURL(img.src);
    };
    img.src = URL.createObjectURL(f); file.value = '';
  } });
  const actions = h('div', { cls: 'tools' },
    h('button', { cls: 'tool', onclick: () => file.click() }, h('i', {}, '▣'), '사진'),
    h('button', { cls: 'tool', onclick: () => { const d = st.hist.pop(); if (d) ctx.putImageData(d, 0, 0); } }, h('i', {}, '↶'), '되돌리기'),
    h('button', { cls: 'tool', onclick: () => { snap(); ctx.clearRect(0, 0, SIZE, SIZE); } }, h('i', {}, '○'), '비우기'), file);
  const colors = ['#191919', '#ffffff', '#ff3b30', '#ff8fb1', '#ff9f0a', '#fee500', '#34c759', '#4d8dff', '#5b5bf0', '#8e5a3c'];
  const sws = colors.map(c => h('div', { cls: 'sw' + (c === st.color ? ' on' : ''), style: `background:${c}`, onclick: e => { st.color = c; sws.forEach(s => s.classList.remove('on')); e.target.classList.add('on'); } }));
  const size = h('input', { type: 'range', min: 2, max: 40, value: st.size, style: 'width:100%', oninput: e => st.size = +e.target.value });
  const mine = h('div', { cls: 'mine-emo' });
  const loadMine = async () => {
    const r = await api('/emoticons');
    mine.replaceChildren(...(r.emoticons.length ? r.emoticons.map(e => h('div', {}, h('img', { src: e.url, alt: e.name, title: e.name }),
      h('button', { onclick: async () => { if (await sheet('이모티콘 삭제', `'${e.name}'을 삭제할까요?`, '삭제')) { await api(`/emoticons/${e.id}/delete`, {}); loadMine(); } } }, '×')))
      : [h('div', { style: 'grid-column:1/-1;aspect-ratio:auto;background:none;color:var(--sub);font-size:13px;padding:10px 0' }, '아직 만든 이모티콘이 없어요.')]));
  };
  const backTo = S.back;
  const save = async () => {
    const blank = !ctx.getImageData(0, 0, SIZE, SIZE).data.some((v, k) => k % 4 === 3 && v);
    if (blank) return toast('먼저 그림을 그려 주세요');
    const name = await ask('이모티콘 이름', '예) 하트 뿅', '');
    if (name === null) return;
    // 업로드 크기 줄이기 위해 240px로 축소 저장
    const out = h('canvas', { width: 240, height: 240 });
    out.getContext('2d').drawImage(cv, 0, 0, 240, 240);
    try { await api('/emoticons', { name, image: out.toDataURL('image/png') }); toast('이모티콘을 만들었어요!'); ctx.clearRect(0, 0, SIZE, SIZE); st.hist = []; loadMine(); }
    catch (e) { toast(e.message); }
  };
  loadMine();
  return h('div', { cls: 'screen' },
    h('div', { cls: 'top', style: 'padding-left:4px' }, h('button', { cls: 'ib', onclick: () => { S.back = null; backTo ? go(backTo.view, backTo.id) : go(S.me.role === 'idol' ? 'idol' : 'me'); } }, svg('back')),
      h('h1', { style: 'font-size:17px' }, '이모티콘 만들기'), h('button', { cls: 'btn sm yellow', style: 'margin-right:8px', onclick: save }, '저장')),
    h('div', { cls: 'studio' }, h('div', { cls: 'canvas-wrap' }, cv), tools, actions,
      h('div', { cls: 'colors' }, sws), h('div', { style: 'display:flex;align-items:center;gap:10px;font-size:12.5px;color:var(--sub)' }, '굵기', size),
      h('div', { cls: 'sec', style: 'padding:22px 0 4px' }, '내 이모티콘'), mine));
}

/* ───────── 팬: 마이 ───────── */
async function meTab(body) {
  const r = await api('/me');
  if (r.unread) api('/notifications/read', {});
  const active = r.subscriptions.filter(s => s.status === 'active');
  const prov = { kakao: '카카오', naver: '네이버', google: '구글', local: '아이디' }[r.provider];
  body.append(h('div', { cls: 'me-head', style: 'cursor:pointer', onclick: () => go('settings') }, avatar({ name: r.name, avatar: r.avatar }, 60),
    h('div', { style: 'flex:1;min-width:0' }, h('div', { cls: 'nm' }, r.name), r.bio && h('div', { style: 'font-size:13.5px;margin-top:3px' }, r.bio),
      h('div', { style: 'color:var(--sub);font-size:12.5px;margin-top:3px' }, `${prov} 로그인 · 구독 중 ${active.length}명`)),
    h('button', { cls: 'btn sm line', style: 'height:34px;font-size:13px' }, '프로필 편집')));
  body.append(h('div', { cls: 'money' }, h('div', {}, h('span', {}, '이용 중 구독료'), h('b', {}, won(active.reduce((s, x) => s + x.amount, 0)))),
    h('div', {}, h('span', {}, '받은 환불'), h('b', { style: 'color:var(--accent)' }, won(r.refund_total)))));
  body.append(h('div', { cls: 'item', onclick: () => { S.back = { view: 'me' }; go('studio'); } }, h('div', { cls: 'mid' }, h('div', { cls: 't' }, '이모티콘 만들기'), h('div', { cls: 's' }, '직접 그리고 꾸며서 채팅에 보내요')), h('div', { cls: 'r' }, '›')));
  body.append(h('div', { cls: 'divider' }), h('div', { cls: 'sec' }, '알림'));
  if (!r.notifications.length) body.append(h('div', { cls: 'item', style: 'cursor:default' }, h('div', { cls: 's' }, '새 알림이 없어요.')));
  for (const n of r.notifications.slice(0, 10)) body.append(h('div', { cls: 'item', style: 'cursor:default' },
    h('div', { cls: 'mid' }, h('div', { cls: 't', style: n.read ? '' : 'font-weight:700' }, n.text), h('div', { cls: 's' }, shortDate(n.created_at, r.now)))));
  if (r.refunds.length) {
    body.append(h('div', { cls: 'divider' }), h('div', { cls: 'sec' }, '환불 내역'));
    for (const x of r.refunds) body.append(h('div', { cls: 'item', style: 'cursor:default' },
      h('div', { cls: 'mid' }, h('div', { cls: 't' }, x.idol_name), h('div', { cls: 's' }, x.reason)), h('div', { cls: 'r', style: 'color:var(--accent);font-weight:700' }, '+' + won(x.amount))));
  }
  const label = { active: '이용 중', refunded: '환불 완료', cancelled: '해지', expired: '만료' };
  body.append(h('div', { cls: 'divider' }), h('div', { cls: 'sec' }, '구독 내역'));
  if (!r.subscriptions.length) body.append(h('div', { cls: 'item', style: 'cursor:default' }, h('div', { cls: 's' }, '구독 내역이 없어요.')));
  for (const s of r.subscriptions) body.append(h('div', { cls: 'item', onclick: () => go('room', s.idol_id) },
    h('div', { cls: 'mid' }, h('div', { cls: 't' }, s.idol_name), h('div', { cls: 's' }, `${won(s.amount)} · ${shortDate(s.started_at, r.now)} 시작`)), h('div', { cls: 'r' }, label[s.status] || s.status)));
  body.append(h('div', { cls: 'divider' }), h('div', { cls: 'item', onclick: logout }, h('div', { cls: 't', style: 'color:var(--sub)' }, '로그아웃')));
}

/* ───────── 프로필 설정 (팬 / 아이돌 / 관리자 공용) ───────── */
async function settingsScreen() {
  const me = await api('/me');
  const isIdol = me.role === 'idol';
  let color = null;
  if (isIdol) { const r = await api('/idol/home'); color = r.idol.color; me.avatar = r.idol.avatar || me.avatar; me.bio = r.idol.bio || me.bio; }
  let newAvatar;  // undefined=유지, ''=삭제, dataURL=변경
  const preview = h('div', { style: 'position:relative;cursor:pointer' });
  const drawPreview = () => preview.replaceChildren(avatar({ name: me.name, color: color || '#c7c7d1', avatar: newAvatar === undefined ? me.avatar : newAvatar || null }, 96),
    h('div', { style: 'position:absolute;right:-2px;bottom:-2px;width:30px;height:30px;border-radius:50%;background:#fff;border:1px solid #e2e2e6;display:grid;place-items:center;font-size:14px' }, '📷'));
  drawPreview();
  const file = h('input', { type: 'file', accept: 'image/*', style: 'display:none', onchange: () => {
    const f = file.files[0]; if (!f) return;
    const img = new Image();
    img.onload = () => {
      const c = h('canvas', { width: 320, height: 320 }), ctx = c.getContext('2d');
      const s = Math.max(320 / img.width, 320 / img.height);
      ctx.drawImage(img, (320 - img.width * s) / 2, (320 - img.height * s) / 2, img.width * s, img.height * s);
      newAvatar = c.toDataURL('image/jpeg', 0.85); drawPreview(); URL.revokeObjectURL(img.src);
    };
    img.src = URL.createObjectURL(f); file.value = '';
  } });
  preview.onclick = () => file.click();
  const name = h('input', { cls: 'inp', value: me.name, maxlength: 12, disabled: isIdol });
  const bio = h('input', { cls: 'inp', value: me.bio || '', maxlength: 60, placeholder: '상태메시지를 입력하세요' });
  const palette = ['#ff6b9a', '#ff9f0a', '#fec400', '#22c39a', '#4d8dff', '#7c6cff', '#b26bff', '#3d3d45'];
  const sws = palette.map(c => h('div', { cls: 'sw' + (c === color ? ' on' : ''), style: `background:${c}`, onclick: e => { color = c; sws.forEach(x => x.classList.remove('on')); e.target.classList.add('on'); drawPreview(); } }));
  const save = async () => {
    try {
      const body = { name: name.value, bio: bio.value };
      if (newAvatar !== undefined) body.avatar = newAvatar;
      if (isIdol) body.color = color;
      await api('/profile', body); S.me = null; toast('저장되었어요');
      go(me.role === 'admin' ? 'admin' : isIdol ? 'idol' : 'me');
    } catch (e) { toast(e.message); }
  };
  const pw = { cur: h('input', { cls: 'inp', type: 'password', placeholder: '현재 비밀번호' }), n1: h('input', { cls: 'inp', type: 'password', placeholder: '새 비밀번호 (6자 이상)' }), n2: h('input', { cls: 'inp', type: 'password', placeholder: '새 비밀번호 확인' }) };
  const backView = me.role === 'admin' ? 'admin' : isIdol ? 'idol' : 'me';
  return h('div', { cls: 'screen' },
    h('div', { cls: 'top', style: 'padding-left:4px' }, h('button', { cls: 'ib', onclick: () => go(backView) }, svg('back')), h('h1', { style: 'font-size:17px' }, '프로필 설정'),
      h('button', { cls: 'btn sm', style: 'margin-right:8px;height:34px', onclick: save }, '저장')),
    h('div', { style: 'display:flex;flex-direction:column;align-items:center;padding:24px 0 8px' }, preview, file,
      (me.avatar || newAvatar) && newAvatar !== '' && h('button', { cls: 'link', style: 'background:none;border:0;color:var(--sub);font-size:12.5px;margin-top:10px;cursor:pointer', onclick: () => { newAvatar = ''; drawPreview(); } }, '사진 삭제')),
    h('div', { style: 'padding:8px 20px 30px' },
      h('label', { cls: 'lbl' }, isIdol ? '활동명' : '이름(닉네임)'), name,
      isIdol && h('div', { style: 'font-size:12px;color:var(--sub);margin-top:6px' }, '활동명은 관리자만 변경할 수 있어요.'),
      h('label', { cls: 'lbl' }, '상태메시지'), bio,
      isIdol && [h('label', { cls: 'lbl' }, '테마 색상 (사진이 없을 때 프로필 색)'), h('div', { cls: 'colors' }, sws)],
      h('div', { style: 'font-size:12.5px;color:var(--sub);margin-top:14px' }, `로그인 계정: ${me.username}`),
      me.has_password && h('div', {},
        h('div', { cls: 'divider', style: 'margin:24px -20px 8px' }),
        h('label', { cls: 'lbl' }, '비밀번호 변경'), pw.cur, h('div', { style: 'height:8px' }), pw.n1, h('div', { style: 'height:8px' }), pw.n2,
        h('button', { cls: 'btn line', style: 'margin-top:12px;height:46px;font-size:15px', onclick: async () => {
          if (pw.n1.value !== pw.n2.value) return toast('새 비밀번호가 서로 달라요');
          try { await api('/password', { current: pw.cur.value, new: pw.n1.value }); toast('비밀번호가 변경되었어요'); Object.values(pw).forEach(x => x.value = ''); } catch (e) { toast(e.message); }
        } }, '비밀번호 변경'))));
}

/* ───────── 아이돌 화면 ───────── */
async function idolScreen() {
  const card = h('div', { cls: 'idol-card' });
  const msgs = h('div', { cls: 'msgs' });
  const titleNm = h('div', { cls: 'nm' }), titleSt = h('div', { cls: 'st' });
  let sig = '', data = null;
  const menu = e => dropMenu(e.currentTarget, [
    [{ icon: 'drawer', label: '채팅방 서랍', arrow: true, onClick: () => openDrawer(data?.idol.name || '', data?.messages || []) }],
    [{ icon: 'user', label: '프로필 설정', onClick: () => go('settings') },
     { icon: 'smile', label: '이모티콘 만들기', onClick: () => { S.back = { view: 'idol' }; go('studio'); } }],
    [{ icon: 'doc', label: '대화 내용 내보내기', arrow: true, onClick: () => exportChat(data?.idol.name || '대화', data?.messages || [], x => x.sender === 'idol' ? data.idol.name : (x.fan_name || '팬')) }],
    [{ icon: 'out', label: '로그아웃', danger: true, onClick: logout }],
  ], [{ icon: 'gear', title: '설정', onClick: () => go('settings') }]);
  function drawCard(r) {
    const i = r.idol, a = i.activity, rem = a.deadline - r.now, ok = a.chars_7d >= a.min_chars;
    card.replaceChildren(
      h('div', { style: 'font-size:12.5px;color:var(--sub)' }, ok ? '이번 주 활동 기준 달성' : a.in_grace ? '신규 유예 기간' : '활동 기준 미달'),
      h('div', { cls: 'big', style: `color:${ok ? 'var(--text)' : actColor(i, r.now)}` }, ok ? `다음 마감까지 ${left(rem)}` : `정지까지 ${left(rem)}`),
      h('div', { cls: 'meter' }, h('i', { style: `width:${actPct(i)}%;background:${actColor(i, r.now)}` })),
      h('div', { cls: 'kv' }, h('span', {}, `최근 ${a.window_days}일 `, h('b', {}, `${a.chars_7d}/${a.min_chars}자`)), h('span', {}, '구독자 ', h('b', {}, i.subscribers)), h('span', {}, '오늘 답장한 팬 ', h('b', {}, r.fans_today))),
      !ok && h('div', { style: 'font-size:12px;color:#888;margin-top:8px;line-height:1.5' }, `${a.window_days}일 동안 ${a.min_chars}자 미만이면 계정이 영구 정지되고 구독료가 환불됩니다${i.agency ? ' (소속사 전체 정지)' : ''}. 공백·이모티콘은 글자 수에 포함되지 않아요.`));
  }
  async function load(force) {
    try { data = await api('/idol/home'); } catch (e) { stopPoll(); toast(e.message); if (/정지/.test(e.message)) { setToken(''); render(); } return; }
    titleNm.textContent = data.idol.name; titleSt.textContent = data.idol.agency ? data.idol.agency.name : '개인 활동';
    drawCard(data);
    const nsig = data.messages.map(x => x.id + x.kind + (x.edited ? 'e' : '') + x.content.length).join(',');
    if (nsig === sig && !force) return;
    sig = nsig;
    const atBottom = window.innerHeight + window.scrollY >= document.body.scrollHeight - 120;
    msgs.replaceChildren(h('div', { cls: 'sys' }, h('span', {}, '보내는 메시지는 모든 구독자에게 1:1 대화처럼 전달돼요.', h('br'), `{닉네임}을 넣으면 팬마다 각자의 닉네임으로 바뀌어요.`)),
      ...renderMessages(data.messages, { mineSender: 'idol', fanNames: true, onAction: x => messageMenu(x, { maxLen: () => 2000, reload: () => load(true) }) }));
    if (atBottom || force) requestAnimationFrame(() => window.scrollTo(0, document.body.scrollHeight));
  }
  const comp = composer({
    maxLen: () => 2000,
    metaLeft: '전체 구독자에게 전송',
    extraChips: insert => [h('button', { cls: 'chip', onclick: () => insert('{닉네임}') }, '+ {닉네임}')],
    onSend: async body => {
      try { const r = await api('/idol/post', body); if (body.content) toast(`전송 완료 · ${r.char_count}자 인정`); await load(true); return true; }
      catch (e) { toast(e.message); return false; }
    },
  });
  setTimeout(async () => { await load(true); S.timer = setInterval(load, 4000); });
  return h('div', { cls: 'screen room' },
    h('div', { cls: 'top', style: 'padding-left:16px' }, h('div', { cls: 'rt-title' }, titleNm, titleSt), h('button', { cls: 'ib', onclick: menu }, svg('menu'))),
    card, msgs, comp.el);
}

/* 사진 선택 → 320px 정사각형 JPEG(dataURL)로 축소 */
function pickPhoto(cb) {
  const file = h('input', { type: 'file', accept: 'image/*', style: 'display:none' });
  file.onchange = () => {
    const f = file.files[0]; if (!f) return;
    const img = new Image();
    img.onload = () => {
      const c = h('canvas', { width: 320, height: 320 }), ctx = c.getContext('2d');
      const k = Math.max(320 / img.width, 320 / img.height);
      ctx.drawImage(img, (320 - img.width * k) / 2, (320 - img.height * k) / 2, img.width * k, img.height * k);
      URL.revokeObjectURL(img.src); file.remove(); cb(c.toDataURL('image/jpeg', 0.86));
    };
    img.src = URL.createObjectURL(f);
  };
  document.body.append(file); file.click();
}

/* ───────── 관리자 화면 ───────── */
const AI = {
  dash: '<path d="M4 13h6V4H4zM14 20h6v-9h-6zM4 20h6v-4H4zM14 4v4h6V4z"/>',
  idols: '<path d="M12 3l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.4 6.8 19.2l1-5.9L3.5 9.2l5.9-.8z"/>',
  agencies: '<path d="M4 20V6l8-3 8 3v14M9 20v-5h6v5M8 9h.01M12 9h.01M16 9h.01M8 12h.01M12 12h.01M16 12h.01"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.4 3.4-5.2 6.5-5.2s5.7 1.8 6.5 5.2M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.9.6 3.1 2.4 3.5 5.2"/>',
  audit: '<path d="M9 4h6M8 4H6a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V5a1 1 0 0 0-1-1h-2M9 11h6M9 15h4"/>',
  policy: '<path d="M12 3l8 3v6c0 4.5-3.4 8.2-8 9-4.6-.8-8-4.5-8-9V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
  swap: '<path d="M7 7h12l-3-3M17 17H5l3 3"/>',
  out: '<path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  money: '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/>',
  refund: '<path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4"/>',
  msg: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4A1.5 1.5 0 0 1 4 14.5z"/>',
  ban: '<circle cx="12" cy="12" r="8.5"/><path d="m6 6 12 12"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  doc: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
  billing: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M3 10h18M7 15h4"/>',
};
const aIcon = (n, size = 18) => { const s = document.createElement('span'); s.style.cssText = `display:inline-grid;place-items:center;width:${size}px;height:${size}px;flex:none`; s.innerHTML = `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${AI[n]}</svg>`; return s; };

/* ── 관리자 공용: 정렬·검색·CSV 표 ── */
function dataTable({ cols, rows, search = true, csv = null, empty = '데이터가 없습니다.', pageSize = 50, initialSort = null }) {
  let q = '', sortKey = initialSort?.[0] ?? null, dir = initialSort?.[1] ?? -1, shown = pageSize;
  const valOf = (c, r) => (c.value ? c.value(r) : r[c.key]);
  const wrap = h('div', { cls: 'dt' });
  const info = h('span', { cls: 'dt-info' });
  const inp = search ? h('input', { cls: 'dt-search', placeholder: '표에서 검색', oninput: e => { q = e.target.value.trim().toLowerCase(); shown = pageSize; draw(); } }) : null;
  const tools = h('div', { cls: 'dt-tools' }, inp, info, csv && h('button', { cls: 'ad-btn ghost', onclick: () => {
    const esc = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const lines = [cols.filter(c => c.label).map(c => esc(c.label)).join(','), ...filtered().map(r => cols.filter(c => c.label).map(c => esc(c.csv ? c.csv(r) : valOf(c, r))).join(','))];
    const a = h('a', { href: URL.createObjectURL(new Blob(['﻿' + lines.join('\n')], { type: 'text/csv;charset=utf-8' })), download: `${csv}.csv` });
    document.body.append(a); a.click(); a.remove();
  } }, aIcon('doc', 15), 'CSV'));
  const table = h('table', { cls: 'ad-table' });
  const more = h('div', { cls: 'dt-more' });
  function filtered() {
    let list = rows;
    if (q) list = list.filter(r => cols.some(c => String(c.csv ? c.csv(r) : valOf(c, r) ?? '').toLowerCase().includes(q)));
    if (sortKey != null) {
      const c = cols[sortKey];
      list = [...list].sort((a, b) => { const x = valOf(c, a), y = valOf(c, b); return (x == null) - (y == null) || (x > y ? 1 : x < y ? -1 : 0) * dir; });
    }
    return list;
  }
  function draw() {
    const list = filtered();
    info.textContent = `${list.length.toLocaleString()}건`;
    table.replaceChildren(h('tr', {}, cols.map((c, k) => h('th', { cls: (c.num ? 'num ' : '') + (c.sortable === false ? '' : 'sortable'), onclick: () => {
        if (c.sortable === false) return; dir = sortKey === k ? -dir : -1; sortKey = k; draw();
      } }, c.label, sortKey === k ? (dir > 0 ? ' ▲' : ' ▼') : ''))),
      ...(list.length ? list.slice(0, shown).map(r => h('tr', {}, cols.map(c => h('td', { cls: c.num ? 'num' : '' }, c.render ? c.render(r) : (valOf(c, r) ?? '-')))))
        : [h('tr', {}, h('td', { colspan: cols.length, cls: 'ad-empty' }, q ? `'${q}' 검색 결과가 없습니다.` : empty))]));
    more.replaceChildren(list.length > shown ? h('button', { cls: 'ad-btn ghost', onclick: () => { shown += pageSize; draw(); } }, `더 보기 (${(list.length - shown).toLocaleString()}건 남음)`) : '');
  }
  draw();
  wrap.append(tools, h('div', { cls: 'dt-scroll' }, table), more);
  return wrap;
}

/* ── 관리자 공용: 일별 막대 차트 (SVG, 단일 축, 호버 툴팁) ── */
function barChart({ data, series, height = 200, fmt = v => v.toLocaleString(), xLabel = d => d.date.slice(5).replace('-', '/') }) {
  const W = 380, H = height, L = 40, R = 6, T = 10, B = 24;   // 카드 폭(약 380px)에 맞춰 글자가 실제 크기로 보이게
  const totals = data.map(d => series.reduce((s, x) => s + (d[x.key] || 0), 0));
  const rawMax = Math.max(1, ...totals);
  const step = Math.pow(10, Math.floor(Math.log10(rawMax)));
  const max = Math.ceil(rawMax / step) * step || 1;
  const bw = (W - L - R) / data.length, barW = Math.max(6, Math.min(18, bw * 0.62));
  const y = v => T + (H - T - B) * (1 - v / max);
  const NS = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs, txt) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (txt != null) e.textContent = txt; return e; };
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, class: 'bc-svg', role: 'img' });
  for (const g of [0, max / 2, max]) {
    svg.append(el('line', { x1: L, x2: W - R, y1: y(g), y2: y(g), class: 'bc-grid' }));
    svg.append(el('text', { x: L - 6, y: y(g) + 4, class: 'bc-ax', 'text-anchor': 'end' }, fmt(Math.round(g))));
  }
  const tip = h('div', { cls: 'bc-tip' });
  const box = h('div', { cls: 'bc' });
  data.forEach((d, k) => {
    const cx = L + bw * k + bw / 2;
    let acc = 0;
    const segs = series.map(s => ({ s, v: d[s.key] || 0 })).filter(x => x.v > 0);
    segs.forEach((x, n) => {
      const y0 = y(acc), y1 = y(acc + x.v);
      const top = n === segs.length - 1;
      const hgt = Math.max(1, y0 - y1 - (n > 0 ? 2 : 0));
      svg.append(el('rect', { x: cx - barW / 2, y: y1, width: barW, height: hgt, rx: top ? 4 : 0, fill: x.s.color }));
      if (top && hgt > 4) svg.append(el('rect', { x: cx - barW / 2, y: y1 + 4, width: barW, height: Math.max(0, hgt - 4), fill: x.s.color }));
      acc += x.v;
    });
    const lstep = Math.ceil(data.length / 5);
    if ((k % lstep === 0 && k <= data.length - 1 - lstep / 2) || k === data.length - 1) svg.append(el('text', { x: cx, y: H - 8, class: 'bc-ax', 'text-anchor': 'middle' }, xLabel(d)));
    const hit = el('rect', { x: L + bw * k, y: T, width: bw, height: H - T - B, class: 'bc-hit' });
    hit.addEventListener('mouseenter', () => {
      hit.classList.add('on');
      tip.replaceChildren(h('b', {}, d.date.replace(/-/g, '.')), ...series.map(s => h('div', {}, h('i', { style: `background:${s.color}` }), `${s.label} `, h('span', {}, fmt(d[s.key] || 0)))));
      tip.style.display = 'block';
      const pct = (L + bw * k + bw / 2) / W * 100;
      tip.style.left = `clamp(0px, calc(${pct}% - 70px), calc(100% - 150px))`;
    });
    hit.addEventListener('mouseleave', () => { hit.classList.remove('on'); tip.style.display = 'none'; });
    svg.append(hit);
  });
  box.append(svg, tip);
  if (series.length > 1) box.prepend(h('div', { cls: 'bc-legend' }, series.map(s => h('span', {}, h('i', { style: `background:${s.color}` }), s.label))));
  return box;
}

async function adminScreen() {
  const r = await api('/admin/overview');
  const tabs = [['dash', '대시보드', '실제 데이터로 보는 서비스 현황', 'dash'], ['idols', '아티스트', '활동 감시 · 성과 · 등록 · 정지', 'idols'], ['agencies', '소속사', '소속사 단위 구독 · 매출 · 정지', 'agencies'],
    ['users', '회원', '가입 · 결제 · 활동 · 욕설 이력', 'users'], ['billing', '구독 · 결제', '구독 내역과 환불 내역', 'billing'], ['messages', '메시지 모니터링', '최근 메시지와 욕설 기록', 'msg'],
    ['audit', '제재 로그', '정지 · 환불 · 정책 변경 기록', 'audit'], ['policy', '정책 · 테스트', '잠수 방지 기준과 테스트 도구', 'policy']];
  const t = S.adminTab;
  const reload = () => go('admin');
  const main = h('div', { cls: 'ad-main' });
  const pill = (txt, cls) => h('span', { cls: 'ad-pill ' + (cls || '') }, txt);
  const riskOf = i => {
    if (i.status !== 'active') return { label: '정지', cls: 'red' };
    const a = i.activity, rem = a.deadline - r.now;
    if (a.chars_7d >= a.min_chars) return { label: '안전', cls: 'green' };
    if (rem < 2 * 86400) return { label: `위험 · ${left(rem)}`, cls: 'red' };
    return { label: a.in_grace ? `유예 · ${left(rem)}` : `주의 · ${left(rem)}`, cls: 'amber' };
  };
  const meter = i => h('div', { cls: 'ad-meter' }, h('i', { style: `width:${actPct(i)}%;background:${actColor(i, r.now)}` }));
  const idolCell = i => h('div', { cls: 'ad-who' }, avatar(i, 32), h('div', {}, h('b', {}, i.name), h('span', {}, i.agency?.name || '개인 활동')));
  const ago = ts => ts ? (r.now - ts < 60 ? '방금' : r.now - ts < 3600 ? `${Math.floor((r.now - ts) / 60)}분 전` : r.now - ts < 86400 ? `${Math.floor((r.now - ts) / 3600)}시간 전` : `${Math.floor((r.now - ts) / 86400)}일 전`) : '-';
  const delta = (cur, prev) => {
    if (!prev && !cur) return h('em', {}, '지난주와 같음');
    if (!prev) return h('em', { cls: 'up' }, '▲ 지난주 0 → 신규');
    const p = Math.round((cur - prev) / prev * 100);
    return h('em', { cls: p > 0 ? 'up' : p < 0 ? 'down' : '' }, `${p > 0 ? '▲' : p < 0 ? '▼' : ''} 지난주 대비 ${Math.abs(p)}%`);
  };
  const banIdol = async i => {
    const reason = await ask(`'${i.name}' 수동 정지`, '정지 사유 (구독자 전원 환불)');
    if (reason === null) return;
    try { await api(`/admin/idols/${i.id}/ban`, { reason }); toast('정지 및 환불 완료'); reload(); } catch (e) { toast(e.message); }
  };
  const card = (title, sub, ...body) => h('div', { cls: 'ad-card' }, h('div', { cls: 'ad-card-h' }, h('div', {}, h('h3', {}, title), sub && h('div', { cls: 'ad-sub' }, sub))), ...body);
  const miniKpis = items => h('div', { cls: 'ad-mini-kpis' }, items.map(([k, v]) => h('div', {}, h('span', {}, k), h('b', {}, v))));
  const statusLabel = { active: ['이용 중', 'green'], refunded: ['환불', 'red'], cancelled: ['해지', ''], expired: ['만료', ''] };
  const timeline = list => list.length ? h('div', { cls: 'ad-tl' }, list.map(l => h('div', { cls: 'ad-tl-i' + (/정지|제한/.test(l.text) ? ' red' : /정책|등록|해제/.test(l.text) ? ' blue' : '') },
    h('div', { cls: 'ad-tl-t' }, fullDate(l.created_at)), h('div', {}, l.text)))) : h('div', { cls: 'ad-empty' }, '아직 기록이 없습니다.');
  const C1 = '#257de0', C2 = '#f47230';   // 범주형 1·2번 (파랑·주황)
  const man = v => v >= 10000 ? `${Math.round(v / 1000) / 10}만` : v.toLocaleString();
  const s = r.stats, tr = r.trend;

  if (t === 'dash') {
    const kpi = (icon, color, label, value, foot) => h('div', { cls: 'ad-kpi' }, h('div', { cls: 'ad-kpi-ic', style: `background:${color}1a;color:${color}` }, aIcon(icon, 20)),
      h('div', {}, h('span', {}, label), h('b', {}, value), foot));
    const active = r.idols.filter(i => i.status === 'active');
    const risk = [...active].sort((a, b) => (a.activity.chars_7d >= a.activity.min_chars) - (b.activity.chars_7d >= b.activity.min_chars) || a.activity.deadline - b.activity.deadline);
    const sum = k => r.daily.reduce((x, d) => x + d[k], 0);
    main.append(
      h('div', { cls: 'ad-kpis' },
        kpi('money', '#16a34a', '최근 7일 매출', won(tr.sales_7d), delta(tr.sales_7d, tr.sales_prev_7d)),
        kpi('users', '#5b5bf0', '팬 회원', `${s.fans.toLocaleString()}명`, delta(tr.signups_7d, tr.signups_prev_7d)),
        kpi('msg', '#0ea5e9', '최근 7일 메시지', `${tr.msgs_7d.toLocaleString()}개`, delta(tr.msgs_7d, tr.msgs_prev_7d)),
        kpi('idols', '#ff9f0a', '활동 아티스트', `${s.idols_active}명`, h('em', {}, `정지 ${s.idols_banned}명 · 위험 ${s.at_risk}명`)),
        kpi('refund', '#ef4444', '누적 환불', won(s.refunded), h('em', {}, `${s.refund_count}건 · 총 매출의 ${s.sales_total ? Math.round(s.refunded / s.sales_total * 100) : 0}%`)),
        kpi('ban', '#64748b', '채팅 제한 중', `${s.muted_now}명`, h('em', {}, `최근 7일 욕설 ${s.profanity_7d}회`))),
      h('div', { cls: 'ad-cols3' },
        card('일별 메시지', `최근 14일 · 합계 ${(sum('idol_msgs') + sum('fan_msgs')).toLocaleString()}개`,
          barChart({ data: r.daily, series: [{ key: 'idol_msgs', label: '아티스트 메시지', color: C1 }, { key: 'fan_msgs', label: '팬 답장', color: C2 }] })),
        card('일별 신규 구독 매출', `최근 14일 · 합계 ${won(sum('sales'))} · ${sum('new_subs')}건`,
          barChart({ data: r.daily, series: [{ key: 'sales', label: '매출(원)', color: C1 }], fmt: man })),
        card('일별 환불', `최근 14일 · 합계 ${won(sum('refund_amount'))} · ${sum('refunds')}건`,
          barChart({ data: r.daily, series: [{ key: 'refund_amount', label: '환불액(원)', color: C2 }], fmt: man }))),
      h('div', { cls: 'ad-cols' },
        card('잠수 감시', `기준: 최근 ${r.policy.window_days}일 ${r.policy.min_chars}자 · 정지 임박 순`,
          risk.length ? risk.map(i => { const k = riskOf(i); return h('div', { cls: 'ad-risk' }, idolCell(i),
            h('div', { cls: 'ad-risk-m' }, meter(i), h('span', {}, `${i.activity.chars_7d}/${i.activity.min_chars}자`)), pill(k.label, k.cls)); })
            : h('div', { cls: 'ad-empty' }, '활동 중인 아티스트가 없습니다.')),
        card('최근 제재', null, timeline(r.audit.slice(0, 8)))),
      card('아티스트 성과', '실시간 집계 · 열 제목을 누르면 정렬',
        dataTable({ csv: '아티스트_성과', search: false, initialSort: [2, -1], rows: r.idols, cols: [
          { label: '아티스트', value: i => i.name, render: idolCell },
          { label: '상태', value: i => riskOf(i).label, render: i => pill(riskOf(i).label, riskOf(i).cls) },
          { label: '구독자', key: 'subscribers', num: true },
          { label: '이용 중 매출', value: i => i.stats.revenue_active, num: true, render: i => won(i.stats.revenue_active) },
          { label: '누적 매출', value: i => i.stats.revenue_total, num: true, render: i => won(i.stats.revenue_total) },
          { label: '환불', value: i => i.stats.refunded, num: true, render: i => i.stats.refunded ? won(i.stats.refunded) : '-' },
          { label: '7일 글자', value: i => i.activity?.chars_7d ?? -1, num: true, render: i => i.activity ? `${i.activity.chars_7d}자` : '-' },
          { label: '7일 메시지', value: i => i.stats.idol_msgs_7d, num: true },
          { label: '7일 팬 답장', value: i => i.stats.fan_msgs_7d, num: true },
          { label: '답장한 팬', value: i => i.stats.active_fans_7d, num: true, render: i => `${i.stats.active_fans_7d}명` },
          { label: '마지막 글', value: i => i.stats.last_idol_msg, render: i => ago(i.stats.last_idol_msg), csv: i => i.stats.last_idol_msg ? fullDate(i.stats.last_idol_msg) : '' },
        ] })));
  }

  if (t === 'idols') {
    const f = { name: h('input', { cls: 'inp', placeholder: '활동명' }), agency: h('input', { cls: 'inp', placeholder: '비우면 개인 활동', list: 'agl' }),
      price: h('input', { cls: 'inp', type: 'number', value: 4500 }), login_id: h('input', { cls: 'inp', placeholder: '영문/숫자 3~20자' }),
      password: h('input', { cls: 'inp', placeholder: '4자 이상' }), color: h('input', { cls: 'inp', type: 'color', value: '#7c6cff', style: 'height:42px;padding:4px' }) };
    const form = h('div', { cls: 'ad-card', style: 'display:none' }, h('div', { cls: 'ad-card-h' }, h('h3', {}, '새 아티스트 등록'), h('span', { cls: 'ad-sub' }, '로그인 계정이 함께 발급됩니다')),
      h('datalist', { id: 'agl' }, r.agencies.filter(a => a.status === 'active').map(a => h('option', { value: a.name }))),
      h('div', { cls: 'form-grid' }, [['활동명', f.name], ['소속사', f.agency], ['월 구독료(원)', f.price], ['로그인 ID', f.login_id], ['비밀번호', f.password], ['테마 색상', f.color]].map(([k, el]) => h('div', {}, h('label', { cls: 'lbl' }, k), el))),
      h('div', { style: 'display:flex;justify-content:flex-end;margin-top:14px' }, h('button', { cls: 'ad-btn primary', onclick: async () => {
        try { await api('/admin/idols', Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]))); toast('등록되었습니다'); reload(); } catch (e) { toast(e.message); }
      } }, '등록하기')));
    S.adminAction = h('button', { cls: 'ad-btn primary', onclick: () => { form.style.display = form.style.display === 'none' ? 'block' : 'none'; } }, aIcon('plus', 16), '아티스트 등록');
    const active = r.idols.filter(i => i.status === 'active');
    main.append(
      miniKpis([['전체', `${r.idols.length}명`], ['활동', `${active.length}명`], ['안전', `${active.filter(i => i.activity.chars_7d >= i.activity.min_chars).length}명`],
        ['주의·위험', `${active.filter(i => i.activity.chars_7d < i.activity.min_chars).length}명`], ['정지', `${s.idols_banned}명`]]),
      form,
      card('아티스트 목록', '활동 게이지 = 최근 7일 작성 글자 수 / 기준 (자동 답장 제외)',
        dataTable({ csv: '아티스트', rows: r.idols, cols: [
          { label: '아티스트', value: i => i.name, render: idolCell },
          { label: '로그인 ID', key: 'login_id', render: i => h('span', { cls: 'mono' }, i.login_id || '-') },
          { label: '소속사', value: i => i.agency?.name || '개인' },
          { label: '구독자', key: 'subscribers', num: true },
          { label: '월 구독료', key: 'price', num: true, render: i => won(i.price) },
          { label: '최근 7일 활동', value: i => i.activity?.chars_7d ?? -1, render: i => i.status === 'active' ? h('div', { cls: 'ad-risk-m', style: 'min-width:180px' }, meter(i), h('span', {}, `${i.activity.chars_7d}/${i.activity.min_chars}자`)) : h('span', { cls: 'ad-muted' }, i.ban_reason) },
          { label: '정지 예정', value: i => i.activity && i.activity.chars_7d < i.activity.min_chars ? i.activity.deadline : null, render: i => i.activity && i.activity.chars_7d < i.activity.min_chars ? fullDate(i.activity.deadline) : '-', csv: i => i.activity && i.activity.chars_7d < i.activity.min_chars ? fullDate(i.activity.deadline) : '' },
          { label: '상태', value: i => riskOf(i).label, render: i => pill(riskOf(i).label, riskOf(i).cls) },
          { label: '', sortable: false, render: i => h('div', { style: 'text-align:right;white-space:nowrap' },
            h('button', { cls: 'ad-btn ghost', onclick: () => pickPhoto(async url => { try { await api(`/admin/idols/${i.id}/avatar`, { avatar: url }); toast(`${i.name} 프로필 사진을 바꿨어요`); reload(); } catch (e) { toast(e.message); } }) }, '사진'),
            i.status === 'active' && h('button', { cls: 'ad-btn ghost', onclick: () => switchTo(i.id) }, '보기'),
            i.status === 'active' && h('button', { cls: 'ad-btn danger', onclick: () => banIdol(i) }, '정지')) },
        ] })));
  }

  if (t === 'agencies') {
    main.append(card('소속사 현황', '소속 아티스트의 활성 구독 · 매출 · 환불 합계',
      dataTable({ csv: '소속사', rows: r.agencies, empty: '등록된 소속사가 없습니다.', cols: [
        { label: '소속사', key: 'name', render: a => h('div', { cls: 'ad-who' }, h('div', { cls: 'ad-kpi-ic', style: 'background:#f1f1f4;color:#555;width:32px;height:32px' }, aIcon('agencies', 17)), h('b', {}, a.name)) },
        { label: '아티스트', value: a => r.idols.filter(i => i.agency?.id === a.id).map(i => i.name).join(', '), render: a => h('div', { cls: 'ad-members' }, r.idols.filter(i => i.agency?.id === a.id).map(i => h('div', { title: i.name }, avatar(i, 26))), h('span', {}, `${a.idols}명`)) },
        { label: '활성 구독', key: 'subscribers', num: true },
        { label: '이용 중 매출', key: 'revenue', num: true, render: a => won(a.revenue) },
        { label: '환불', key: 'refunded', num: true, render: a => a.refunded ? won(a.refunded) : '-' },
        { label: '상태', key: 'status', render: a => pill(a.status === 'banned' ? '정지' : '정상', a.status === 'banned' ? 'red' : 'green') },
        { label: '정지 사유', key: 'ban_reason', render: a => h('span', { cls: 'ad-muted' }, a.ban_reason || '-') },
        { label: '', sortable: false, render: a => a.status === 'active' && h('button', { cls: 'ad-btn danger', onclick: async () => {
          const reason = await ask(`'${a.name}' 소속사 전체 정지`, '사유 (소속 아티스트 전원 정지 + 환불)');
          if (reason === null) return;
          try { await api(`/admin/agencies/${a.id}/ban`, { reason }); toast('소속사 정지 완료'); reload(); } catch (e) { toast(e.message); }
        } }, '전체 정지') },
      ] })));
  }

  if (t === 'users') {
    const prov = { kakao: ['카카오', '#FEE500', '#3c1e1e'], naver: ['네이버', '#03C75A', '#fff'], google: ['구글', '#fff', '#444'], local: ['아이디', '#f1f1f4', '#555'] };
    main.append(
      miniKpis([['전체 회원', `${r.users.length}명`], ['구독 중', `${r.users.filter(u => u.subs).length}명`], ['결제 총액', won(r.users.reduce((x, u) => x + u.spent, 0))],
        ['환불 받은 회원', `${r.users.filter(u => u.refunded).length}명`], ['채팅 제한', `${s.muted_now}명`]]),
      card('회원 목록', null, dataTable({ csv: '회원', rows: r.users, empty: '아직 가입한 회원이 없습니다.', cols: [
        { label: '회원', value: u => u.display_name || u.username, render: u => h('div', { cls: 'ad-who' }, avatar({ name: u.display_name || u.username, color: '#9fb3c8' }, 32), h('div', {}, h('b', {}, u.display_name || u.username), h('span', {}, `#${u.id} · ${u.username}`))) },
        { label: '가입 방식', value: u => (prov[u.provider] || [u.provider])[0], render: u => { const p = prov[u.provider] || [u.provider, '#eee', '#555']; return h('span', { cls: 'ad-pill', style: `background:${p[1]};color:${p[2]};${u.provider === 'google' ? 'border:1px solid #e3e3e6' : ''}` }, p[0]); } },
        { label: '구독 중', key: 'subs', num: true },
        { label: '누적 구독', key: 'subs_total', num: true },
        { label: '결제 총액', key: 'spent', num: true, render: u => won(u.spent) },
        { label: '환불 받음', key: 'refunded', num: true, render: u => u.refunded ? won(u.refunded) : '-' },
        { label: '답장 수', key: 'msgs', num: true },
        { label: '최근 활동', key: 'last_active', render: u => ago(u.last_active), csv: u => u.last_active ? fullDate(u.last_active) : '' },
        { label: '욕설', key: 'profanity', num: true, render: u => u.profanity ? pill(`${u.profanity}회`, u.profanity >= 3 ? 'red' : 'amber') : h('span', { cls: 'ad-muted' }, '0') },
        { label: '채팅 상태', value: u => (u.muted_until && u.muted_until > r.now) ? u.muted_until : 0, render: u => u.muted_until && u.muted_until > r.now
          ? h('span', {}, pill(`${clock(u.muted_until)}까지 제한`, 'red'), h('button', { cls: 'ad-btn ghost', onclick: async () => { await api(`/admin/users/${u.id}/unmute`, {}); toast('채팅 제한을 해제했어요'); reload(); } }, '해제'))
          : pill('정상', 'green'), csv: u => u.muted_until && u.muted_until > r.now ? `제한(${fullDate(u.muted_until)}까지)` : '정상' },
        { label: '가입일', key: 'created_at', render: u => h('span', { cls: 'ad-muted' }, fullDate(u.created_at)), csv: u => fullDate(u.created_at) },
      ] })));
  }

  if (t === 'billing') {
    const subs = r.subscriptions;
    const cnt = st => subs.filter(x => x.status === st).length;
    main.append(
      miniKpis([['누적 매출', won(s.sales_total)], ['이용 중', `${cnt('active')}건 · ${won(s.revenue)}`], ['환불', `${s.refund_count}건 · ${won(s.refunded)}`],
        ['해지', `${cnt('cancelled')}건`], ['만료', `${cnt('expired')}건`]]),
      card('구독 내역', '최근 300건', dataTable({ csv: '구독내역', rows: subs, empty: '구독 내역이 없습니다.', cols: [
        { label: '번호', key: 'id', num: true, render: x => h('span', { cls: 'mono' }, `#${x.id}`) },
        { label: '팬', key: 'fan' }, { label: '아티스트', key: 'idol' },
        { label: '금액', key: 'amount', num: true, render: x => won(x.amount) },
        { label: '상태', key: 'status', render: x => pill(...(statusLabel[x.status] || [x.status])), csv: x => (statusLabel[x.status] || [x.status])[0] },
        { label: '시작', key: 'started_at', render: x => fullDate(x.started_at), csv: x => fullDate(x.started_at) },
        { label: '만료 예정', key: 'expires_at', render: x => fullDate(x.expires_at), csv: x => fullDate(x.expires_at) },
        { label: '종료', key: 'ended_at', render: x => x.ended_at ? fullDate(x.ended_at) : '-', csv: x => x.ended_at ? fullDate(x.ended_at) : '' },
      ] })),
      card('환불 내역', '잠수 정지 · 수동 정지로 발생한 전액 환불', dataTable({ csv: '환불내역', rows: r.refunds, empty: '환불 내역이 없습니다.', cols: [
        { label: '일시', key: 'created_at', render: x => fullDate(x.created_at), csv: x => fullDate(x.created_at) },
        { label: '팬', key: 'fan' }, { label: '아티스트', key: 'idol' },
        { label: '환불액', key: 'amount', num: true, render: x => won(x.amount) },
        { label: '사유', key: 'reason', render: x => h('span', { cls: 'ad-muted' }, x.reason) },
      ] })));
  }

  if (t === 'messages') {
    const senderLabel = { idol: ['아티스트', 'blue'], fan: ['팬', ''], system: ['시스템', 'red'] };
    main.append(
      miniKpis([['오늘 메시지', `${s.messages_today}개`], ['최근 7일', `${tr.msgs_7d}개`], ['7일 욕설', `${s.profanity_7d}회`], ['채팅 제한', `${s.muted_now}명`]]),
      card('최근 메시지', '최근 200개 · 욕설은 저장할 때 이미 *** 처리됨', dataTable({ csv: '메시지', rows: r.recent_messages, cols: [
        { label: '일시', key: 'created_at', render: x => h('span', { cls: 'ad-muted' }, fullDate(x.created_at)), csv: x => fullDate(x.created_at) },
        { label: '채팅방', key: 'idol' },
        { label: '보낸 사람', value: x => x.who || '-', render: x => h('span', {}, pill(...(senderLabel[x.sender] || [x.sender])), ' ', x.sender === 'system' ? '' : (x.who || '-')) },
        { label: '내용', value: x => x.kind === 'emoticon' ? '(이모티콘)' : x.content, render: x => h('span', { cls: 'ad-msg' + (x.deleted ? ' del' : '') },
          x.kind === 'emoticon' ? '(이모티콘)' : x.content || '', x.deleted ? ' (삭제됨)' : '', x.edited_at ? ' (수정됨)' : '', /\*\*/.test(x.content || '') ? h('span', { cls: 'ad-pill red', style: 'margin-left:6px' }, '욕설') : null) },
        { label: '인정 글자', key: 'char_count', num: true, render: x => x.sender === 'idol' ? `${x.char_count}자` : '-' },
      ] })),
      card('욕설 기록', '24시간 안에 3회 → 5시간 채팅 제한', dataTable({ csv: '욕설기록', rows: r.profanity, empty: '욕설 기록이 없습니다.', cols: [
        { label: '일시', key: 'created_at', render: x => fullDate(x.created_at), csv: x => fullDate(x.created_at) },
        { label: '회원', key: 'fan' }, { label: '채팅방', key: 'idol', render: x => x.idol || '-' },
      ] })));
  }

  if (t === 'audit') main.append(card('제재 로그', `최근 ${r.audit.length}건`, dataTable({ csv: '제재로그', rows: r.audit, cols: [
    { label: '일시', key: 'created_at', render: l => fullDate(l.created_at), csv: l => fullDate(l.created_at) },
    { label: '구분', value: l => (l.text.match(/^\[(.+?)\]/) || [])[1] || '-', render: l => { const k = (l.text.match(/^\[(.+?)\]/) || [])[1] || '-'; return pill(k, /정지|제한/.test(k) ? 'red' : /정책|등록|해제/.test(k) ? 'blue' : ''); } },
    { label: '내용', value: l => l.text.replace(/^\[.+?\]\s*/, '') },
  ] })));

  if (t === 'policy') {
    const p = r.policy;
    const f = { window_days: h('input', { cls: 'inp', type: 'number', value: p.window_days }), min_chars: h('input', { cls: 'inp', type: 'number', value: p.min_chars }), sub_days: h('input', { cls: 'inp', type: 'number', value: p.sub_days }) };
    const step = (n, title, desc, color) => h('div', { cls: 'ad-step' }, h('div', { cls: 'ad-step-n', style: `background:${color}` }, n), h('b', {}, title), h('span', {}, desc));
    main.append(
      card('제재 흐름', null, h('div', { cls: 'ad-steps' },
        step('1', '활동 감시', `최근 ${p.window_days}일 작성 글자 수를 30초마다 검사`, '#5b5bf0'),
        step('2', '기준 미달', `${p.min_chars}자(공백·이모티콘·자동 답장 제외) 미만이면`, '#ff9f0a'),
        step('3', '영구 정지 + 환불', '아티스트 정지, 활성 구독자 전원 전액 환불', '#ff3b30'),
        step('4', '소속사 연대 정지', '소속사가 있으면 소속 아티스트 전원 정지', '#16171b'))),
      h('div', { cls: 'ad-cols' },
        card('정책 설정', null,
          h('label', { cls: 'lbl' }, '감시 기간 (일)'), f.window_days, h('label', { cls: 'lbl' }, '최소 글자 수'), f.min_chars, h('label', { cls: 'lbl' }, '구독 1회 기간 (일)'), f.sub_days,
          h('button', { cls: 'ad-btn primary', style: 'margin-top:16px', onclick: async () => {
            try { await api('/admin/policy', Object.fromEntries(Object.entries(f).map(([k, el]) => [k, +el.value]))); S.policy = null; toast('정책이 저장되었습니다'); reload(); } catch (e) { toast(e.message); }
          } }, '저장')),
        r.dev_mode ? card('테스트 도구', `서버 시간 ${dayLabel(r.now)} ${clock(r.now)} · 실제보다 +${r.offset_days.toFixed(1)}일`,
          h('div', { style: 'display:flex;gap:8px;flex-wrap:wrap' }, [1, 3, 7].map(d => h('button', { cls: 'ad-btn ghost', onclick: async () => {
            const x = await api('/admin/advance', { days: d }); toast(x.punished.length ? `자동 정지: ${x.punished.join(', ')}` : `${d}일 경과 · 정지 없음`); reload();
          } }, aIcon('clock', 15), `+${d}일`))),
          h('div', { cls: 'ad-muted', style: 'margin:18px 0 8px' }, '아티스트·구독·메시지·로그를 처음 상태(시연 데이터 포함)로 되돌립니다.'),
          h('button', { cls: 'ad-btn danger', onclick: async () => {
            if (await sheet('데이터 초기화', '아티스트·구독·메시지·로그를 초기 상태로 되돌립니다.\n(회원과 이모티콘은 유지)', '초기화')) { await api('/admin/reset', {}); toast('초기화 완료'); reload(); }
          } }, '데이터 초기화')) : h('div')));
  }

  const cur = tabs.find(x => x[0] === t);
  const action = t === 'idols' ? S.adminAction : null;
  return h('div', { cls: 'ad' },
    h('aside', { cls: 'ad-side' },
      h('div', { cls: 'ad-brand' }, h('div', { cls: 'ad-mark' }, 'P'), h('div', {}, h('b', {}, 'Pulse'), h('span', {}, 'Admin Console'))),
      h('nav', {}, tabs.map(([k, v, , ic]) => h('button', { cls: t === k ? 'on' : '', onclick: () => { S.adminTab = k; reload(); } }, aIcon(ic), v,
        k === 'idols' && s.at_risk ? h('span', { cls: 'ad-badge' }, s.at_risk) : null, k === 'users' && s.muted_now ? h('span', { cls: 'ad-badge' }, s.muted_now) : null))),
      h('div', { cls: 'ad-switch' }, h('div', { cls: 'ad-switch-t' }, '빠른 계정 전환'),
        h('button', { onclick: () => switchTo('fan') }, aIcon('users', 16), '팬 화면'),
        h('button', { onclick: switchSheet }, aIcon('swap', 16), '아티스트로')),
      h('div', { cls: 'ad-me', onclick: () => go('settings') }, avatar({ name: S.me.name, avatar: S.me.avatar, color: '#5b5bf0' }, 36),
        h('div', {}, h('b', {}, S.me.name), h('span', {}, S.me.username)),
        h('button', { title: '로그아웃', onclick: e => { e.stopPropagation(); logout(); } }, aIcon('out', 18)))),
    h('div', { cls: 'ad-body' },
      h('header', { cls: 'ad-head' }, h('div', {}, h('h2', {}, cur[1]), h('p', {}, cur[2])),
        h('div', { cls: 'ad-head-r' },
          h('button', { cls: 'ad-btn ghost', onclick: reload }, aIcon('refund', 15), '새로고침'),
          h('span', { cls: 'ad-time' }, aIcon('clock', 15), `${fullDate(r.now)}${r.offset_days ? ` (+${r.offset_days.toFixed(1)}일)` : ''}`), action)),
      main));
}

/* ───────── 렌더 ───────── */
async function render() {
  stopPoll();
  $app.classList.remove('wide');
  if (!S.policy) S.policy = await api('/policy').catch(() => null);
  if (!S.token) {
    document.querySelector('.admin-bar')?.remove(); document.body.style.setProperty('--bt', '0px');
    const v = S.view;
    if (v === 'demo-pick') return $app.replaceChildren(demoPickScreen());
    return $app.replaceChildren(v === 'login-id' ? idLoginScreen(false) : v === 'signup' ? idLoginScreen(true) : loginScreen());
  }
  try {
    if (!S.me) S.me = await api('/me');
  } catch (e) { return; }
  document.querySelector('.admin-bar')?.remove();
  const bar = adminBar(); if (bar) document.body.prepend(bar);
  const role = S.me.role;
  if (S.view === 'settings') { try { return $app.replaceChildren(await settingsScreen()); } catch (e) { toast(e.message); S.view = role === 'admin' ? 'admin' : role === 'idol' ? 'idol' : 'me'; } }
  if (role === 'admin') { $app.classList.add('wide'); return $app.replaceChildren(await adminScreen().catch(e => h('div', { cls: 'empty' }, e.message))); }
  if (role === 'idol' && !['studio', 'settings'].includes(S.view)) S.view = 'idol';
  if (role === 'fan' && ['idol', 'admin', 'login', 'login-id', 'signup'].includes(S.view)) S.view = 'chats';

  const full = { room: roomScreen, profile: profileScreen, studio: studioScreen, idol: idolScreen }[S.view];
  if (full) {
    try { const s = await full(); if (s) $app.replaceChildren(s); return; }
    catch (e) { toast(e.message); S.view = role === 'idol' ? 'idol' : 'chats'; if (role === 'idol') return; }
  }
  const titles = { chats: '채팅', find: '찾기', me: '마이' };
  const body = h('div', { cls: 'body' });
  $app.replaceChildren(h('div', { cls: 'screen' }, h('div', { cls: 'top' }, h('h1', {}, titles[S.view])), body,
    h('div', { cls: 'tabs' }, [['chats', 'chat', '채팅'], ['find', 'search', '찾기'], ['me', 'user', '마이']].map(([k, ic, t]) =>
      h('button', { cls: S.view === k ? 'on' : '', onclick: () => go(k) }, svg(ic), t)))));
  try {
    if (S.view === 'chats') await chatsTab(body);
    else if (S.view === 'find') await findTab(body);
    else await meTab(body);
  } catch (e) { body.append(h('div', { cls: 'empty' }, e.message)); }
}

/* 소셜 로그인 콜백 처리 (#token=... / #error=...) */
(function handleHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (p.get('token')) setToken(p.get('token'));
  if (p.get('view')) { S.view = p.get('view'); S.id = +p.get('id') || null; }
  if (p.get('tab')) S.adminTab = p.get('tab');
  if (p.get('error')) setTimeout(() => toast(p.get('error')), 300);
  if (p.has('demo')) S.demo = true;
  if (location.hash) history.replaceState(null, '', '/');
})();
if (!S.token && !['login-id', 'signup'].includes(S.view)) S.view = 'login';
if (S.demo) { setToken(''); localStorage.removeItem('admin_token'); S.view = 'demo-pick'; }
render();
