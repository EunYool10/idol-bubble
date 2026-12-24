/* 팬 · 아티스트가 함께 쓰는 화면: 알림 · 설정 · 이모티콘 만들기 · 환불 상세 · 이의제기 */
import { api, dateText, dateTime, emit, h, icon, S, shortDate, stamp, won, ago } from '../core.js';
import { avatar, confirmBox, dialog, empty, errorBox, promptBox, skeletonBlock, skeletonRows, toast, toggle } from '../ui.js';
import { query } from '../router.js';
import { loadMe, logout, openLink } from '../session.js';
import { passwordRules } from './auth.js';

export const SUB_LABEL = { active: '이용 중', refunded: '환불됨', cancelled: '해지', expired: '만료' };
export const PAY_LABEL = { paid: '결제 완료', refunded: '전액 환불', partially_refunded: '일부 환불' };
export const REFUND_LABEL = { completed: '환불 완료', pending: '처리 중' };
export const APPEAL_LABEL = { pending: ['검토 중', 'warn'], accepted: ['받아들여짐', 'ok'], rejected: ['받아들여지지 않음', 'bad'] };
export const SANCTION_KIND = { auto: '활동 기준 미달 (자동)', manual: '관리자 정지', cascade: '소속사 정지로 함께 정지' };
export const payMethod = m => m === 'test' ? '시험 결제 (실제 돈이 나가지 않음)' : m;

export function subState(s, now = Date.now() / 1000) {
  if (s.status === 'active' && s.started_at > now) return ['예약', 'info'];
  return [SUB_LABEL[s.status] || s.status, s.status === 'active' ? 'ok' : s.status === 'refunded' ? 'bad' : ''];
}
export const status = ([label, tone]) => h('span', { class: 'status' + (tone ? ' ' + tone : '') }, label);

export const kv = rows => h('dl', { class: 'kv' }, rows.filter(Boolean).flatMap(([k, v]) => [h('dt', null, k), h('dd', null, v)]));

/* 페이지 틀: 제목 · (휴대폰) 뒤로 가기 */
export function page(title, { back, actions } = {}) {
  const inner = h('div', { class: 'page-inner view-enter' });
  const el = h('div', { class: 'page' },
    h('div', { class: 'col-head mobile-only' }, back && h('a', { class: 'icon-btn', href: back, 'data-link': '', 'aria-label': '뒤로' }, icon('back')), h('h1', null, title), actions),
    inner);
  inner.append(h('h1', { class: 'page-title pc-only' }, title));
  return { el, inner };
}

/* ───────── 환불 상세 ───────── */
export async function refundDialog(id) {
  let r;
  try { r = (await api('/refunds/' + id)).refund; } catch (e) { return toast(e.message); }
  const s = r.subscription, p = r.payment, sc = r.sanction;
  dialog({
    title: '환불 상세', wide: true, actions: [{ label: '닫기', value: true }],
    body: h('div', { class: 'stack', style: 'gap:16px' },
      h('div', { class: 'stats', style: 'margin:0' },
        h('div', null, h('span', null, '환불 금액'), h('b', null, won(r.amount))),
        h('div', null, h('span', null, '환불 상태'), h('b', null, REFUND_LABEL[r.status] || r.status), h('small', null, stamp(r.completed_at)))),
      kv([
        ['아티스트', r.idol_name],
        ['사유', r.reason],
        s && ['구독 기간', `${dateText(s.started_at)} ~ ${dateText(s.expires_at)}`],
        s && ['구독 상태', SUB_LABEL[s.status] || s.status],
        p && ['결제', `${won(p.amount)} · ${payMethod(p.method)}`],
        p && ['결제 상태', `${PAY_LABEL[p.status] || p.status} · 결제 ${stamp(p.paid_at)}`],
        sc && ['정지 종류', SANCTION_KIND[sc.kind] || sc.kind],
        sc && ['정지 사유', sc.reason],
        sc && ['정지 일시', stamp(sc.created_at)],
        r.cascade && ['함께 정지된 이유', `'${r.cascade.target_name}' 정지: ${r.cascade.reason}`],
      ])),
  });
}

