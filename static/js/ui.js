/* 공용 화면 조각: 알림 문구 · 대화상자 · 메뉴 · 프로필 사진 · 불러오는 중 · 빈 화면 · 크게 보기 */
import { h, icon, isMobile } from './core.js';

/* ── 잠깐 뜨는 안내 ── */
export function toast(msg, action) {
  const box = document.getElementById('toasts');
  const t = h('div', { class: 'toast' }, h('span', null, msg),
    action && h('button', { onclick: () => { t.remove(); action.onClick(); } }, action.label));
  box.append(t);
  while (box.children.length > 3) box.firstChild.remove();
  setTimeout(() => t.remove(), action ? 6000 : 3000);
}

/* ── 대화상자 (키보드: Tab 은 안에서만 돌고, Esc 로 닫힘) ── */
let uid = 0;
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';
export function dialog({ title, body, actions = [{ label: '확인', value: true }], wide = false, dismiss = true, onOpen }) {
  return new Promise(resolve => {
    const prev = document.activeElement;
    const id = 'dlg' + (++uid);
    const close = v => {
      document.removeEventListener('keydown', key, true);
      back.remove();
      prev?.focus?.();
      resolve(v);
    };
    const foot = actions.length ? h('div', { class: 'modal-f' }, actions.map(a => h('button', {
      class: 'btn ' + (a.kind || (a.value === false || a.value == null ? 'secondary' : '')),
      onclick: async () => {
        if (a.check) { const ok = await a.check(); if (!ok) return; }
        close(typeof a.value === 'function' ? a.value() : a.value);
      },
    }, a.label))) : null;
    const modal = h('div', { class: 'modal' + (wide ? ' wide' : ''), role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': id },
      h('div', { class: 'modal-h' }, h('h2', { id }, title),
        dismiss && h('button', { class: 'icon-btn', 'aria-label': '닫기', onclick: () => close(null) }, icon('close'))),
      h('div', { class: 'modal-b' }, body), foot);
    const back = h('div', { class: 'backdrop', onmousedown: e => { if (dismiss && e.target === back) close(null); } }, modal);
    function key(e) {
      if (e.key === 'Escape' && dismiss) { e.stopPropagation(); close(null); }
      if (e.key === 'Tab') {
        const f = [...modal.querySelectorAll(FOCUSABLE)].filter(x => x.offsetParent !== null);
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    }
    document.addEventListener('keydown', key, true);
    document.body.append(back);
    const auto = modal.querySelector('[autofocus]') || modal.querySelector('.modal-b ' + FOCUSABLE) || modal.querySelector('.modal-f .btn:last-child');
    setTimeout(() => auto?.focus(), 30);
    onOpen?.(modal, close);
  });
}
export const confirmBox = (title, text, ok = '확인', { danger = false, cancel = '취소' } = {}) =>
  dialog({ title, body: typeof text === 'string' ? h('p', { class: 'pre' }, text) : text,
    actions: [cancel && { label: cancel, value: false }, { label: ok, value: true, kind: danger ? 'danger' : '' }].filter(Boolean) }).then(v => v === true);
export const alertBox = (title, text) => confirmBox(title, text, '확인', { cancel: null });
export function promptBox(title, { label, value = '', placeholder = '', max = 100, min = 1, multiline = false, hint, ok = '확인', type = 'text' } = {}) {
  const inp = h(multiline ? 'textarea' : 'input', { class: multiline ? 'textarea' : 'input', value, placeholder, maxlength: max, type: multiline ? null : type, rows: multiline ? 4 : null, autofocus: true, 'aria-label': label || title });
  const cnt = h('span', { class: 'hint' });
  const sync = () => { cnt.textContent = `${inp.value.length}/${max}`; };
  inp.addEventListener('input', sync); sync();
  const body = h('div', { class: 'field' }, label && h('label', null, label), inp, h('div', { class: 'row' }, h('span', { class: 'hint grow' }, hint || ''), cnt));
  return new Promise(resolve => {
    dialog({ title, body, actions: [{ label: '취소', value: false }, { label: ok, value: true, check: () => inp.value.trim().length >= min }],
      onOpen: (m, close) => { if (!multiline) inp.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing && inp.value.trim().length >= min) { e.preventDefault(); close(true); } }); } })
      .then(v => resolve(v === true ? inp.value.trim() : null));
  });
}

