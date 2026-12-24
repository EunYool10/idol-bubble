/* 아티스트 화면: 왼쪽에 활동 기준(정지까지 남은 시간 · 글자 수), 가운데에 모든 팬과의 대화방 */
import { api, dateTime, h, icon, left, on, S } from '../core.js';
import { avatar, menu, meterBar, toast } from '../ui.js';
import { navigate } from '../router.js';
import { beep, loadMe, logout } from '../session.js';
import { createRoom } from '../room.js';
import { notificationsPage, settingsPage, studioPage } from './common.js';

const RISK = {
  safe: ['활동 기준을 채웠어요', 'ok'], short: ['기준까지 글자가 더 필요해요', 'warn'],
  warning: ['정지까지 48시간이 안 남았어요', 'bad'], danger: ['정지까지 24시간이 안 남았어요', 'bad'],
};

export function mount(stage) {
  const st = { room: null, data: null };
  const badge = { chat: h('span', { class: 'count', hidden: true }), noti: h('span', { class: 'count', hidden: true }) };
  const link = (href, ic, label, b, cls) => h('a', { href, 'data-link': '', 'data-nav': href, class: cls }, icon(ic), h('span', null, label), b);
  const rail = h('nav', { class: 'rail', 'aria-label': '메뉴' },
    h('div', { class: 'brand', 'aria-hidden': 'true' }, icon('pulse')),
    link('/', 'chat', '대화', badge.chat), link('/activity', 'pulse', '활동', null, 'mobile-only'),
    link('/notifications', 'bell', '알림', badge.noti), link('/emoticons', 'smile', '이모티콘'), link('/settings', 'gear', '설정'));
  const actBody = h('div', { class: 'col-body' });
  const listCol = h('section', { class: 'col-list', 'aria-label': '내 활동' }, h('div', { class: 'col-head' }, h('h1', null, '내 활동')), actBody);
  const main = h('main', { class: 'col-main', id: 'main', tabindex: '-1' });
  const el = h('div', { class: 'shell shell-idol', dataset: { view: 'room' } }, rail, listCol, main);
  stage.append(el);

  /* ───────── 활동 ───────── */
  function drawActivity() {
    const d = st.data;
    if (!d) return;
    const i = d.idol, a = i.activity, now = Date.now() / 1000;
    if (!a) return;
    const [label, tone] = RISK[a.risk] || RISK.short;
    const pct = a.min_chars ? a.chars_7d / a.min_chars * 100 : 100;
    actBody.replaceChildren(
      h('div', { class: 'activity' },
        h('div', { class: 'state', style: `color:var(--${tone === 'ok' ? 'ok' : tone === 'warn' ? 'warn' : 'danger'})` }, label),
        h('div', { class: 'big' }, `${a.chars_7d.toLocaleString()}자 `, h('span', { class: 'muted', style: 'font-size:15px;font-weight:500' }, `/ ${a.min_chars}자`)),
        meterBar(pct, a.risk === 'safe' ? '' : a.risk === 'short' ? 'warn' : 'bad'),
        h('div', { class: 'line' }, h('span', null, a.risk === 'safe' ? '다음 마감까지' : `${a.need.toLocaleString()}자 더 · 정지까지`), h('b', { class: 'num' }, left(a.deadline - now))),
        h('p', null, `최근 ${a.window_days}일 동안 보낸 글자 수(공백 제외)예요. ${a.window_days}일 동안 ${a.min_chars}자를 넘지 못하면 영구 정지되고, 구독한 팬 모두에게 구독료가 전액 환불돼요.`,
          a.in_grace ? ` 시작한 뒤 ${a.window_days}일은 정지되지 않아요.` : '',
          a.next_drop ? ` ${dateTime(a.next_drop.at)}에 ${a.next_drop.chars}자가 기간에서 빠져요.` : '')),
      h('div', { class: 'stats', style: 'margin:16px 20px;grid-template-columns:1fr 1fr' },
        h('div', null, h('span', null, '구독자'), h('b', null, `${i.subscribers.toLocaleString()}명`)),
        h('div', null, h('span', null, '안 읽은 답장'), h('b', null, `${d.unread_replies}개`)),
        h('div', null, h('span', null, '24시간 동안 답장한 팬'), h('b', null, `${d.fans_today}명`)),
        h('div', null, h('span', null, '24시간 동안 받은 답장'), h('b', null, `${d.replies_today}개`))),
      h('div', { class: 'panel-sec' }, h('h3', null, '알아 두기'),
        h('ul', { class: 'small', style: 'margin:0;padding-left:18px;line-height:1.8;color:var(--text-2)' },
          h('li', null, `글에 ${d.nick_token}을 넣으면 팬마다 자기 닉네임으로 바뀌어 보여요.`),
          h('li', null, '지운 메시지는 글자 수에서 빠져요. 사진 · 영상 · 음성 · 이모티콘은 글자 수에 들어가지 않아요.'),
          h('li', null, '메시지를 길게 누르거나 오른쪽 클릭하면 공지로 올릴 수 있어요.'),
          h('li', null, `팬은 내 메시지 하나에 ${S.policy.reply.per_msg}번까지 답장할 수 있어요.`))));
    badge.chat.hidden = !d.unread_replies; badge.chat.textContent = d.unread_replies > 99 ? '99+' : d.unread_replies;
    strip.replaceChildren(h('span', null, `최근 ${a.window_days}일 ${a.chars_7d.toLocaleString()}자`), meterBar(pct, a.risk === 'safe' ? '' : a.risk === 'short' ? 'warn' : 'bad'),
      h('span', { class: 'muted grow' }, a.risk === 'safe' ? '기준 충족' : `정지까지 ${left(a.deadline - now)}`), icon('next'));
  }
  const tick = setInterval(drawActivity, 30000);

  /* ───────── 대화방 ───────── */
  const title = h('b', null, '내 대화방');
  const sub = h('span', null, ' ');
  const av = h('div');
  const strip = h('button', { class: 'idol-strip mobile-only', onclick: () => navigate('/activity') });
  const moreBtn = h('button', { class: 'icon-btn', 'aria-label': '더 보기' }, icon('more'));
  const head = h('header', { class: 'room-head' }, av, h('div', { class: 't' }, title, sub),
    h('button', { class: 'icon-btn', 'aria-label': '대화 검색', onclick: () => st.room?.openSearch() }, icon('search')), moreBtn);
  moreBtn.onclick = () => menu(moreBtn, [
    { label: '대화방 서랍', icon: 'box', onClick: () => st.room?.openDrawer() },
    { label: '대화 내보내기 (txt)', icon: 'download', onClick: () => st.room?.exportChat(S.me.name, m => m.sender === 'idol' ? S.me.name : m.fan_name || '팬') },
    { label: '이모티콘 만들기', icon: 'smile', onClick: () => navigate('/emoticons') },
    '-',
    { label: '설정', icon: 'gear', onClick: () => navigate('/settings') },
    { label: '로그아웃', icon: 'logout', onClick: () => logout() },
  ]);
  function openRoom() {
    if (st.room) return;
    st.room = createRoom({
      role: 'idol', idolId: S.me.idol?.id, head: h('div', null, head, strip),
      urls: { list: '/idol/home', send: '/idol/post', read: '/idol/read', search: '/idol/search', drawer: '/idol/drawer' },
      nameOf: m => m.sender === 'idol' ? '나' : m.fan_name || '팬',
      avatarOf: m => avatar({ name: m.fan_name || '팬', avatar: m.fan_avatar }, 36),
      limit: () => 2000,
      meta: () => '공백을 뺀 글자 수가 활동 기준에 더해져요',
      mediaKinds: d => d?.media_kinds || [],
      chips: insert => [h('button', { class: 'chip', type: 'button', onclick: () => insert(st.data?.nick_token || '{닉네임}') }, `${st.data?.nick_token || '{닉네임}'} 넣기`)],
      intro: () => h('div', { class: 'room-intro' }, icon('megaphone', 40), h('b', null, '모든 구독자와의 대화방'),
        h('p', null, '여기에 보내는 메시지는 구독한 팬 모두에게 1:1 대화로 가요. 팬들의 답장은 여기에서 모아 볼 수 있어요.')),
      onData: d => {
        st.data = d;
        title.textContent = '내 대화방';
        sub.textContent = `구독자 ${d.idol.subscribers.toLocaleString()}명 · 팬 답장은 다른 팬에게 보이지 않아요`;
        av.replaceChildren(avatar(d.idol, 38));
        drawActivity();
      },
      onSent: r => { if (r.char_count) toast(`활동 글자 수에 ${r.char_count}자가 더해졌어요`); },
      onGone: async () => { await loadMe(); navigate('/appeal', { replace: true }); },
    });
    main.replaceChildren(st.room.el);
  }
  function closeRoom() { st.room?.destroy(); st.room = null; }

  /* ───────── 주소에 따라 ───────── */
  function routeTo(p) {
    rail.querySelectorAll('[data-nav]').forEach(a => a.setAttribute('aria-current', a.dataset.nav === p ? 'page' : 'false'));
    if (p === '/' || p === '/activity') {
      el.dataset.view = p === '/activity' ? 'list' : 'room';
      document.title = '내 대화방 · Pulse';
      openRoom();
      if (!st.data) actBody.replaceChildren(h('div', { class: 'activity' }, h('div', { class: 'sk', style: 'height:120px' })));
      return;
    }
    closeRoom();
    el.dataset.view = 'page';
    if (p === '/notifications') { document.title = '알림 · Pulse'; notificationsPage(main, { back: '/' }); }
    else if (p === '/settings') { document.title = '설정 · Pulse'; settingsPage(main, { back: '/' }); }
    else if (p === '/emoticons') { document.title = '이모티콘 만들기 · Pulse'; studioPage(main, { back: '/' }); }
    else navigate('/', { replace: true });
    if (!st.data) loadActivity();
  }
  async function loadActivity() {
    try { const d = await api('/idol/home'); st.data = d; drawActivity(); } catch (e) { /* 대화방에서 다시 시도 */ }
  }

  const offs = [
    on('unread', n => { badge.noti.hidden = !n; badge.noti.textContent = n > 99 ? '99+' : n; }),
    on('rt:message', d => {
      if (d.sender !== 'fan') return;
      if (!st.room) loadActivity();
      const inRoom = st.room && location.pathname === '/' && document.visibilityState === 'visible';
      if (inRoom || !S.me?.prefs?.messages) return;
      if (document.visibilityState === 'visible') toast('팬이 답장했어요', { label: '보기', onClick: () => navigate('/') });
      else if (S.me.prefs.browser && window.Notification?.permission === 'granted') {
        try { new Notification('팬이 답장했어요', { tag: 'pulse-fan-reply', icon: '/icon-192.png' }); } catch (e) { /* 안 되는 브라우저 */ }
      }
      if (S.me.prefs.sound) beep();
    }),
  ];
  badge.noti.hidden = !S.unread; badge.noti.textContent = S.unread;

  return { el, route: routeTo, destroy() { closeRoom(); clearInterval(tick); offs.forEach(f => f()); el.remove(); } };
}
