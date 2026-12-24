/* 관리자: 대시보드 · 아티스트 · 소속사 · 회원 · 구독·결제 · 메시지 · 제재·이의제기 · 기록 · 정책·도구
   숫자는 모두 서버 DB 값이다. 바꾸는 작업은 서버가 감사 기록에 남긴다. */
import { ago, api, dateText, download, h, icon, left, on, S, stamp, won } from '../core.js';
import { avatar, confirmBox, dialog, errorBox, meterBar, promptBox, skeletonBlock, skeletonRows, toast } from '../ui.js';
import { navigate } from '../router.js';
import { afterLogin, logout } from '../session.js';
import { kv, PAY_LABEL, refundDialog, SANCTION_KIND, settingsPage, status, SUB_LABEL, THEME_COLORS, APPEAL_LABEL } from './common.js';
import { passwordRules } from './auth.js';

const TABS = [
  ['', '대시보드', 'grid'], ['artists', '아티스트', 'megaphone'], ['agencies', '소속사', 'building'], ['users', '회원', 'users'],
  ['billing', '구독 · 결제', 'card'], ['messages', '메시지', 'chat'], ['sanctions', '제재 · 이의제기', 'shield'], ['audit', '기록', 'list'],
  ['settings', '정책 · 도구', 'gear'], ['account', '내 계정', 'user'],
];
const MODE = { production: '운영', demo: '시연', development: '개발' };
const RISK = { safe: ['기준 충족', 'ok'], short: ['글자 부족', 'warn'], warning: ['48시간 안 정지', 'bad'], danger: ['24시간 안 정지', 'bad'] };