/* ── 메뉴: PC 에서는 누른 자리 옆, 휴대폰에서는 아래에서 올라오는 목록 ── */
export function menu(anchor, items, { head, top, point } = {}) {
  document.querySelectorAll('.menu, .menu-sheet, .menu-cover').forEach(x => x.remove());
  const sheet = isMobile();
  const prev = document.activeElement;
  const box = h('div', { class: sheet ? 'menu-sheet' : 'menu', role: 'menu' });
  const cover = h('div', { class: 'menu-cover' + (sheet ? ' dim' : '') });
  const close = () => { box.remove(); cover.remove(); document.removeEventListener('keydown', key, true); prev?.focus?.(); };
  cover.addEventListener('mousedown', close);
  cover.addEventListener('touchstart', e => { e.preventDefault(); close(); }, { passive: false });
  if (head) box.append(h('div', { class: 'menu-head' }, head));
  if (top) box.append(top(close));
  for (const it of items) {
    if (!it) continue;
    if (it === '-') { box.append(h('div', { class: 'menu-sep', role: 'separator' })); continue; }
    box.append(h('button', { class: 'menu-item' + (it.danger ? ' danger' : ''), role: 'menuitem', disabled: it.disabled,
      onclick: () => { close(); it.onClick(); } }, it.icon && icon(it.icon), h('span', null, it.label),
      it.checked != null && h('span', { class: 'ck', 'aria-hidden': 'true' }, it.checked ? '켜짐' : '꺼짐')));
  }
  document.body.append(cover, box);
  if (!sheet) {
    const r = point || anchor.getBoundingClientRect();
    const bw = box.offsetWidth, bh = box.offsetHeight;
    let x = (r.right ?? r.x) - bw, y = (r.bottom ?? r.y) + 4;
    if (point) { x = r.x; y = r.y; }
    x = Math.max(8, Math.min(x, innerWidth - bw - 8));
    if (y + bh > innerHeight - 8) y = Math.max(8, (point ? r.y : r.top) - bh - 4);
    box.style.left = x + 'px'; box.style.top = y + 'px';
  }
  const buttons = () => [...box.querySelectorAll('button:not([disabled])')];
  function key(e) {
    const b = buttons(), i = b.indexOf(document.activeElement);
    if (e.key === 'Escape') { e.stopPropagation(); close(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); b[(i + 1) % b.length]?.focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); b[(i - 1 + b.length) % b.length]?.focus(); }
    else if (e.key === 'Tab') close();
  }
  document.addEventListener('keydown', key, true);
  setTimeout(() => (box.querySelector('.menu-item:not([disabled])') || buttons()[0])?.focus(), 20);
  return close;
}

/* 길게 누르기(휴대폰) · 오른쪽 클릭(PC) */
export function onLongPress(el, fn) {
  let timer = null, sx = 0, sy = 0;
  const cancel = () => { clearTimeout(timer); timer = null; };
  el.addEventListener('touchstart', e => {
    const t = e.touches[0]; sx = t.clientX; sy = t.clientY;
    timer = setTimeout(() => { timer = null; navigator.vibrate?.(12); fn({ x: sx, y: sy }); }, 460);
  }, { passive: true });
  el.addEventListener('touchmove', e => { const t = e.touches[0]; if (timer && Math.hypot(t.clientX - sx, t.clientY - sy) > 8) cancel(); }, { passive: true });
  el.addEventListener('touchend', cancel);
  el.addEventListener('touchcancel', cancel);
  el.addEventListener('contextmenu', e => { if (e.target.closest('a, video, audio')) return; e.preventDefault(); cancel(); fn({ x: e.clientX, y: e.clientY }); });
}

