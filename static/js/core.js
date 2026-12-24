/* 공용: 화면 요소 만들기 · 아이콘 · 서버 요청 · 날짜/금액 표시 · 간단한 이벤트 */

export const S = { me: null, policy: null, unread: 0, demo: false };

/* ── 요소 만들기 ── */
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'class' || k === 'cls') el.className = v;
      else if (k === 'style') el.style.cssText = v;
      else if (k === 'value') el.value = v;
      else if (k === 'checked' || k === 'disabled' || k === 'hidden' || k === 'selected' || k === 'multiple') el[k] = !!v;
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else el.setAttribute(k, v === true ? '' : v);
    }
  }
  append(el, kids);
  return el;
}
const nativeAppend = Element.prototype.append, nativeReplace = Element.prototype.replaceChildren;
function append(el, kids) {
  for (const c of kids) {
    if (c == null || c === false || c === true) continue;
    if (Array.isArray(c)) append(el, c);
    else nativeAppend.call(el, c.nodeType ? c : document.createTextNode(String(c)));
  }
}
/* 화면 조각을 붙일 때 빈 값(null · false)은 건너뛰고 배열은 펼친다 ("null" 글자가 보이지 않게) */
Element.prototype.append = function (...kids) { append(this, kids); };
Element.prototype.replaceChildren = function (...kids) { nativeReplace.call(this); append(this, kids); };
export const $ = (sel, root = document) => root.querySelector(sel);