export function mount(stage) {
  const st = { ov: null, tab: '' };
  const counts = {};
  const nav = h('nav', { class: 'adm-nav', 'aria-label': '관리자 메뉴' }, TABS.map(([k, label, ic]) => {
    counts[k] = h('span', { class: 'count', hidden: true });
    return h('a', { href: '/admin' + (k ? '/' + k : ''), 'data-link': '', dataset: { tab: k }, onclick: () => { el.dataset.nav = 'closed'; } }, icon(ic, 18), label, counts[k]);
  }));
  const meBox = h('div', { class: 'adm-me' });
  const side = h('aside', { class: 'adm-side' }, h('div', { class: 'adm-brand' }, h('div', { class: 'wordmark' }, h('i', null, icon('pulse'))),
    h('div', null, h('b', null, 'Pulse 관리자'), h('span', { class: 'mode' }, ''))), nav, meBox);
  const mainEl = h('main', { class: 'adm-main', id: 'main', tabindex: '-1' });
  const topBar = h('div', { class: 'adm-mobile-top' }, h('button', { class: 'icon-btn', 'aria-label': '메뉴 열기', onclick: () => { el.dataset.nav = el.dataset.nav === 'open' ? 'closed' : 'open'; } }, icon('menu')), h('b', null, 'Pulse 관리자'));
  const el = h('div', { class: 'adm', dataset: { nav: 'closed' } }, side, h('div', { style: 'min-width:0;min-height:0;display:flex;flex-direction:column' }, topBar, mainEl));
  el.addEventListener('mousedown', e => { if (el.dataset.nav === 'open' && !side.contains(e.target) && !topBar.contains(e.target)) el.dataset.nav = 'closed'; });
  stage.append(el);

  function drawMe() {
    meBox.replaceChildren(avatar(S.me, 34), h('div', { class: 'grow' }, h('b', null, S.me.name), h('span', null, S.me.username)),
      h('button', { class: 'icon-btn', 'aria-label': '로그아웃', title: '로그아웃', onclick: () => logout() }, icon('logout')));
  }
  drawMe();

  async function overview(force) {
    if (st.ov && !force) return st.ov;
    st.ov = await api('/admin/overview');
    const s = st.ov.stats;
    setCount('sanctions', s.appeals_pending);
    setCount('artists', s.at_risk);
    side.querySelector('.mode').textContent = `${MODE[st.ov.mode] || st.ov.mode} 모드 · ${st.ov.db === 'postgres' ? 'PostgreSQL' : 'SQLite'}`;
    return st.ov;
  }
  const setCount = (k, n) => { counts[k].hidden = !n; counts[k].textContent = n; };

  /* 공통 틀 */
  function frame(title, sub, ...right) {
    const body = h('div', { class: 'adm-body view-enter' });
    mainEl.replaceChildren(h('div', { class: 'adm-head' }, h('div', null, h('h1', null, title), h('p', null, sub || '')), h('div', { class: 'r' }, ...right)), body);
    mainEl.scrollTop = 0;
    return body;
  }
  const refreshBtn = fn => h('button', { class: 'btn secondary sm', onclick: fn }, icon('refresh'), '새로 고침');
  const card = (title, sub, ...kids) => h('section', { class: 'card' }, h('div', { class: 'card-h' }, h('h2', null, title), sub && h('span', { class: 'muted' }, sub)), ...kids);
  const loadingBody = body => body.replaceChildren(h('div', { class: 'kpis' }, [1, 2, 3, 4].map(() => skeletonBlock(86))), skeletonBlock(260));
  async function guard(body, fn, retry) {
    try { await fn(); } catch (e) { body.replaceChildren(errorBox(e, retry)); }
  }

  /* ───────── 대시보드 ───────── */
  async function dashboard() {
    const body = frame('대시보드', '', refreshBtn(() => { st.ov = null; dashboard(); }));
    loadingBody(body);
    await guard(body, async () => {
      const o = await overview(true), s = o.stats, t = o.trend;
      mainEl.querySelector('.adm-head p').textContent = `${stamp(o.now)} 기준${o.offset_days ? ` · 시험 시간 +${o.offset_days}일` : ''}`;
      const delta = (cur, prev, money) => {
        if (!prev && !cur) return h('small', null, '지난주와 같음');
        const d = cur - prev, pct = prev ? Math.round(d / prev * 100) : null;
        return h('small', { class: d > 0 ? 'up' : d < 0 ? 'down' : '' }, `최근 7일 ${money ? won(cur) : cur.toLocaleString()} · 지난주보다 ${d >= 0 ? '+' : ''}${money ? won(d) : d.toLocaleString()}${pct != null ? ` (${pct >= 0 ? '+' : ''}${pct}%)` : ''}`);
      };
      const kpi = (label, value, small) => h('div', { class: 'kpi' }, h('span', null, label), h('b', null, value), small);
      const active = o.idols.filter(i => i.status === 'active');
      const risky = active.filter(i => i.activity.risk !== 'safe').sort((a, b) => a.activity.deadline - b.activity.deadline);
      body.replaceChildren(
        h('div', { class: 'kpis' },
          kpi('전체 회원', `${s.fans.toLocaleString()}명`, h('small', null, `시연 방문 ${s.demo_visitors.toLocaleString()}명 따로 · 최근 7일 가입 ${t.signups_7d}명`)),
          kpi('활동 중 아티스트', `${s.idols_active}명`, h('small', null, `정지 ${s.idols_banned}명 · 정지 소속사 ${s.agencies_banned}곳`)),
          kpi('이용 중 구독', `${s.active_subs.toLocaleString()}건`, h('small', null, `구독자 ${s.subscribers.toLocaleString()}명 · 누적 ${s.subs_total.toLocaleString()}건`)),
          kpi('누적 결제', won(s.sales_total), delta(t.sales_7d, t.sales_prev_7d, true)),
          kpi('누적 환불', won(s.refunded), h('small', null, `${s.refund_count.toLocaleString()}건 · 최근 7일 ${won(t.refunds_7d)}`)),
          kpi('순매출', won(s.net_sales), h('small', null, `이용 중 구독료 ${won(s.revenue)}`)),
          kpi('최근 24시간 메시지', `${s.messages_today.toLocaleString()}개`, delta(t.msgs_7d, t.msgs_prev_7d)),
          kpi('검토할 이의제기', `${s.appeals_pending}건`, h('small', null, `채팅 제한 중 ${s.muted_now}명 · 7일 욕설 ${s.profanity_7d}건`))),
        h('div', { class: 'cols' },
          card('결제 · 환불', '최근 14일 · 하루 금액', barChart(o.daily, [['sales', '결제'], ['refund_amount', '환불']], won)),
          card('메시지', '최근 14일 · 하루 개수 (자동 답장 제외)', barChart(o.daily, [['idol_msgs', '아티스트'], ['fan_msgs', '팬 답장']], n => `${n.toLocaleString()}개`))),
        h('div', { class: 'cols' },
          card('정지 위험 아티스트', `${risky.length}명`, risky.length ? h('div', null, risky.slice(0, 8).map(i => {
            const a = i.activity;
            return h('div', { class: 'risk-row' }, avatar(i, 32), h('div', { class: 'grow' }, h('b', null, i.name), h('div', { class: 'muted small' }, i.agency ? i.agency.name : '개인')),
              meterBar(a.chars_7d / a.min_chars * 100, a.risk === 'short' ? 'warn' : 'bad'),
              h('span', { class: 'num small', style: 'width:84px;text-align:right' }, `${a.chars_7d}/${a.min_chars}자`),
              h('span', { class: 'num small', style: 'width:118px;text-align:right;white-space:nowrap' }, `정지까지 ${left(a.deadline - o.now)}`));
          }), risky.length > 8 && h('a', { href: '/admin/artists', 'data-link': '', class: 'small' }, `${risky.length - 8}명 더 보기`))
            : h('p', { class: 'hint' }, '모든 아티스트가 활동 기준을 채웠어요.')),
          card('검토할 이의제기', `${o.appeals.length}건`, o.appeals.length ? h('div', null, o.appeals.map(a => h('div', { class: 'risk-row' },
            h('div', { class: 'grow' }, h('b', null, a.who), h('span', { class: 'muted small' }, ` · ${a.target === 'ban' ? '정지' : '채팅 제한'} · ${ago(a.created_at, o.now)}`),
              h('div', { class: 'small ellipsis', style: 'max-width:420px' }, a.message)),
            h('button', { class: 'btn secondary sm', onclick: () => decide(a, dashboard) }, '처리')))) : h('p', { class: 'hint' }, '검토할 이의제기가 없어요.'))),
        h('div', { class: 'cols' },
          card('최근 관리자 작업', '', timeline(o.admin_actions.map(a => [a.created_at, h('span', null, h('b', null, a.actor || '-'), ' ', a.text)])),
            h('a', { href: '/admin/audit', 'data-link': '', class: 'small' }, '전체 기록 보기')),
          card('최근 메시지', '', timeline(o.recent_messages.map(m => [m.created_at, h('span', null, h('b', null, m.sender === 'idol' ? m.idol : `${m.who || '팬'} → ${m.idol}`), ' ',
            h('span', { class: m.deleted ? 'muted' : '' }, m.deleted ? (m.deleted_by === 'admin' ? '(관리자가 가림)' : '(삭제됨)') : msgText(m)))])),
          h('a', { href: '/admin/messages', 'data-link': '', class: 'small' }, '메시지 더 보기'))));
    }, dashboard);
  }
  const msgText = m => ({ image: '(사진)', video: '(영상)', voice: '(음성 메시지)', emoticon: '(이모티콘)' })[m.kind] || m.content;
  const timeline = rows => rows.length ? h('div', { class: 'tl' }, rows.map(([ts, node]) => h('div', null, h('time', null, stamp(ts).slice(5)), node))) : h('p', { class: 'hint' }, '아직 없어요.');

  /* 막대 그래프: 두 계열 · 날짜별 · 마우스를 올리면 값 · 표로 보기 */
  function barChart(daily, series, fmt) {
    const W = 640, H = 220, pl = 52, pr = 8, pt = 10, pb = 26;
    const n = daily.length, band = (W - pl - pr) / n;
    const bw = Math.min(24, (band - 10) / 2);
    let max = Math.max(1, ...daily.flatMap(d => series.map(([k]) => d[k])));
    const mag = 10 ** Math.floor(Math.log10(max)), step = [1, 2, 2.5, 5, 10].map(x => x * mag).find(x => max / x <= 4) || mag * 10;
    max = Math.ceil(max / step) * step;
    const y = v => pt + (H - pt - pb) * (1 - v / max);
    const NS = 'http://www.w3.org/2000/svg';
    const sv = (tag, attrs, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); kids.forEach(c => c && e.append(c)); return e; };
    const bar = (x, v, cls) => {
      const top = y(v), base = y(0), hgt = base - top;
      if (hgt <= 0) return null;
      const r = Math.min(4, hgt, bw / 2);
      return sv('path', { class: cls, d: `M${x},${base}V${top + r}Q${x},${top} ${x + r},${top}H${x + bw - r}Q${x + bw},${top} ${x + bw},${top + r}V${base}Z` });
    };
    const svg = sv('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${series.map(s => s[1]).join(', ')} 막대 그래프. 자세한 값은 표로 보기에서 볼 수 있어요.` });
    for (let v = 0; v <= max; v += step) {
      svg.append(sv('line', { class: 'grid', x1: pl, x2: W - pr, y1: y(v), y2: y(v) }),
        sv('text', { class: 'ax', x: pl - 6, y: y(v) + 3.5, 'text-anchor': 'end' }, document.createTextNode(short(v))));
    }
    const tip = h('div', { class: 'chart-tip', role: 'presentation' });
    const wrap = h('div', { class: 'chart' }, svg, tip);
    daily.forEach((d, k) => {
      const x0 = pl + band * k, cx = x0 + band / 2;
      series.forEach(([key], j) => { const b = bar(cx - bw - 1 + j * (bw + 2), d[key], 's' + (j + 1)); if (b) svg.append(b); });
      if (k % 2 === n % 2 || n <= 8) svg.append(sv('text', { class: 'ax', x: cx, y: H - 8, 'text-anchor': 'middle' }, document.createTextNode(d.date.slice(5).replace('-', '/'))));
      const hit = sv('rect', { class: 'hit', x: x0, y: pt, width: band, height: H - pt - pb });
      hit.addEventListener('mouseenter', () => {
        hit.classList.add('on');
        tip.replaceChildren(h('b', null, d.date), ...series.map(([key, label], j) => h('div', null, h('i', { class: 's' + (j + 1) }), `${label} ${fmt(d[key])}`)));
        tip.style.display = 'block';
        const r = wrap.getBoundingClientRect(), sx = r.width / W;
        const tx = (x0 + band) * sx + 8;
        tip.style.left = (tx + tip.offsetWidth > r.width ? x0 * sx - tip.offsetWidth - 8 : tx) + 'px';
      });
      hit.addEventListener('mouseleave', () => { hit.classList.remove('on'); tip.style.display = 'none'; });
      svg.append(hit);
    });
    const table = h('div', { class: 'table-wrap', hidden: true, style: 'margin-top:8px;max-height:260px;overflow:auto' }, h('table', { class: 't' },
      h('thead', null, h('tr', null, h('th', null, '날짜'), series.map(([, label]) => h('th', { class: 'n' }, label)))),
      h('tbody', null, daily.map(d => h('tr', null, h('td', null, d.date), series.map(([k]) => h('td', { class: 'n' }, fmt(d[k]))))))));
    const tbtn = h('button', { class: 'link-btn small', 'aria-expanded': 'false', onclick: () => { table.hidden = !table.hidden; tbtn.setAttribute('aria-expanded', String(!table.hidden)); tbtn.textContent = table.hidden ? '표로 보기' : '표 닫기'; } }, '표로 보기');
    return h('div', null, h('div', { class: 'legend' }, series.map(([, label], j) => h('span', null, h('i', { class: 's' + (j + 1) }), label)), h('span', { class: 'grow' }), tbtn), wrap, table);
  }
  const short = v => v >= 1e8 ? `${+(v / 1e8).toFixed(1)}억` : v >= 1e4 ? `${+(v / 1e4).toFixed(1)}만` : v.toLocaleString();

  /* 표: 정렬 · 검색 · CSV · 더 보기 */
  function dataTable({ columns, rows, search, name, pageSize = 50, rowClass, emptyText = '내용이 없어요.' }) {
    let sortK = null, dir = 1, q = '', limit = pageSize;
    const tbody = h('tbody');
    const more = h('div', { class: 'dt-more' });
    const info = h('span', { class: 'muted small' });
    const heads = columns.map((c, k) => h('th', {
      class: (c.num ? 'n ' : '') + (c.sort !== false ? 'sortable' : ''), scope: 'col', 'aria-sort': 'none', tabindex: c.sort !== false ? '0' : null,
      onclick: () => c.sort !== false && sortBy(k), onkeydown: e => { if (e.key === 'Enter' && c.sort !== false) sortBy(k); },
    }, c.label));
    const val = (c, r) => c.value ? c.value(r) : r[c.key];
    function sortBy(k) { dir = sortK === k ? -dir : (columns[k].num ? -1 : 1); sortK = k; heads.forEach((th, i) => th.setAttribute('aria-sort', i === k ? (dir > 0 ? 'ascending' : 'descending') : 'none')); draw(); }
    function list() {
      let out = rows;
      if (q) out = out.filter(r => search.some(k => String(typeof k === 'function' ? k(r) : r[k] ?? '').toLowerCase().includes(q)));
      if (sortK != null) {
        const c = columns[sortK];
        out = [...out].sort((a, b) => { const x = val(c, a), y2 = val(c, b); return (x == null) - (y2 == null) || (x > y2 ? 1 : x < y2 ? -1 : 0) * dir; });
      }
      return out;
    }
    function draw() {
      const all = list();
      info.textContent = `${all.length.toLocaleString()}건`;
      tbody.replaceChildren(...(all.length ? all.slice(0, limit).map(r => h('tr', { class: rowClass?.(r) || null }, columns.map(c => h('td', { class: (c.num ? 'n' : '') + (c.wrap ? ' wrap' : '') }, c.render ? c.render(r) : r[c.key] ?? '-'))))
        : [h('tr', null, h('td', { colspan: columns.length, style: 'text-align:center;color:var(--text-3);padding:24px' }, emptyText))]));
      more.replaceChildren(all.length > limit ? h('button', { class: 'btn secondary sm', onclick: () => { limit += pageSize; draw(); } }, `더 보기 (${(all.length - limit).toLocaleString()}건 남음)`) : '');
    }
    const csv = () => {
      const esc = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
      const lines = [columns.map(c => esc(c.label)).join(',')].concat(list().map(r => columns.map(c => esc(c.csv ? c.csv(r) : val(c, r))).join(',')));
      download(`${name}_${new Date().toISOString().slice(0, 10)}.csv`, new Blob(['\ufeff' + lines.join('\n')], { type: 'text/csv;charset=utf-8' }));
    };
    draw();
    return h('div', null, h('div', { class: 'dt-tools' },
      search && h('input', { class: 'input', type: 'search', placeholder: '검색', 'aria-label': `${name} 검색`, oninput: e => { q = e.target.value.trim().toLowerCase(); limit = pageSize; draw(); } }),
      info, h('span', { class: 'grow' }), h('button', { class: 'btn ghost sm', onclick: csv }, icon('download'), 'CSV')),
    h('div', { class: 'table-wrap' }, h('table', { class: 't' }, h('thead', null, h('tr', null, heads)), tbody)), more);
  }
  const who = (o, sub, size = 28) => h('div', { class: 'who' }, avatar(o, size), h('div', null, o.name, sub && h('small', null, sub)));

  /* ───────── 아티스트 ───────── */
  async function artists() {
    const body = frame('아티스트', '활동 기준 · 매출 · 정지', h('button', { class: 'btn sm', onclick: newArtist }, icon('plus'), '아티스트 등록'), refreshBtn(() => { st.ov = null; artists(); }));
    loadingBody(body);
    await guard(body, async () => {
      const o = await overview(true);
      const p = o.policy;
      body.replaceChildren(dataTable({
        name: '아티스트', rows: o.idols, search: ['name', 'login_id', r => r.agency?.name], rowClass: r => r.status !== 'active' ? 'gone' : '',
        columns: [
          { label: '아티스트', value: r => r.name, render: r => who(r, r.login_id), csv: r => `${r.name} (${r.login_id})` },
          { label: '소속사', value: r => r.agency?.name || '', render: r => r.agency ? r.agency.name : '개인' },
          { label: '상태', value: r => r.status === 'active' ? ['danger', 'warning', 'short', 'safe'].indexOf(r.activity.risk) : 9,
            render: r => r.status === 'active' ? status(RISK[r.activity.risk]) : status(['정지', 'bad']), csv: r => r.status === 'active' ? RISK[r.activity.risk][0] : '정지' },
          { label: `${p.window_days}일 글자`, num: true, value: r => r.activity?.chars_7d ?? -1, render: r => r.activity ? `${r.activity.chars_7d.toLocaleString()} / ${r.activity.min_chars}` : '-' },
          { label: '정지까지', num: true, value: r => r.activity ? r.activity.deadline : Infinity, render: r => r.status !== 'active' ? (r.banned_at ? dateText(r.banned_at) + ' 정지' : '-') : left(r.activity.deadline - o.now) },
          { label: '구독자', num: true, key: 'subscribers', render: r => r.subscribers.toLocaleString() },
          { label: '누적 결제', num: true, value: r => r.stats.revenue_total, render: r => won(r.stats.revenue_total) },
          { label: '환불', num: true, value: r => r.stats.refunded, render: r => won(r.stats.refunded) },
          { label: '7일 팬 답장', num: true, value: r => r.stats.fan_msgs_7d, render: r => `${r.stats.fan_msgs_7d} (${r.stats.active_fans_7d}명)` },
          { label: '마지막 글', num: true, value: r => r.stats.last_idol_msg || 0, render: r => ago(r.stats.last_idol_msg, o.now) },
          { label: '', sort: false, csv: () => '', render: r => h('div', { class: 'row', style: 'gap:4px;justify-content:flex-end' },
            r.status === 'active' && h('button', { class: 'btn ghost sm', title: '이 아티스트 화면으로 보기', onclick: () => switchTo(r.id) }, icon('eye', 16), '보기'),
            h('button', { class: 'btn ghost sm', onclick: () => idolPhoto(r) }, '사진'),
            r.status === 'active' ? h('button', { class: 'btn danger-line sm', onclick: () => banIdol(r) }, '정지')
              : h('button', { class: 'btn secondary sm', onclick: () => unbanIdol(r) }, '정지 해제')) },
        ],
      }));
    }, artists);
  }
  async function newArtist() {
    const nameI = h('input', { class: 'input', maxlength: 20 });
    const login = h('input', { class: 'input', maxlength: 20, autocapitalize: 'off', spellcheck: 'false', autocomplete: 'off' });
    const pw = h('input', { class: 'input', type: 'password', maxlength: 128, autocomplete: 'new-password' });
    const rules = passwordRules(() => pw.value, () => login.value.trim());
    pw.addEventListener('input', rules.sync); login.addEventListener('input', rules.sync);
    const agency = h('input', { class: 'input', maxlength: 30, placeholder: '비워 두면 개인 활동', list: 'agency-list' });
    const price = h('input', { class: 'input', type: 'number', min: 0, max: 1000000, step: 100, value: 4500 });
    let color = THEME_COLORS[0];
    const sw = h('div', { class: 'swatches' }, THEME_COLORS.map(c => h('button', { type: 'button', class: 'swatch', style: `background:${c}`, 'aria-label': c, 'aria-pressed': String(c === color),
      onclick: e => { color = c; sw.querySelectorAll('.swatch').forEach(b => b.setAttribute('aria-pressed', String(b === e.currentTarget))); } })));
    const f = (label, input, hint) => h('div', { class: 'field' }, h('label', null, label), input, hint && h('p', { class: 'hint' }, hint));
    const err = h('p', { class: 'hint bad', role: 'alert' });
    const ok = await dialog({
      title: '아티스트 등록', wide: true,
      body: h('div', { class: 'stack', style: 'gap:12px' },
        h('datalist', { id: 'agency-list' }, (st.ov?.agencies || []).filter(a => a.status === 'active').map(a => h('option', { value: a.name }))),
        f('활동명', nameI), f('로그인 ID', login, '영문 · 숫자 · _ 3~20자'), f('처음 비밀번호', pw, null), rules.el,
        f('소속사', agency, '같은 소속사의 아티스트가 정지되면 소속사 전체가 함께 정지돼요.'), f('구독료 (원)', price), f('테마 색', sw), err),
      actions: [{ label: '취소', value: false }, { label: '등록', value: true, check: async () => {
        err.textContent = '';
        try {
          await api('/admin/idols', { name: nameI.value.trim(), login_id: login.value.trim(), password: pw.value, agency: agency.value.trim(), price: +price.value || 0, color });
          return true;
        } catch (e) { err.textContent = e.message; return false; }
      } }],
    });
    if (ok) { toast('아티스트를 등록했어요'); st.ov = null; artists(); }
  }
  async function idolPhoto(r) {
    const file = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp' });
    const choice = await dialog({ title: `${r.name} 프로필 사진`, body: h('div', { class: 'stack', style: 'gap:12px' }, avatar(r, 72), file),
      actions: [{ label: '사진 지우기', value: 'remove', kind: 'danger-line' }, { label: '취소', value: false }, { label: '저장', value: 'save' }] });
    if (!choice) return;
    let data = '';
    if (choice === 'save') {
      const f = file.files[0];
      if (!f) return toast('사진을 골라 주세요.');
      data = await new Promise((res, rej) => {
        const img = new Image();
        img.onload = () => { const s = Math.min(img.width, img.height); const c = h('canvas', { width: 320, height: 320 }); c.getContext('2d').drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, 320, 320); res(c.toDataURL('image/jpeg', 0.88)); };
        img.onerror = rej; img.src = URL.createObjectURL(f);
      }).catch(() => null);
      if (!data) return toast('사진을 열 수 없어요.');
    }
    try { await api(`/admin/idols/${r.id}/avatar`, { avatar: data }); toast(data ? '사진을 바꿨어요' : '사진을 지웠어요'); st.ov = null; artists(); } catch (e) { toast(e.message); }
  }
  async function banIdol(r) {
    const reason = await promptBox(`${r.name} 정지`, { label: '정지 사유 (기록과 팬 환불 내역에 보여요)', multiline: true, max: 200, min: 2,
      hint: `구독 중인 팬 ${r.subscribers}명에게 구독료를 전액 환불해요. 정지를 풀어도 환불은 되돌리지 않아요.`, ok: '정지하기' });
    if (reason == null) return;
    try { await api(`/admin/idols/${r.id}/ban`, { reason }); toast(`${r.name}을(를) 정지하고 환불했어요`); st.ov = null; artists(); } catch (e) { toast(e.message); }
  }
  async function unbanIdol(r) {
    const reason = await promptBox(`${r.name} 정지 해제`, { label: '해제 사유', multiline: true, max: 200, min: 2,
      hint: `해제한 날부터 ${st.ov.policy.window_days}일 동안은 정지되지 않아요. 이미 한 환불은 그대로예요.`, ok: '해제하기' });
    if (reason == null) return;
    try { await api(`/admin/idols/${r.id}/unban`, { reason }); toast('정지를 풀었어요'); st.ov = null; artists(); } catch (e) { toast(e.message); }
  }
  async function switchTo(target) {
    try { await api('/admin/switch', { target }); await afterLogin('/'); } catch (e) { toast(e.message); }
  }

  /* ───────── 소속사 ───────── */
  async function agencies() {
    const body = frame('소속사', '소속 아티스트가 활동 기준을 못 지키면 소속사 전체가 함께 정지돼요.', refreshBtn(() => { st.ov = null; agencies(); }));
    loadingBody(body);
    await guard(body, async () => {
      const o = await overview(true);
      body.replaceChildren(dataTable({
        name: '소속사', rows: o.agencies, search: ['name'], rowClass: r => r.status !== 'active' ? 'gone' : '',
        columns: [
          { label: '소속사', key: 'name', render: r => h('b', null, r.name) },
          { label: '상태', key: 'status', render: r => r.status === 'active' ? status(['활동 중', 'ok']) : status(['정지', 'bad']) },
          { label: '아티스트', num: true, key: 'idols', render: r => `${r.idols}명` },
          { label: '구독자', num: true, key: 'subscribers', render: r => r.subscribers.toLocaleString() },
          { label: '이용 중 구독료', num: true, key: 'revenue', render: r => won(r.revenue) },
          { label: '환불', num: true, key: 'refunded', render: r => won(r.refunded) },
          { label: '정지 사유', key: 'ban_reason', wrap: true, render: r => r.status === 'active' ? '-' : `${r.banned_at ? dateText(r.banned_at) + ' · ' : ''}${r.ban_reason || ''}` },
          { label: '', sort: false, csv: () => '', render: r => r.status === 'active' && h('button', { class: 'btn danger-line sm', onclick: () => banAgency(r) }, '전체 정지') },
        ],
      }));
    }, agencies);
  }
  async function banAgency(r) {
    const reason = await promptBox(`${r.name} 전체 정지`, { label: '정지 사유', multiline: true, max: 200, min: 2,
      hint: `소속 아티스트 ${r.idols}명을 모두 정지하고, 구독 중인 팬 모두에게 전액 환불해요.`, ok: '전체 정지' });
    if (reason == null) return;
    try { await api(`/admin/agencies/${r.id}/ban`, { reason }); toast('소속사를 정지했어요'); st.ov = null; agencies(); } catch (e) { toast(e.message); }
  }

  /* ───────── 회원 ───────── */
  async function users() {
    const body = frame('회원', '팬 계정 · 시연 방문 계정은 따로 표시해요', refreshBtn(users));
    body.append(skeletonRows(6));
    await guard(body, async () => {
      const r = await api('/admin/users');
      const prov = { kakao: '카카오', naver: '네이버', google: 'Google', local: '아이디' };
      body.replaceChildren(dataTable({
        name: '회원', rows: r.users, search: ['username', 'display_name'],
        columns: [
          { label: '회원', value: u => u.display_name || u.username, render: u => who({ name: u.display_name || u.username }, `${u.username} · ${prov[u.provider] || u.provider}${u.is_demo ? ' · 시연' : ''}`), csv: u => u.username },
          { label: '가입', num: true, key: 'created_at', render: u => dateText(u.created_at), csv: u => stamp(u.created_at) },
          { label: '마지막 로그인', num: true, value: u => u.last_login_at || 0, render: u => ago(u.last_login_at, r.now) },
          { label: '구독', num: true, key: 'subs', render: u => `${u.subs} / ${u.subs_total}` },
          { label: '결제', num: true, key: 'spent', render: u => won(u.spent) },
          { label: '환불', num: true, key: 'refunded', render: u => won(u.refunded) },
          { label: '답장', num: true, key: 'msgs', render: u => u.msgs.toLocaleString() },
          { label: '마지막 답장', num: true, value: u => u.last_active || 0, render: u => ago(u.last_active, r.now) },
          { label: '욕설', num: true, key: 'profanity' },
          { label: '채팅 제한', value: u => u.muted_until > r.now ? u.muted_until : 0, csv: u => u.muted_until > r.now ? stamp(u.muted_until) : '',
            render: u => u.muted_until > r.now ? h('div', { class: 'row', style: 'gap:6px' }, h('span', { class: 'status warn' }, `${stamp(u.muted_until).slice(5)}까지`),
              h('button', { class: 'btn secondary sm', onclick: async () => {
                if (!await confirmBox('채팅 제한 해제', `${u.display_name || u.username}의 채팅 제한을 풀까요? 본인에게 알림이 가요.`, '해제')) return;
                try { await api(`/admin/users/${u.id}/unmute`, {}); toast('제한을 풀었어요'); users(); } catch (e) { toast(e.message); }
              } }, '해제')) : '-' },
        ],
      }));
    }, users);
  }

  /* ───────── 구독 · 결제 ───────── */
  async function billing() {
    const body = frame('구독 · 결제', '', refreshBtn(billing));
    body.append(skeletonRows(6));
    await guard(body, async () => {
      const r = await api('/admin/billing');
      mainEl.querySelector('.adm-head p').textContent = r.payment_mode === 'test' ? '결제 방식: 시험 결제 (실제 돈이 오가지 않음)' : `결제 방식: ${r.payment_mode}`;
      const pay = k => r.payments[k] || { count: 0, amount: 0 };
      const kindLabel = { auto: '활동 기준 미달', manual: '관리자 정지', cascade: '소속사 연대 정지' };
      body.replaceChildren(
        h('div', { class: 'kpis' }, ['paid', 'partially_refunded', 'refunded'].map(k => h('div', { class: 'kpi' }, h('span', null, PAY_LABEL[k]), h('b', null, `${pay(k).count.toLocaleString()}건`), h('small', null, won(pay(k).amount))))),
        card('구독', '구독 상태와 결제 상태를 따로 보여요', dataTable({
          name: '구독', rows: r.subscriptions, search: ['fan', 'idol'],
          columns: [
            { label: '번호', num: true, key: 'id' },
            { label: '팬', key: 'fan' }, { label: '아티스트', key: 'idol' },
            { label: '금액', num: true, key: 'amount', render: s => won(s.amount) },
            { label: '이용 기간', num: true, key: 'started_at', render: s => `${dateText(s.started_at)} ~ ${dateText(s.expires_at)}`, csv: s => `${stamp(s.started_at)} ~ ${stamp(s.expires_at)}` },
            { label: '구독 상태', key: 'status', render: s => status([s.status === 'active' && s.started_at > Date.now() / 1000 ? '예약' : SUB_LABEL[s.status] || s.status, s.status === 'active' ? 'ok' : s.status === 'refunded' ? 'bad' : '']), csv: s => SUB_LABEL[s.status] || s.status },
            { label: '결제 상태', key: 'pay_status', render: s => s.pay_status ? status([PAY_LABEL[s.pay_status] || s.pay_status, s.pay_status === 'paid' ? '' : 'info']) : '-', csv: s => PAY_LABEL[s.pay_status] || '' },
            { label: '구분', value: s => s.renewed_from ? 1 : 0, render: s => s.renewed_from ? `연장 (#${s.renewed_from})` : '새 구독' },
          ],
        })),
        card('환불', '', dataTable({
          name: '환불', rows: r.refunds, search: ['fan', 'idol', 'reason'],
          columns: [
            { label: '번호', num: true, key: 'id' },
            { label: '일시', num: true, key: 'created_at', render: x => stamp(x.created_at) },
            { label: '팬', key: 'fan' }, { label: '아티스트', key: 'idol' },
            { label: '금액', num: true, key: 'amount', render: x => won(x.amount) },
            { label: '종류', value: x => x.sanction_kind || 'cancel', render: x => x.sanction_kind ? kindLabel[x.sanction_kind] || x.sanction_kind : '해지 환불' },
            { label: '사유', key: 'reason', wrap: true },
            { label: '상태', key: 'status', render: x => status([x.status === 'completed' ? '환불 완료' : x.status, x.status === 'completed' ? 'ok' : 'warn']) },
            { label: '', sort: false, csv: () => '', render: x => h('button', { class: 'btn ghost sm', onclick: () => refundDialog(x.id) }, '자세히') },
          ],
        })));
    }, billing);
  }

  /* ───────── 메시지 ───────── */
  async function messages() {
    const body = frame('메시지', '최근 300개 · 운영정책 위반 메시지는 가릴 수 있어요', refreshBtn(messages));
    body.append(skeletonRows(6));
    await guard(body, async () => {
      const r = await api('/admin/messages');
      body.replaceChildren(
        card('최근 메시지', '', dataTable({
          name: '메시지', rows: r.recent_messages, search: ['idol', 'who', 'content'], rowClass: m => m.deleted ? 'gone' : '',
          columns: [
            { label: '시각', num: true, key: 'created_at', render: m => stamp(m.created_at) },
            { label: '아티스트', key: 'idol' },
            { label: '보낸 사람', key: 'sender', render: m => m.sender === 'idol' ? '아티스트' : m.sender === 'system' ? '운영 안내' : m.who || '팬' },
            { label: '내용', key: 'content', wrap: true, render: m => msgText(m) || '-' },
            { label: '상태', value: m => m.deleted ? 2 : m.edited_at ? 1 : 0, render: m => m.deleted ? (m.deleted_by === 'admin' ? status(['관리자가 가림', 'bad']) : status(['삭제됨', ''])) : m.auto ? status(['자동 답장', 'info']) : m.edited_at ? '수정됨' : '-' },
            { label: '글자', num: true, key: 'char_count' },
            { label: '', sort: false, csv: () => '', render: m => !m.deleted && m.sender !== 'system' && h('button', { class: 'btn danger-line sm', onclick: async () => {
              const extra = m.sender === 'idol' ? '\n아티스트 메시지면 활동 글자 수에서도 빠져요.' : '';
              if (!await confirmBox('메시지 가리기', `이 메시지를 "운영정책에 따라 가려진 메시지"로 바꿔요.${extra}`, '가리기', { danger: true })) return;
              try { await api(`/admin/messages/${m.id}/delete`, {}); toast('가렸어요'); messages(); } catch (e) { toast(e.message); }
            } }, '가리기') },
          ],
        })),
        card('욕설 감지 기록', '최근 200건', dataTable({
          name: '욕설 기록', rows: r.profanity, search: ['fan', 'idol'], pageSize: 20,
          columns: [{ label: '시각', num: true, key: 'created_at', render: x => stamp(x.created_at) }, { label: '팬', key: 'fan' }, { label: '아티스트', key: 'idol', render: x => x.idol || '-' }],
        })));
    }, messages);
  }

  /* ───────── 제재 · 이의제기 ───────── */
  async function sanctions() {
    const body = frame('제재 · 이의제기', '정지 · 환불 기록과 이의제기 처리', refreshBtn(sanctions));
    body.append(skeletonRows(6));
    await guard(body, async () => {
      const r = await api('/admin/sanctions');
      const pending = r.appeals.filter(a => a.status === 'pending').length;
      setCount('sanctions', pending);
      body.replaceChildren(
        card('이의제기', `검토할 것 ${pending}건`, dataTable({
          name: '이의제기', rows: r.appeals, search: ['who', 'idol', 'message'], pageSize: 30,
          columns: [
            { label: '접수', num: true, key: 'created_at', render: a => stamp(a.created_at) },
            { label: '보낸 사람', key: 'who', render: a => h('div', null, a.who, h('div', { class: 'muted small' }, a.target === 'ban' ? `정지 · ${a.idol || ''}` : '채팅 제한')) },
            { label: '내용', key: 'message', wrap: true },
            { label: '상태', value: a => ['pending', 'accepted', 'rejected'].indexOf(a.status), render: a => status(APPEAL_LABEL[a.status] || [a.status]) },
            { label: '답변', key: 'admin_note', wrap: true, render: a => a.admin_note ? h('div', null, a.admin_note, h('div', { class: 'muted small' }, `${a.decider || ''} · ${a.decided_at ? stamp(a.decided_at) : ''}`)) : '-' },
            { label: '', sort: false, csv: () => '', render: a => a.status === 'pending' && h('button', { class: 'btn sm', onclick: () => decide(a, sanctions) }, '처리') },
          ],
        })),
        card('정지 기록', '', dataTable({
          name: '정지 기록', rows: r.sanctions, search: ['target_name', 'reason'],
          columns: [
            { label: '일시', num: true, key: 'created_at', render: s => stamp(s.created_at) },
            { label: '대상', key: 'target_name', render: s => h('div', null, s.target_name, h('div', { class: 'muted small' }, s.target_type === 'agency' ? '소속사' : '아티스트')) },
            { label: '종류', key: 'kind', render: s => SANCTION_KIND[s.kind] || s.kind },
            { label: '사유', key: 'reason', wrap: true },
            { label: '환불', num: true, key: 'refund_amount', render: s => s.target_type === 'idol' ? `${won(s.refund_amount)} (${s.refund_count}건)` : '-' },
            { label: '처리', key: 'actor', render: s => s.actor || '자동' },
            { label: '해제', value: s => s.lifted_at || 0, wrap: true, render: s => s.lifted_at ? h('div', null, `${stamp(s.lifted_at)} · ${s.lifter || ''}`, h('div', { class: 'muted small' }, s.lift_reason || '')) : '-' },
          ],
        })));
    }, sanctions);
  }
  async function decide(a, after) {
    const note = h('textarea', { class: 'textarea', rows: 4, maxlength: 500, placeholder: '본인에게 알림으로 가는 답변 (2자 이상)', 'aria-label': '답변' });
    const err = h('p', { class: 'hint bad', role: 'alert' });
    const send = decision => async () => {
      err.textContent = '';
      if (note.value.trim().length < 2) { err.textContent = '답변을 2자 이상 적어 주세요.'; return false; }
      try { await api(`/admin/appeals/${a.id}/decide`, { decision, note: note.value.trim() }); return true; } catch (e) { err.textContent = e.message; return false; }
    };
    const ok = await dialog({
      title: '이의제기 처리', wide: true,
      body: h('div', { class: 'stack', style: 'gap:12px' }, kv([['보낸 사람', a.who], ['대상', a.target === 'ban' ? `아티스트 정지${a.idol ? ` (${a.idol})` : ''}` : '채팅 제한'], ['접수', stamp(a.created_at)]]),
        h('div', { class: 'notice-box pre' }, a.message), note,
        h('p', { class: 'hint' }, a.target === 'ban' ? '받아들이면 정지가 풀려요. 이미 한 환불은 그대로예요.' : '받아들이면 채팅 제한이 바로 풀려요.'), err),
      actions: [{ label: '받아들이지 않기', value: 'rejected', kind: 'secondary', check: send('rejected') }, { label: '받아들이기', value: 'accepted', check: send('accepted') }],
    });
    if (ok) { toast('처리했어요. 본인에게 알림을 보냈어요.'); st.ov = null; after(); }
  }

  /* ───────── 기록 ───────── */
  async function audit() {
    const body = frame('기록', '관리자 작업 · 자동 처리 · 로그인 기록 (최근 500건)', refreshBtn(audit));
    body.append(skeletonRows(6));
    await guard(body, async () => {
      const r = await api('/admin/audit');
      body.replaceChildren(dataTable({
        name: '기록', rows: r.audit, search: ['text', 'actor', 'action', 'ip'],
        columns: [
          { label: '시각', num: true, key: 'created_at', render: a => stamp(a.created_at) },
          { label: '누가', key: 'actor', render: a => a.actor || '시스템' },
          { label: '작업', key: 'action', render: a => a.action ? h('code', { class: 'small' }, a.action) : '-' },
          { label: '내용', key: 'text', wrap: true },
          { label: '대상', value: a => a.target_type ? `${a.target_type}#${a.target_id}` : '', render: a => a.target_type ? `${a.target_type} #${a.target_id}` : '-' },
          { label: 'IP', key: 'ip', render: a => a.ip || '-' },
        ],
      }));
    }, audit);
  }

  /* ───────── 정책 · 도구 ───────── */
  async function settings() {
    const body = frame('정책 · 도구', '', refreshBtn(() => { st.ov = null; settings(); }));
    loadingBody(body);
    await guard(body, async () => {
      const o = await overview(true), p = o.policy;
      const num = (k, label, hint) => {
        const inp = h('input', { class: 'input', type: 'number', min: 1, max: 10000, value: p[k], name: k });
        return [inp, h('div', { class: 'field' }, h('label', null, label), inp, h('p', { class: 'hint' }, hint))];
      };
      const [w, wf] = num('window_days', '활동 확인 기간 (일)', '이 기간 동안 보낸 글자 수를 세요.');
      const [m, mf] = num('min_chars', '최소 글자 수', '기간 안에 이만큼 못 보내면 영구 정지 · 전액 환불');
      const [d, df] = num('sub_days', '이용권 기간 (일)', '구독 한 번에 쓸 수 있는 날수');
      const save = h('button', { class: 'btn', onclick: async () => {
        if (!await confirmBox('정책 바꾸기', `${w.value}일 동안 ${m.value}자 미만이면 정지 · 이용권 ${d.value}일\n바꾼 값은 지금부터 모든 아티스트와 새 구독에 적용돼요.`, '바꾸기')) return;
        try { await api('/admin/policy', { window_days: +w.value, min_chars: +m.value, sub_days: +d.value }); S.policy = await api('/policy'); toast('정책을 바꿨어요'); st.ov = null; } catch (e) { toast(e.message); }
      } }, '저장');
      const backupBtn = h('button', { class: 'btn secondary', onclick: backup }, icon('download'), '백업 내려받기');
      const dev = o.dev_mode ? card('시험 도구', `개발 모드에서만 보여요 · 지금 시험 시간 +${o.offset_days}일`,
        h('div', { class: 'row', style: 'gap:8px;flex-wrap:wrap' },
          [1, 3, 7].map(n => h('button', { class: 'btn secondary sm', onclick: () => advance(n) }, `+${n}일`)),
          h('span', { class: 'grow' }),
          h('button', { class: 'btn danger-line sm', onclick: resetAll }, '데이터 초기화')),
        h('p', { class: 'hint', style: 'margin-top:8px' }, '시간을 앞으로 옮기면 그 시간 기준으로 정지 · 만료 · 경고를 바로 검사해요.')) : null;
      body.replaceChildren(
        h('div', { class: 'cols' },
          card('활동 기준 · 구독', '', h('div', { class: 'form-grid' }, wf, mf, df), h('div', { style: 'margin-top:12px' }, save)),
          card('운영 상태', '', kv([
            ['모드', `${MODE[o.mode] || o.mode} 모드`],
            ['데이터베이스', o.db === 'postgres' ? 'PostgreSQL' : 'SQLite'],
            ['결제', S.policy.payment_mode === 'test' ? '시험 결제 (실제 돈이 오가지 않음)' : S.policy.payment_mode],
            ['소셜 로그인', Object.entries(S.policy.providers).filter(([, v]) => v).map(([k]) => ({ kakao: '카카오', naver: '네이버', google: 'Google' })[k]).join(' · ') || '연결 안 됨'],
          ]))),
        h('div', { class: 'cols' },
          card('백업', '모든 데이터를 한 파일(gzip JSON)로 내려받아요', h('p', { class: 'hint', style: 'margin-bottom:10px' }, '내려받을 때 관리자 비밀번호를 한 번 더 확인하고, 기록에 남겨요.'), backupBtn),
          card('다른 화면으로 보기', '관리자 계정으로 팬 · 아티스트 화면을 직접 확인해요',
            h('div', { class: 'row', style: 'gap:8px;flex-wrap:wrap' }, h('button', { class: 'btn secondary', onclick: () => switchTo('fan') }, icon('user'), '팬 화면으로 보기'),
              h('a', { class: 'btn ghost', href: '/admin/artists', 'data-link': '' }, '아티스트 화면은 아티스트 표에서')))),
        dev);
    }, settings);
  }
  async function backup() {
    const pw = S.me.has_password ? await promptBox('백업 내려받기', { label: '관리자 비밀번호', type: 'password', max: 128, ok: '내려받기' }) : '';
    if (pw == null) return;
    try {
      const res = await fetch('/api/admin/backup', { method: 'POST', credentials: 'same-origin', headers: { 'X-Pulse': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ password: pw }) });
      if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error(d.error || '백업을 만들지 못했어요.'); }
      const name = (res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'pulse-backup.json.gz';
      download(name, await res.blob());
      toast('백업을 내려받았어요');
    } catch (e) { toast(e.message); }
  }
  async function advance(days) {
    try { const r = await api('/admin/advance', { days }); toast(`+${days}일 옮겼어요${r.punished?.length ? ` · 정지 ${r.punished.length}건` : ''}`); st.ov = null; settings(); } catch (e) { toast(e.message); }
  }
  async function resetAll() {
    if (!await confirmBox('데이터 초기화', '아티스트 · 구독 · 메시지 · 기록을 모두 지우고 시연 데이터로 다시 채워요. 되돌릴 수 없어요.', '초기화', { danger: true })) return;
    try { await api('/admin/reset', {}); toast('초기화했어요'); st.ov = null; navigate('/admin'); } catch (e) { toast(e.message); }
  }

  /* ───────── 주소에 따라 ───────── */
  const VIEWS = { '': dashboard, artists, agencies, users, billing, messages, sanctions, audit, settings };
  function routeTo(p) {
    const tab = p.replace(/^\/admin\/?/, '').split('/')[0];
    if (!(tab in VIEWS) && tab !== 'account') return navigate('/admin', { replace: true });
    st.tab = tab;
    nav.querySelectorAll('a').forEach(a => a.setAttribute('aria-current', a.dataset.tab === tab ? 'page' : 'false'));
    document.title = `${TABS.find(t => t[0] === tab)[1]} · Pulse 관리자`;
    if (tab === 'account') {
      const box = h('div', { style: 'flex:1' });
      mainEl.replaceChildren(box);
      settingsPage(box).then(() => drawMe());
      return;
    }
    VIEWS[tab]();
  }

  const offs = [
    on('rt:appeal', () => { st.ov = null; overview(true).catch(() => {}); if (st.tab === 'sanctions') sanctions(); else if (st.tab === '') dashboard(); }),
    on('profile', drawMe),
  ];
  const timer = setInterval(() => { if (st.tab === '' && document.visibilityState === 'visible') dashboard(); }, 120000);
  overview().catch(() => {});

  return { el, route: routeTo, destroy() { offs.forEach(f => f()); clearInterval(timer); el.remove(); } };
}