/* ── 프로필 사진 ── */
export function avatar(o, size = 40) {
  const name = o?.name || '?';
  return h('div', { class: 'avatar' + (o?.status === 'banned' ? ' off' : ''), 'aria-hidden': 'true',
    style: `width:${size}px;height:${size}px;font-size:${Math.round(size * 0.4)}px;background:${o?.color || '#9a9aa8'}` },
    o?.avatar ? h('img', { src: o.avatar, alt: '', loading: 'lazy' }) : name.trim().slice(0, 1));
}

/* ── 불러오는 중 · 빈 화면 · 오류 ── */
export const skeletonRows = (n = 6) => h('div', { 'aria-hidden': 'true' }, Array.from({ length: n }, (_, k) =>
  h('div', { class: 'sk-row' }, h('div', { class: 'sk sk-c' }), h('div', { class: 'grow', style: 'display:grid;gap:7px' },
    h('div', { class: 'sk sk-l', style: `width:${40 + (k * 17) % 35}%` }), h('div', { class: 'sk sk-l', style: `width:${55 + (k * 23) % 35}%` })))));
export const skeletonChat = () => h('div', { class: 'room-list', 'aria-hidden': 'true', style: 'gap:10px;padding-top:16px' }, [70, 45, 60, 30, 55, 40].map((w, k) =>
  h('div', { class: 'sk', style: `height:${k % 3 ? 38 : 60}px;width:${w}%;border-radius:14px;align-self:${k % 2 ? 'flex-end' : 'flex-start'}` })));
export const skeletonBlock = (height = 120) => h('div', { class: 'sk', style: `height:${height}px;border-radius:12px`, 'aria-hidden': 'true' });
export const empty = (title, text, action, ic = 'chat') => h('div', { class: 'empty' }, icon(ic), title && h('h3', null, title), text && h('p', null, text), action);
export const errorBox = (err, retry) => h('div', { class: 'empty', role: 'alert' }, icon('alert'), h('h3', null, '불러오지 못했어요'),
  h('p', null, err?.message || String(err)), retry && h('button', { class: 'btn secondary sm', onclick: retry }, icon('refresh'), '다시 시도'));

/* ── 사진 · 영상 크게 보기 ── */
export function lightbox(url, kind = 'image') {
  const prev = document.activeElement;
  const close = () => { box.remove(); document.removeEventListener('keydown', key, true); prev?.focus?.(); };
  const key = e => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  const media = kind === 'video' ? h('video', { src: url, controls: true, autoplay: true, playsinline: true }) : h('img', { src: url, alt: '보낸 사진' });
  const btn = h('button', { class: 'icon-btn', 'aria-label': '닫기', onclick: close }, icon('close'));
  const box = h('div', { class: 'lightbox', role: 'dialog', 'aria-modal': 'true', 'aria-label': kind === 'video' ? '영상 보기' : '사진 보기',
    onclick: e => { if (e.target === box) close(); } }, media, btn);
  document.addEventListener('keydown', key, true);
  document.body.append(box);
  btn.focus();
}

/* ── 켜고 끄는 단추 ── */
export function toggle(label, checked, onChange, desc) {
  const inp = h('input', { type: 'checkbox', role: 'switch', checked, 'aria-label': label, onchange: () => onChange(inp.checked, inp) });
  return h('label', { class: 'list-row', style: 'cursor:pointer' }, h('div', { class: 'mid' }, h('div', { class: 't' }, label), desc && h('div', { class: 's' }, desc)),
    h('span', { class: 'switch' }, inp, h('span')));
}

export function meterBar(pct, level) {
  return h('div', { class: 'meter' + (level === 'bad' ? ' bad' : level === 'warn' ? ' warn' : ''), role: 'meter', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': Math.round(pct) },
    h('i', { style: `width:${Math.max(0, Math.min(100, pct))}%` }));
}