/* ── 아이콘 (24px 선 그림) ── */
const P = {
  chat: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4A1.5 1.5 0 0 1 4 14.5z"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>',
  bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  bellOff: '<path d="M6 16v-5a6 6 0 0 1 9.5-4.9M18 11v5l1.5 2H8"/><path d="M10 20.5a2 2 0 0 0 4 0M4 4l16 16"/>',
  user: '<circle cx="12" cy="8.5" r="3.8"/><path d="M5 20c1.1-3.4 3.8-5 7-5s5.9 1.6 7 5"/>',
  users: '<circle cx="9" cy="8" r="3.4"/><path d="M2.8 20c.8-3.3 3.3-5 6.2-5s5.4 1.7 6.2 5M16 4.6a3.4 3.4 0 0 1 0 6.8M18 14.9c1.8.7 3 2.4 3.3 5.1"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  back: '<path d="m15 5-7 7 7 7"/>',
  next: '<path d="m9 5 7 7-7 7"/>',
  up: '<path d="m6 15 6-6 6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  more: '<circle cx="5.5" cy="12" r="1.3" fill="currentColor"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/><circle cx="18.5" cy="12" r="1.3" fill="currentColor"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  send: '<path d="M4.5 12 20 4.5 13.5 20l-2.2-6.3z"/><path d="m11.3 13.7 4.2-4.2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m20.5 16-5-5-9 8.5"/>',
  video: '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10.5 5-3v9l-5-3z"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
  smile: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 14c.9 1.3 2.1 2 3.5 2s2.6-.7 3.5-2M9.2 10h.01M14.8 10h.01"/>',
  pin: '<path d="M9 4h6l-1 5 3 3v2H7v-2l3-3zM12 14v6"/>',
  star: '<path d="m12 4 2.4 5 5.4.6-4 3.7 1.1 5.4L12 16l-4.9 2.7 1.1-5.4-4-3.7 5.4-.6z"/>',
  reply: '<path d="M10 8 5 12.5l5 4.5"/><path d="M5.5 12.5H14a5 5 0 0 1 5 5V19"/>',
  copy: '<rect x="8" y="8" width="11" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h1"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  trash: '<path d="M4.5 7h15M10 11v6M14 11v6M6 7l1 12.5A1.5 1.5 0 0 0 8.5 21h7a1.5 1.5 0 0 0 1.5-1.5L18 7M9 7V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V7"/>',
  download: '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  doc: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
  box: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M10 14h4"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
  panel: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M14.5 4.5v15"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  play: '<path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none"/>',
  pause: '<path d="M8 5h3v14H8zM13 5h3v14h-3z" fill="currentColor" stroke="none"/>',
  stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor" stroke="none"/>',
  refresh: '<path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.5M20 4v4.5h-4.5M20 12a8 8 0 0 1-13.7 5.6L4 15.5M4 20v-4.5h4.5"/>',
  logout: '<path d="M14 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 16l-4-4 4-4M6 12h10"/>',
  shield: '<path d="M12 3l8 3v6c0 4.5-3.4 8.2-8 9-4.6-.8-8-4.5-8-9V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
  alert: '<path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17h.01"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  money: '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/>',
  refund: '<path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4"/>',
  grid: '<path d="M4 13h6V4H4zM14 20h6v-9h-6zM4 20h6v-4H4zM14 4v4h6V4z"/>',
  building: '<path d="M4 20V6l8-3 8 3v14M9 20v-5h6v5M8 9h.01M12 9h.01M16 9h.01M8 12h.01M12 12h.01M16 12h.01"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>',
  card: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M3 10h18M7 15h4"/>',
  ban: '<circle cx="12" cy="12" r="8.5"/><path d="m6 6 12 12"/>',
  swap: '<path d="M7 7h12l-3-3M17 17H5l3 3"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
  camera: '<path d="M4 8.5A1.5 1.5 0 0 1 5.5 7H8l1.5-2h5L16 7h2.5A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z"/><circle cx="12" cy="12.5" r="3.3"/>',
  megaphone: '<path d="M4 10v4a1 1 0 0 0 1 1h2l6 4V5L7 9H5a1 1 0 0 0-1 1z"/><path d="M17 9a4 4 0 0 1 0 6"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
  pen: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  eraser: '<path d="M8 20h12M5.5 16.5 15 7l4 4-8.5 8.5H8z"/>',
  text: '<path d="M5 6V4.5h14V6M12 4.5V20M9 20h6"/>',
  heart: '<path d="M12 19.5s-7.5-4.4-7.5-10A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.5c0 5.6-7.5 10-7.5 10z"/>',
  like: '<path d="M7.5 10.5V20H4.5v-9.5zM7.5 10.5 11 4a2 2 0 0 1 2.5 2.2L13 10h5.2a2 2 0 0 1 2 2.3l-1.1 6A2 2 0 0 1 17 20H7.5"/>',
  laugh: '<circle cx="12" cy="12" r="8.5"/><path d="M7.8 13.5h8.4a4.2 4.2 0 0 1-8.4 0zM8.5 9.5l1.5 1-1.5 1M15.5 9.5l-1.5 1 1.5 1"/>',
  wow: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="15" r="2"/><path d="M9.2 9.5h.01M14.8 9.5h.01"/>',
  sad: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 16.5c.9-1.3 2.1-2 3.5-2s2.6.7 3.5 2M9.2 10h.01M14.8 10h.01"/>',
  pulse: '<path d="M3 12h4l2.5-6 4 12 2.5-6h5"/>',
  eye: '<path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  arrowDown: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
};
const NS = 'http://www.w3.org/2000/svg';
export function icon(name, size) {
  const s = document.createElementNS(NS, 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('class', 'i');
  s.setAttribute('fill', 'none');
  s.setAttribute('stroke', 'currentColor');
  s.setAttribute('stroke-width', '1.8');
  s.setAttribute('stroke-linecap', 'round');
  s.setAttribute('stroke-linejoin', 'round');
  s.setAttribute('aria-hidden', 'true');
  if (size) { s.style.width = size + 'px'; s.style.height = size + 'px'; }
  s.innerHTML = P[name] || '';
  return s;
}
export function brandIcon(name) {
  const s = document.createElementNS(NS, 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('aria-hidden', 'true');
  s.innerHTML = {
    kakao: '<path fill="#191600" d="M12 4C7 4 3 7.1 3 11c0 2.5 1.7 4.7 4.2 6l-.9 3.4c-.1.3.3.6.6.4l4-2.7h1.1c5 0 9-3.1 9-7s-4-7.1-9-7.1z"/>',
    naver: '<path fill="#fff" d="M14.6 12.6 9.2 5H5v14h4.4v-7.6L14.8 19H19V5h-4.4z"/>',
    google: '<path fill="#FFC107" d="M21.8 10.2H21V10h-9v4h5.6A6 6 0 1 1 16 7.5l2.8-2.8A10 10 0 1 0 22 12c0-.6 0-1.2-.2-1.8z"/><path fill="#FF3D00" d="m3.2 7.3 3.3 2.4A6 6 0 0 1 16 7.5l2.8-2.8A10 10 0 0 0 3.2 7.3z"/><path fill="#4CAF50" d="M12 22a10 10 0 0 0 6.7-2.6l-3.1-2.6A6 6 0 0 1 6.4 14l-3.3 2.5A10 10 0 0 0 12 22z"/><path fill="#1976D2" d="M21.8 10.2H21V10h-9v4h5.6a6 6 0 0 1-2 2.8l3.1 2.6c-.2.2 3.3-2.4 3.3-7.4 0-.6 0-1.2-.2-1.8z"/>',
  }[name] || '';
  return s;
}

/* ── 아주 작은 이벤트 ── */
const subs = {};
export const on = (name, fn) => { (subs[name] ||= new Set()).add(fn); return () => subs[name].delete(fn); };
export const emit = (name, data) => subs[name]?.forEach(fn => { try { fn(data); } catch (e) { console.error(e); } });

/* ── 서버 요청 ── */
export class ApiError extends Error {
  constructor(message, status, code, data) { super(message); this.status = status; this.code = code; this.data = data || {}; }
}
export async function api(path, body, opts = {}) {
  const init = { method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: { 'X-Pulse': '1' } };
  if (body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
  let res;
  try { res = await fetch('/api' + path, init); }
  catch (e) { throw new ApiError('인터넷 연결을 확인해 주세요.', 0, 'network'); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new ApiError(data.error || '문제가 생겼어요. 잠시 뒤 다시 해 주세요.', res.status, data.code, data);
    if (res.status === 401 && !opts.quiet) emit('logged-out');
    throw err;
  }
  return data;
}
/* 첨부 올리기 (진행률 표시) */
export function upload(kind, blob, { duration, onProgress } = {}) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    const q = new URLSearchParams({ kind });
    if (duration != null) q.set('duration', String(Math.round(duration * 10) / 10));
    x.open('POST', '/api/media?' + q);
    x.withCredentials = true;
    x.setRequestHeader('X-Pulse', '1');
    x.setRequestHeader('Content-Type', blob.type || 'application/octet-stream');
    x.upload.onprogress = e => e.lengthComputable && onProgress?.(e.loaded / e.total);
    x.onload = () => {
      let d = {};
      try { d = JSON.parse(x.responseText); } catch (e) { /* 빈 응답 */ }
      if (x.status === 200) resolve(d.media);
      else reject(new ApiError(d.error || '파일을 올리지 못했어요.', x.status, d.code, d));
    };
    x.onerror = () => reject(new ApiError('인터넷 연결을 확인해 주세요.', 0, 'network'));
    x.send(blob);
  });
}
export const clientId = () => 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);