/* ───────── 이의제기 (채팅 제한된 팬 · 정지된 아티스트) ───────── */
export function appealList(appeals) {
  if (!appeals?.length) return null;
  return h('div', { class: 'list' }, appeals.map(a => h('div', { class: 'list-row', style: 'align-items:flex-start' },
    h('div', { class: 'mid' },
      h('div', { class: 's' }, `${stamp(a.created_at)} 보냄`),
      h('div', { class: 'pre', style: 'margin:4px 0' }, a.message),
      a.admin_note && h('div', { class: 'notice-box', style: 'margin-top:8px' }, h('b', null, '운영팀 답변'), h('br'), a.admin_note,
        a.decided_at && h('div', { class: 'hint' }, stamp(a.decided_at)))),
    h('span', { class: 'r' }, status(APPEAL_LABEL[a.status] || [a.status])))));
}
export async function appealDialog(kindText) {
  const msg = await promptBox('이의제기', { label: `${kindText}에 대해 운영팀에 하고 싶은 말`, multiline: true, max: 1000, min: 10,
    hint: '10자 이상 · 운영팀이 확인하고 알림으로 답해요.', ok: '보내기' });
  if (msg == null) return false;
  try { await api('/appeals', { message: msg }); toast('이의제기를 보냈어요'); return true; }
  catch (e) { toast(e.message); return false; }
}

/* ───────── 알림 ───────── */
const NOTI_ICON = { refund: 'refund', sanction: 'ban', warning: 'alert', expiry: 'clock', subscription: 'card', appeal: 'shield' };
export async function notificationsPage(main, { back } = {}) {
  const { el, inner } = page('알림', { back });
  main.replaceChildren(el);
  inner.append(skeletonRows(5));
  let r;
  try { r = await api('/notifications'); }
  catch (e) { inner.replaceChildren(errorBox(e, () => notificationsPage(main, { back }))); return; }
  inner.replaceChildren(h('h1', { class: 'page-title pc-only' }, '알림'));
  if (!r.notifications.length) { inner.append(empty('알림이 없어요', '구독 · 환불 · 활동 기준 소식이 여기에 와요.', null, 'bell')); }
  else inner.append(h('div', { class: 'list' }, r.notifications.map(n => {
    const tag = n.link ? 'button' : 'div';
    return h(tag, { class: 'list-row' + (n.read ? '' : ' unread'), onclick: n.link ? () => openLink(n.link) : null },
      h('span', { style: 'color:var(--text-3)' }, icon(NOTI_ICON[n.kind] || 'bell')),
      h('div', { class: 'mid' }, h('div', { class: 't', style: 'font-weight:500' }, n.text), h('div', { class: 's' }, `${shortDate(n.created_at)} · ${ago(n.created_at)}`)),
      n.link && h('span', { class: 'r' }, icon('next')));
  })), h('p', { class: 'hint', style: 'margin-top:10px' }, '최근 100개까지 보여요. 환불 · 정지 알림은 끌 수 없어요.'));
  if (r.unread) {
    api('/notifications/read', {}).then(() => { S.unread = 0; emit('unread', 0); }).catch(() => {});
  }
}

/* ───────── 설정 ───────── */
export const THEME_COLORS = ['#5546e8', '#8b5cf6', '#d946ef', '#ec4899', '#ef4444', '#f97316', '#eab308', '#22c55e', '#14b8a6', '#0ea5e9'];
export function themeSeg() {
  const cur = localStorage.getItem('pulse_theme') || 'system';
  const opts = [['light', '밝게', 'sun'], ['dark', '어둡게', 'moon'], ['system', '기기 설정', 'gear']];
  const seg = h('div', { class: 'seg', role: 'group', 'aria-label': '화면 밝기' }, opts.map(([k, label, ic]) => h('button', {
    'aria-pressed': String(k === cur), onclick: e => {
      localStorage.setItem('pulse_theme', k);
      const dark = k === 'dark' || (k === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
      document.documentElement.dataset.theme = dark ? 'dark' : 'light';
      seg.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === e.currentTarget)));
    },
  }, icon(ic, 16), label)));
  return seg;
}
matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', e => {
  if ((localStorage.getItem('pulse_theme') || 'system') === 'system') document.documentElement.dataset.theme = e.matches ? 'dark' : 'light';
});

function squareJpeg(file, size = 320) {
  return new Promise((res, rej) => {
    const img = new Image();
    img.onload = () => {
      const s = Math.min(img.width, img.height);
      const c = h('canvas', { width: size, height: size });
      c.getContext('2d').drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, size, size);
      URL.revokeObjectURL(img.src);
      res(c.toDataURL('image/jpeg', 0.88));
    };
    img.onerror = () => rej(new Error('사진을 열 수 없어요.'));
    img.src = URL.createObjectURL(file);
  });
}

export async function settingsPage(main, { back } = {}) {
  const { el, inner } = page('설정', { back });
  main.replaceChildren(el);
  const me = S.me;
  const isIdol = me.role === 'idol';
  const sec = (title, ...kids) => h('section', { class: 'section' }, h('div', { class: 'section-h' }, h('h2', null, title)), ...kids);

  // 프로필
  let avatarData = null;           // null: 그대로 · '': 지우기 · dataURL: 새 사진
  let color = null;
  const preview = h('div');
  const drawPreview = () => preview.replaceChildren(avatar({ name: me.name, avatar: avatarData === '' ? null : avatarData || me.avatar, color: color || me.idol?.color }, 72));
  drawPreview();
  const file = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true, onchange: async () => {
    const f = file.files[0]; file.value = '';
    if (!f) return;
    try { avatarData = await squareJpeg(f); drawPreview(); } catch (e) { toast(e.message); }
  } });
  const name = h('input', { class: 'input', value: me.name, maxlength: 12, disabled: isIdol, 'aria-describedby': 'name-hint' });
  const bio = h('input', { class: 'input', value: me.bio, maxlength: 60, placeholder: '한 줄 소개' });
  let swatches = null;
  if (isIdol) {
    const cur = (await api('/idol/home').catch(() => null))?.idol?.color;
    swatches = h('div', { class: 'swatches', role: 'group', 'aria-label': '테마 색' }, THEME_COLORS.map(c => h('button', {
      class: 'swatch', style: `background:${c}`, 'aria-label': c, 'aria-pressed': String(c === cur),
      onclick: e => { color = c; swatches.querySelectorAll('.swatch').forEach(b => b.setAttribute('aria-pressed', String(b === e.currentTarget))); drawPreview(); },
    })));
  }
  const save = h('button', { class: 'btn', onclick: async () => {
    if (!name.value.trim()) { toast('이름을 입력하세요.'); return name.focus(); }
    save.disabled = true;
    try {
      const body = { name: name.value.trim(), bio: bio.value.trim() };
      if (avatarData !== null) body.avatar = avatarData;
      if (color) body.color = color;
      await api('/profile', body);
      await loadMe();
      avatarData = null; color = null;
      toast('저장했어요');
      emit('profile');
    } catch (e) { toast(e.message); }
    finally { save.disabled = false; }
  } }, '저장');
  inner.append(sec('프로필', h('div', { class: 'card stack', style: 'gap:14px' },
    h('div', { class: 'row', style: 'gap:14px' }, preview, file,
      h('button', { class: 'btn secondary sm', onclick: () => file.click() }, icon('camera'), '사진 바꾸기'),
      h('button', { class: 'btn ghost sm', onclick: () => { avatarData = ''; drawPreview(); } }, '사진 지우기')),
    h('div', { class: 'field' }, h('label', null, isIdol ? '활동명' : '이름'), name,
      h('p', { class: 'hint', id: 'name-hint' }, isIdol ? '활동명은 관리자가 바꿔요.' : '대화방에서 따로 정한 닉네임이 있으면 그 이름이 먼저 보여요.')),
    h('div', { class: 'field' }, h('label', null, '상태 메시지'), bio),
    swatches && h('div', { class: 'field' }, h('label', null, '대화방 테마 색'), swatches),
    h('div', null, save))));

  // 알림
  const prefs = { ...me.prefs };
  const setPref = async (k, v, inp) => {
    if (k === 'browser' && v && window.Notification && Notification.permission !== 'granted') {
      const p = await Notification.requestPermission().catch(() => 'denied');
      if (p !== 'granted') { inp.checked = false; toast('브라우저에서 알림을 허용해야 켤 수 있어요.'); return; }
    }
    try { const r = await api('/settings/notifications', { [k]: v }); Object.assign(prefs, r.prefs); S.me.prefs = r.prefs; }
    catch (e) { inp.checked = !v; toast(e.message); }
  };
  const t = (k, label, desc) => toggle(label, prefs[k], (v, inp) => setPref(k, v, inp), desc);
  inner.append(sec('알림', h('div', { class: 'list' },
    t('messages', isIdol ? '팬 답장 알림' : '새 메시지 알림', '화면을 보고 있을 때 아래에 짧게 알려 줘요.'),
    isIdol ? t('warnings', '활동 기준 경고', '정지까지 48시간 · 24시간 남았을 때 알려 줘요.') : t('expiry', '구독 만료 알림', '이용권이 끝나기 3일 전 · 1일 전에 알려 줘요.'),
    t('sound', '알림 소리'),
    window.Notification && t('browser', '브라우저 알림', '다른 탭을 보고 있을 때도 알려 줘요.')),
  h('p', { class: 'hint', style: 'margin-top:8px' }, '환불 · 정지 · 이의제기 결과 알림은 끌 수 없어요.')));

  inner.append(sec('화면', h('div', { class: 'card row', style: 'justify-content:space-between;gap:12px;flex-wrap:wrap' }, h('span', null, '밝기'), themeSeg())));

  // 보안 (관리자가 다른 화면을 보는 중에는 숨김)
  if (!me.acting) {
    const box = h('div', { class: 'stack', style: 'gap:14px' });
    if (me.has_password) {
      const cur = h('input', { class: 'input', type: 'password', autocomplete: 'current-password', maxlength: 128 });
      const nw = h('input', { class: 'input', type: 'password', autocomplete: 'new-password', maxlength: 128 });
      const nw2 = h('input', { class: 'input', type: 'password', autocomplete: 'new-password', maxlength: 128 });
      const rules = passwordRules(() => nw.value, () => me.username);
      nw.addEventListener('input', rules.sync);
      const btn = h('button', { class: 'btn secondary', onclick: async () => {
        if (!cur.value) return cur.focus();
        if (!rules.sync()) { toast('새 비밀번호 규칙을 모두 맞춰 주세요.'); return nw.focus(); }
        if (nw.value !== nw2.value) { toast('새 비밀번호가 서로 달라요.'); return nw2.focus(); }
        btn.disabled = true;
        try { await api('/password', { current: cur.value, new: nw.value }); cur.value = nw.value = nw2.value = ''; rules.sync(); toast('비밀번호를 바꿨어요. 다른 기기는 로그아웃됐어요.'); loadSessions(); }
        catch (e) { toast(e.message); }
        finally { btn.disabled = false; }
      } }, '비밀번호 바꾸기');
      box.append(h('div', { class: 'card stack', style: 'gap:12px' }, h('b', null, '비밀번호'),
        h('div', { class: 'field' }, h('label', null, '지금 비밀번호'), cur),
        h('div', { class: 'field' }, h('label', null, '새 비밀번호'), nw, rules.el),
        h('div', { class: 'field' }, h('label', null, '새 비밀번호 확인'), nw2), h('div', null, btn)));
    }
    const sess = h('div', { class: 'list' }, skeletonRows(2));
    async function loadSessions() {
      try {
        const r = await api('/sessions');
        sess.replaceChildren(...r.sessions.map(s => h('div', { class: 'list-row' }, icon('lock'),
          h('div', { class: 'mid' }, h('div', { class: 't' }, s.device, s.current && h('span', { class: 'label-tag', style: 'margin-left:6px' }, '지금 이 기기')),
            h('div', { class: 's' }, `로그인 ${dateTime(s.created_at)} · 마지막 사용 ${ago(s.last_seen_at)}`)))));
      } catch (e) { sess.replaceChildren(errorBox(e)); }
    }
    loadSessions();
    box.append(h('div', { class: 'stack', style: 'gap:8px' }, h('b', null, '로그인한 기기'), sess,
      h('div', { class: 'row', style: 'gap:8px;flex-wrap:wrap' },
        h('button', { class: 'btn secondary sm', onclick: async () => {
          if (!await confirmBox('다른 기기 로그아웃', '이 기기만 남기고 다른 기기에서 모두 로그아웃해요.', '로그아웃')) return;
          try { await api('/logout-all', {}); toast('다른 기기에서 로그아웃했어요'); loadSessions(); } catch (e) { toast(e.message); }
        } }, '다른 기기 모두 로그아웃'),
        h('button', { class: 'btn danger-line sm', onclick: () => logout() }, icon('logout'), '이 기기 로그아웃'))));
    inner.append(sec('계정 · 보안', box));
  }
  inner.append(h('p', { class: 'hint' }, `아이디 ${me.username}${me.provider !== 'local' ? ` · ${{ kakao: '카카오', naver: '네이버', google: 'Google' }[me.provider] || me.provider} 로그인` : ''}`));
}