/* ── 표시 ── */
export const won = n => (n || 0).toLocaleString('ko-KR') + '원';
const pad = n => String(n).padStart(2, '0');
const D = ts => new Date(ts * 1000);
export const clock = ts => { const d = D(ts), hr = d.getHours(); return `${hr < 12 ? '오전' : '오후'} ${hr % 12 || 12}:${pad(d.getMinutes())}`; };
export const dayLabel = ts => { const d = D(ts); return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 ${'일월화수목금토'[d.getDay()]}요일`; };
export const dateText = ts => { const d = D(ts); return `${d.getFullYear()}. ${d.getMonth() + 1}. ${d.getDate()}.`; };
export const dateTime = ts => { const d = D(ts); return `${d.getMonth() + 1}월 ${d.getDate()}일 ${clock(ts)}`; };
export const stamp = ts => { const d = D(ts); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`; };
export const shortStamp = ts => { const d = D(ts); return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`; };
export function shortDate(ts, now = Date.now() / 1000) {
  const d = D(ts), n = D(now);
  if (d.toDateString() === n.toDateString()) return clock(ts);
  const y = new Date(n); y.setDate(n.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return '어제';
  return d.getFullYear() === n.getFullYear() ? `${d.getMonth() + 1}월 ${d.getDate()}일` : dateText(ts);
}
export function left(sec) {
  if (sec <= 0) return '곧';
  const d = Math.floor(sec / 86400), hr = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
  return d ? `${d}일 ${hr}시간` : hr ? `${hr}시간 ${m}분` : `${Math.max(1, m)}분`;
}
export function ago(ts, now = Date.now() / 1000) {
  if (!ts) return '-';
  const s = now - ts;
  return s < 60 ? '방금' : s < 3600 ? `${Math.floor(s / 60)}분 전` : s < 86400 ? `${Math.floor(s / 3600)}시간 전` : `${Math.floor(s / 86400)}일 전`;
}
export const secText = s => `${Math.floor(s / 60)}:${pad(Math.floor(s % 60))}`;

/* 글 속 주소를 누를 수 있는 링크로 (HTML을 쓰지 않고 글자·링크 요소로만 만든다) */
export function richText(text, query) {
  const out = [];
  const re = /https?:\/\/[^\s<>"']+/g;
  let i = 0, m;
  while ((m = re.exec(text))) {
    out.push(...marked(text.slice(i, m.index), query));
    out.push(h('a', { href: m[0], target: '_blank', rel: 'noopener noreferrer' }, m[0]));
    i = m.index + m[0].length;
  }
  out.push(...marked(text.slice(i), query));
  return out;
}
function marked(text, q) {
  if (!q || !text) return [text];
  const out = [], low = text.toLowerCase(), ql = q.toLowerCase();
  let i = 0, k;
  while ((k = low.indexOf(ql, i)) !== -1) { out.push(text.slice(i, k), h('mark', null, text.slice(k, k + q.length))); i = k + q.length; }
  out.push(text.slice(i));
  return out;
}

export const isMobile = () => matchMedia('(max-width: 767px)').matches;
export const finePointer = () => matchMedia('(pointer: fine)').matches;
export function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
export function download(name, blob) {
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