/* ───────── 이모티콘 만들기 ───────── */
const PEN_COLORS = ['#16161a', '#ffffff', '#ef4444', '#f97316', '#eab308', '#22c55e', '#0ea5e9', '#5546e8', '#ec4899', '#8b5a2b'];
export async function studioPage(main, { back } = {}) {
  const ret = query().back || back || '/';
  const { el, inner } = page('이모티콘 만들기', { back: ret });
  main.replaceChildren(el);
  const SIZE = 480;
  const canvas = h('canvas', { width: SIZE, height: SIZE, 'aria-label': '그림판' });
  const ctx = canvas.getContext('2d');
  ctx.lineCap = ctx.lineJoin = 'round';
  let tool = 'pen', colorV = PEN_COLORS[0], width = 10;
  const history = [];
  const snap = () => { history.push(ctx.getImageData(0, 0, SIZE, SIZE)); if (history.length > 30) history.shift(); };
  const pos = e => { const r = canvas.getBoundingClientRect(); return [(e.clientX - r.left) * SIZE / r.width, (e.clientY - r.top) * SIZE / r.height]; };
  let drawing = false, last = null;
  canvas.addEventListener('pointerdown', async e => {
    const [x, y] = pos(e);
    if (tool === 'text') {
      const t = await promptBox('글자 넣기', { max: 12, label: '넣을 글자' });
      if (!t) return;
      snap();
      ctx.globalCompositeOperation = 'source-over';
      ctx.fillStyle = colorV; ctx.font = `800 ${width * 5 + 20}px Pretendard, sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(t, x, y);
      return;
    }
    if (tool === 'heart') {
      snap();
      ctx.globalCompositeOperation = 'source-over';
      const s = width * 4 + 24;
      ctx.fillStyle = colorV;
      ctx.beginPath();
      ctx.moveTo(x, y + s * 0.35);
      ctx.bezierCurveTo(x - s, y - s * 0.3, x - s * 0.45, y - s, x, y - s * 0.45);
      ctx.bezierCurveTo(x + s * 0.45, y - s, x + s, y - s * 0.3, x, y + s * 0.35);
      ctx.fill();
      return;
    }
    snap();
    drawing = true; last = [x, y];
    canvas.setPointerCapture(e.pointerId);
    stroke(x, y);
  });
  canvas.addEventListener('pointermove', e => { if (drawing) { const [x, y] = pos(e); stroke(x, y); } });
  const end = () => { drawing = false; last = null; };
  canvas.addEventListener('pointerup', end);
  canvas.addEventListener('pointercancel', end);
  function stroke(x, y) {
    ctx.globalCompositeOperation = tool === 'eraser' ? 'destination-out' : 'source-over';
    ctx.strokeStyle = colorV; ctx.lineWidth = tool === 'eraser' ? width * 2.5 : width;
    ctx.beginPath(); ctx.moveTo(last[0], last[1]); ctx.lineTo(x, y); ctx.stroke();
    last = [x, y];
  }
  const tools = [['pen', '펜', 'pen'], ['eraser', '지우개', 'eraser'], ['text', '글자', 'text'], ['heart', '하트', 'heart']];
  const toolRow = h('div', { class: 'tool-row', role: 'group', 'aria-label': '도구' }, tools.map(([k, label, ic]) => h('button', {
    class: 'tool', 'aria-pressed': String(k === tool), onclick: e => { tool = k; toolRow.querySelectorAll('.tool').forEach(b => b.setAttribute('aria-pressed', String(b === e.currentTarget))); },
  }, icon(ic, 16), label)));
  const sw = h('div', { class: 'swatches', role: 'group', 'aria-label': '색' }, PEN_COLORS.map(c => h('button', {
    class: 'swatch', style: `background:${c}`, 'aria-label': c, 'aria-pressed': String(c === colorV),
    onclick: e => { colorV = c; sw.querySelectorAll('.swatch').forEach(b => b.setAttribute('aria-pressed', String(b === e.currentTarget))); },
  })));
  const size = h('input', { type: 'range', min: 2, max: 40, value: width, 'aria-label': '굵기', oninput: () => { width = +size.value; } });
  const photo = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: () => {
    const f = photo.files[0]; photo.value = '';
    if (!f) return;
    const img = new Image();
    img.onload = () => {
      snap();
      const k = Math.min(SIZE / img.width, SIZE / img.height);
      ctx.globalCompositeOperation = 'source-over';
      ctx.drawImage(img, (SIZE - img.width * k) / 2, (SIZE - img.height * k) / 2, img.width * k, img.height * k);
      URL.revokeObjectURL(img.src);
    };
    img.src = URL.createObjectURL(f);
  } });
  const nameIn = h('input', { class: 'input', maxlength: 20, placeholder: '이름 (예: 하트 뿅)', 'aria-label': '이모티콘 이름' });
  const mine = h('div', { class: 'emo-grid' }, skeletonBlock(84));
  const saveBtn = h('button', { class: 'btn', onclick: async () => {
    const out = h('canvas', { width: 240, height: 240 });
    out.getContext('2d').drawImage(canvas, 0, 0, 240, 240);
    const data = out.toDataURL('image/png');
    const blank = !ctx.getImageData(0, 0, SIZE, SIZE).data.some((v, i) => i % 4 === 3 && v);
    if (blank) return toast('먼저 그림을 그려 주세요.');
    saveBtn.disabled = true;
    try {
      await api('/emoticons', { name: nameIn.value.trim(), image: data });
      ctx.clearRect(0, 0, SIZE, SIZE); history.length = 0; nameIn.value = '';
      toast('저장했어요. 대화방 입력창의 이모티콘 단추에서 보낼 수 있어요.');
      loadMine();
    } catch (e) { toast(e.message); }
    finally { saveBtn.disabled = false; }
  } }, '저장');
  async function loadMine() {
    try {
      const r = await api('/emoticons');
      if (!r.emoticons.length) return mine.replaceChildren(h('p', { class: 'hint' }, '아직 만든 이모티콘이 없어요.'));
      mine.replaceChildren(...r.emoticons.map(e => h('div', null, h('img', { src: e.url, alt: e.name, title: e.name }),
        h('button', { class: 'icon-btn', 'aria-label': `${e.name} 지우기`, onclick: async () => {
          if (!await confirmBox('이모티콘 지우기', `'${e.name}'을(를) 지울까요? 이미 보낸 메시지는 그대로 남아요.`, '지우기', { danger: true })) return;
          try { await api(`/emoticons/${e.id}/delete`, {}); loadMine(); } catch (x) { toast(x.message); }
        } }, icon('close', 14)))));
    } catch (e) { mine.replaceChildren(errorBox(e, loadMine)); }
  }
  loadMine();
  inner.append(h('div', { class: 'studio' },
    h('div', { class: 'stack', style: 'gap:10px' }, h('div', { class: 'canvas-box' }, canvas),
      h('div', { class: 'row', style: 'gap:6px;flex-wrap:wrap' },
        h('button', { class: 'btn secondary sm', onclick: () => { const d = history.pop(); if (d) ctx.putImageData(d, 0, 0); } }, icon('undo'), '되돌리기'),
        h('button', { class: 'btn secondary sm', onclick: () => { snap(); ctx.clearRect(0, 0, SIZE, SIZE); } }, icon('trash'), '모두 지우기'),
        photo, h('button', { class: 'btn secondary sm', onclick: () => photo.click() }, icon('image'), '사진 불러오기'))),
    h('div', { class: 'stack', style: 'gap:16px' },
      h('div', { class: 'field' }, h('label', { class: 'label' }, '도구'), toolRow),
      h('div', { class: 'field' }, h('label', { class: 'label' }, '색'), sw),
      h('div', { class: 'field' }, h('label', { class: 'label' }, '굵기 · 크기'), size),
      h('div', { class: 'field' }, h('label', { class: 'label' }, '이름'), nameIn),
      h('div', { class: 'row', style: 'gap:8px' }, saveBtn, h('a', { class: 'btn ghost', href: ret, 'data-link': '' }, '돌아가기')),
      h('div', { class: 'section-h', style: 'margin-top:8px' }, h('h2', null, '내 이모티콘')), mine)));
}
