/* 팬 화면: 왼쪽 메뉴 · 대화 목록 · 대화방 · 오른쪽 아티스트 정보 (휴대폰에서는 아래 메뉴와 한 화면씩) */
import { api, dateText, dateTime, debounce, h, icon, isMobile, left, on, S, shortDate, stamp, won } from '../core.js';
import { avatar, confirmBox, empty, errorBox, menu, meterBar, onLongPress, promptBox, skeletonRows, toast, toggle } from '../ui.js';
import { reconnect } from '../realtime.js';
import { navigate, query } from '../router.js';
import { beep, loadMe } from '../session.js';
import { createRoom } from '../room.js';
import { appealDialog, appealList, kv, notificationsPage, page, PAY_LABEL, refundDialog, settingsPage, status, studioPage, subState } from './common.js';

const PANEL_KEY = 'pulse_panel';

export function mount(stage) {
  const st = { idols: null, roomId: null, room: null, q: '', sig: '' };
  const badge = { chats: h('span', { class: 'count', hidden: true }), noti: h('span', { class: 'count', hidden: true }) };
  const link = (href, ic, label, b) => h('a', { href, 'data-link': '', 'data-nav': href }, icon(ic), h('span', null, label), b);
  const rail = h('nav', { class: 'rail', 'aria-label': '메뉴' },
    h('div', { class: 'brand', 'aria-hidden': 'true' }, icon('pulse')),
    link('/', 'chat', '채팅', badge.chats), link('/find', 'search', '찾기'),
    link('/notifications', 'bell', '알림', badge.noti), link('/me', 'user', '마이'), link('/settings', 'gear', '설정'));
  const listHead = h('div', { class: 'col-head' }, h('h1', null, '채팅'));
  const search = h('input', { class: 'input', type: 'search', placeholder: '대화방 검색', 'aria-label': '대화방 검색',
    oninput: () => { st.q = search.value.trim(); drawList(); } });
  const listBody = h('div', { class: 'col-body' }, skeletonRows(6));
  const listCol = h('section', { class: 'col-list', 'aria-label': '대화 목록' }, listHead, h('div', { class: 'list-search' }, search), listBody);
  const main = h('main', { class: 'col-main', id: 'main', tabindex: '-1' });
  const panel = h('aside', { class: 'col-panel', 'aria-label': '아티스트 정보' });
  const el = h('div', { class: 'shell', dataset: { view: 'list', panel: 'closed' } }, rail, listCol, main, panel);
  stage.append(el);

  /* ───────── 대화 목록 ───────── */
  async function loadList() {
    try { st.idols = (await api('/idols')).idols; }
    catch (e) { if (!st.idols) listBody.replaceChildren(errorBox(e, loadList)); return; }
    drawList();
  }
  const reloadList = debounce(loadList, 400);
  const rooms = () => (st.idols || []).filter(i => i.room);
  function drawList() {
    if (!st.idols) return;
    const all = rooms().sort((a, b) => (b.room.pinned - a.room.pinned) || ((b.last_message?.created_at || 0) - (a.last_message?.created_at || 0)));
    const unread = all.reduce((n, i) => n + (i.room.muted || i.status !== 'active' ? 0 : i.room.unread), 0);
    badge.chats.hidden = !unread; badge.chats.textContent = unread > 99 ? '99+' : unread;
    const q = st.q.toLowerCase();
    const shown = q ? all.filter(i => i.name.toLowerCase().includes(q)) : all;
    const favs = all.filter(i => i.room.favorite && i.status === 'active');
    if (!all.length) {
      listBody.replaceChildren(empty('구독한 아티스트가 없어요', '아티스트를 구독하면 여기에서 대화할 수 있어요.',
        h('a', { class: 'btn sm', href: '/find', 'data-link': '' }, icon('search'), '아티스트 찾기')));
      return;
    }
    listBody.replaceChildren(
      !q && favs.length ? h('div', null, h('div', { class: 'list-sec' }, '즐겨찾기'),
        h('div', { class: 'favs' }, favs.map(i => h('a', { href: `/chats/${i.id}`, 'data-link': '' }, avatar(i, 48), h('span', null, i.name))))) : null,
      h('div', { class: 'list-sec' }, q ? `검색 결과 ${shown.length}` : '대화'),
      shown.length ? h('div', { role: 'list' }, shown.map(chatItem)) : h('p', { class: 'hint', style: 'padding:8px 20px' }, '맞는 대화방이 없어요.'));
  }
  function chatItem(i) {
    const r = i.room, off = i.status !== 'active';
    const sub = i.subscription;
    const pv = off ? `정지됨 · ${i.ban_reason || ''}` : !i.subscribed ? '구독이 끝났어요' : i.last_message?.content || '아직 메시지가 없어요';
    const a = h('a', { class: 'chat-item' + (off ? ' off' : ''), href: `/chats/${i.id}`, 'data-link': '', role: 'listitem',
      'aria-current': st.roomId === i.id ? 'page' : null,
      'aria-label': `${i.name}${r.unread && !off ? `, 안 읽은 메시지 ${r.unread}개` : ''}${off ? ', 정지됨' : ''}` },
    avatar(i, 46),
    h('div', { class: 'mid' }, h('div', { class: 'nm' }, h('span', { class: 'ellipsis' }, i.name),
      r.pinned && icon('pin'), r.muted && icon('bellOff'), off && h('span', { class: 'label-tag bad' }, '정지')),
    h('div', { class: 'pv' }, pv)),
    h('div', { class: 'rt' }, h('span', null, i.last_message ? shortDate(i.last_message.created_at) : sub ? shortDate(sub.started_at) : ''),
      r.unread && !off ? h('span', { class: 'count' + (r.muted ? ' quiet' : '') }, r.unread > 99 ? '99+' : r.unread) : null));
    onLongPress(a, p => roomMenu(i, a, p));
    return a;
  }
  function roomMenu(i, anchor, point) {
    const r = i.room;
    menu(anchor, [
      { label: '대화방 열기', icon: 'chat', onClick: () => navigate(`/chats/${i.id}`) },
      '-',
      { label: r.pinned ? '목록 위 고정 풀기' : '목록 위에 고정', icon: 'pin', onClick: () => roomSet(i.id, { pinned: !r.pinned }) },
      { label: r.favorite ? '즐겨찾기에서 빼기' : '즐겨찾기', icon: 'star', onClick: () => roomSet(i.id, { favorite: !r.favorite }) },
      { label: r.muted ? '알림 켜기' : '알림 끄기', icon: r.muted ? 'bell' : 'bellOff', onClick: () => roomSet(i.id, { muted: !r.muted }) },
    ], { head: i.name, point: point && !isMobile() ? point : null });
  }
  async function roomSet(id, vals) {
    try {
      await api(`/idols/${id}/room`, vals);
      const i = st.idols?.find(x => x.id === id);
      if (i) Object.assign(i.room, vals);
      drawList();
      if (st.roomId === id) st.room?.refresh();
      const msg = vals.pinned != null ? (vals.pinned ? '목록 위에 고정했어요' : '고정을 풀었어요')
        : vals.favorite != null ? (vals.favorite ? '즐겨찾기에 넣었어요' : '즐겨찾기에서 뺐어요') : (vals.muted ? '이 대화방 알림을 껐어요' : '이 대화방 알림을 켰어요');
      toast(msg);
    } catch (e) { toast(e.message); }
  }

  /* ───────── 대화방 ───────── */
  function openRoom(id) {
    if (st.roomId === id && st.room) return;
    closeRoom();
    st.roomId = id;
    st.sig = '';
    let data = null;
    const title = h('b', null, h('span', { class: 'ellipsis' }, ' '));
    const sub = h('span', null, ' ');
    const av = h('div');
    const infoBtn = h('button', { class: 'icon-btn', 'aria-label': '아티스트 정보', 'aria-expanded': 'false', onclick: () => setPanel(el.dataset.panel !== 'open') }, icon('panel'));
    const head = h('header', { class: 'room-head' },
      h('a', { class: 'icon-btn back mobile-only', href: '/', 'data-link': '', 'aria-label': '대화 목록으로' }, icon('back')),
      av, h('div', { class: 't' }, title, sub),
      h('button', { class: 'icon-btn', 'aria-label': '대화 검색', onclick: () => room.openSearch() }, icon('search')),
      infoBtn);
    const strip = h('div', { class: 'room-strip', hidden: true });
    const room = createRoom({
      role: 'fan', idolId: id, head, strip,
      urls: { list: `/idols/${id}/messages`, send: `/idols/${id}/reply`, read: `/idols/${id}/read`, search: `/idols/${id}/search`, drawer: `/idols/${id}/drawer`, pins: `/idols/${id}/pins` },
      nameOf: m => m.sender === 'idol' ? data?.idol?.name || '아티스트' : m.fan_name || '나',
      avatarOf: () => avatar(data?.idol, 36),
      limit: d => d?.room?.reply_limit || 20,
      meta: d => d?.room ? `답장 ${d.room.replies_left}/${d.room.replies_per_msg}번 남음 · ${d.room.reply_limit}자까지` : '',
      mediaKinds: d => d?.room?.media_kinds || [],
      locked: d => lockOf(d),
      intro: () => h('div', { class: 'room-intro' }, avatar(data?.idol, 64), h('b', null, data?.idol?.name || ''),
        h('p', null, '아티스트가 보낸 메시지와 내 답장이 여기에 쌓여요. 내 답장은 다른 팬에게 보이지 않아요.')),
      onData: d => {
        data = d;
        const i = d.idol;
        title.replaceChildren(h('span', { class: 'ellipsis' }, i.name), i.status !== 'active' && h('span', { class: 'label-tag bad' }, '정지'));
        sub.textContent = `구독자 ${i.subscribers.toLocaleString()}명${d.room?.day_count ? ` · 구독 ${d.room.day_count}일째` : ''}`;
        av.replaceChildren(avatar(i, 38));
        drawStrip(strip, i);
        document.title = `${i.name} · Pulse`;
        const li = st.idols?.find(x => x.id === id);
        if (li?.room && li.room.unread) { li.room.unread = 0; drawList(); }
        drawPanel(d, room);
      },
      onSent: r => {
        if (r.profanity) toast(r.muted ? '욕설이 여러 번 감지돼 잠시 답장이 제한됐어요.' : `욕설이 감지돼 가린 채로 보냈어요. (${r.profanity}번째)`);
        reloadList();
      },
      onGone: e => {
        if (e.status === 403 && /구독/.test(e.message)) navigate(`/artists/${id}`, { replace: true });
        else { toast(e.message); navigate('/', { replace: true }); }
      },
    });
    st.room = room;
    infoBtn.setAttribute('aria-expanded', String(el.dataset.panel === 'open'));
    main.replaceChildren(room.el);
    drawList();
  }
  function closeRoom() {
    st.room?.destroy();
    st.room = null; st.roomId = null;
    panel.replaceChildren();
  }
  function drawStrip(strip, i) {
    const a = i.activity;
    if (!a) { strip.hidden = true; return; }
    strip.hidden = false;
    const pct = a.min_chars ? a.chars_7d / a.min_chars * 100 : 100;
    const now = Date.now() / 1000;
    strip.replaceChildren(h('span', null, `최근 ${a.window_days}일 ${a.chars_7d.toLocaleString()}자`),
      meterBar(pct, a.risk === 'danger' ? 'bad' : a.risk === 'warning' ? 'warn' : ''),
      h('span', { class: 'muted' }, a.risk === 'safe' ? '활동 기준을 채웠어요' : `기준까지 ${a.need}자 · ${left(a.deadline - now)} 남음`));
  }
  function lockOf(d) {
    if (!d?.idol) return null;
    const i = d.idol, r = d.room || {};
    const box = (...kids) => h('div', { class: 'composer-locked', role: 'status' }, ...kids);
    if (i.status !== 'active') {
      return box(icon('ban'), h('div', { class: 'grow' }, h('b', null, '정지된 아티스트예요'), h('div', { class: 'hint' }, i.ban_reason || ''),
        h('div', { class: 'hint' }, '이용 중이던 구독료는 전액 환불됐어요.')),
      h('a', { class: 'btn secondary sm', href: '/me', 'data-link': '' }, '환불 내역'));
    }
    if (!i.subscribed) {
      return box(icon('lock'), h('div', { class: 'grow' }, h('b', null, '구독이 끝났어요'), h('div', { class: 'hint' }, '지난 대화는 볼 수 있어요. 다시 구독하면 답장할 수 있어요.')),
        h('button', { class: 'btn sm', onclick: () => subscribeFlow(i) }, `${won(i.price)} 다시 구독`));
    }
    if (r.muted_until) {
      return box(icon('alert'), h('div', { class: 'grow' }, h('b', null, `${dateTime(r.muted_until)}까지 답장할 수 없어요`),
        h('div', { class: 'hint' }, '욕설이 여러 번 감지돼 잠시 제한됐어요.')),
      h('button', { class: 'btn secondary sm', onclick: () => appealDialog('채팅 제한') }, '이의제기'));
    }
    if (r.replies_left <= 0) {
      return box(icon('clock'), h('div', { class: 'grow' }, h('b', null, i.last_message ? '아티스트의 다음 메시지를 기다리는 중' : '아티스트의 첫 메시지를 기다리는 중'),
        h('div', { class: 'hint' }, `아티스트 메시지 하나에 ${r.replies_per_msg}번까지 답장할 수 있어요.`)));
    }
    return null;
  }

  /* 오른쪽 정보 */
  function setPanel(open) {
    el.dataset.panel = open ? 'open' : 'closed';
    if (!isMobile()) localStorage.setItem(PANEL_KEY, open ? '1' : '0');
    main.querySelector('[aria-label="아티스트 정보"]')?.setAttribute('aria-expanded', String(open));
    if (open) panel.querySelector('button, a')?.focus();
  }
  function drawPanel(d, room) {
    const i = d.idol, r = d.room || {}, s = i.subscription;
    const sig = JSON.stringify([i, r]);
    if (sig === st.sig) return;
    st.sig = sig;
    const p = S.policy;
    const tool = (ic, label, fn) => h('button', { class: 'list-row', onclick: () => { if (isMobile()) setPanel(false); fn(); } }, icon(ic), h('span', { class: 'mid' }, label));
    const [sl, tone] = s ? subState(s) : ['', ''];
    panel.replaceChildren(
      h('div', { class: 'panel-head' }, h('h2', null, '정보'), h('button', { class: 'icon-btn', 'aria-label': '정보 닫기', onclick: () => setPanel(false) }, icon('close'))),
      h('div', { class: 'panel-sec profile-top' }, avatar(i, 72), h('h2', null, i.name),
        h('div', { class: 'muted small' }, i.agency ? i.agency.name : '개인 활동'), i.bio && h('p', { class: 'small' }, i.bio)),
      h('div', { class: 'panel-sec' }, kv([
        ['구독자', `${i.subscribers.toLocaleString()}명`],
        i.activity && [`최근 ${i.activity.window_days}일`, `${i.activity.chars_7d.toLocaleString()}자 / ${i.activity.min_chars}자`],
        ['구독료', `${won(i.price)} · ${p.sub_days}일`],
      ])),
      s && h('div', { class: 'panel-sec' }, h('h3', null, '내 구독'), kv([
        ['상태', status([sl, tone])],
        ['이용 기간', `${dateText(s.started_at)} ~ ${dateText(s.expires_at)}`],
        r.day_count && ['구독', `${r.day_count}일째`],
        r.next_sub && ['다음 이용권', `${dateText(r.next_sub.started_at)} ~ ${dateText(r.next_sub.expires_at)}`],
      ]), h('div', { class: 'row', style: 'gap:6px;margin-top:10px;flex-wrap:wrap' },
        r.can_renew && h('button', { class: 'btn sm', onclick: () => renew(i, room) }, '연장하기'),
        i.subscribed && h('button', { class: 'btn secondary sm', onclick: () => unsubscribe(i, r, room) }, '구독 해지'),
        !i.subscribed && i.status === 'active' && h('button', { class: 'btn sm', onclick: () => subscribeFlow(i) }, '다시 구독'))),
      h('div', { class: 'panel-sec', style: 'padding:6px 0' }, h('h3', { style: 'padding:8px 20px 0' }, '대화방'),
        toggle('알림', !r.notify_muted, v => roomSet(i.id, { muted: !v })),
        toggle('즐겨찾기', r.favorite, v => roomSet(i.id, { favorite: v })),
        toggle('목록 위에 고정', r.pinned, v => roomSet(i.id, { pinned: v }))),
      h('div', { class: 'panel-sec' }, h('h3', null, '내 닉네임'),
        h('div', { class: 'row', style: 'justify-content:space-between;gap:8px' }, h('span', null, r.nickname || S.me.name),
          h('button', { class: 'btn secondary sm', onclick: () => changeNick(i, r, room) }, '바꾸기')),
        h('p', { class: 'hint', style: 'margin-top:4px' }, '아티스트가 메시지에서 이 이름으로 불러 줘요.')),
      h('div', { class: 'panel-sec', style: 'padding:6px 0' }, h('h3', { style: 'padding:8px 20px 0' }, '도구'),
        tool('search', '대화 검색', () => room.openSearch()),
        tool('box', '대화방 서랍 (사진 · 음성 · 링크)', () => room.openDrawer()),
        tool('pin', '내 고정 메시지', () => room.openPins()),
        tool('download', '대화 내보내기 (txt)', () => room.exportChat(i.name, m => m.sender === 'idol' ? i.name : r.nickname || '나')),
        tool('smile', '이모티콘 만들기', () => navigate(`/emoticons?back=/chats/${i.id}`))),
      h('div', { class: 'panel-sec' }, h('h3', null, '이용 안내'),
        h('p', { class: 'small pre' }, `아티스트가 ${p.window_days}일 동안 ${p.min_chars}자 이상 보내지 않으면 구독료를 전액 환불해요. 그 아티스트는 영구 정지되고, 소속사가 있으면 소속사 전체가 함께 정지돼요.\n\n아티스트 메시지 하나에 ${p.reply.per_msg}번까지 답장할 수 있어요. 답장 글자 수는 첫날 ${p.reply.base}자에서 하루에 ${p.reply.step}자씩 늘어 ${p.reply.max}자까지 늘어요.`)));
  }
  async function renew(i, room) {
    const p = S.policy, s = i.subscription;
    if (!await confirmBox(`${i.name} 구독 연장`, `${won(i.price)} · ${p.sub_days}일\n지금 이용권이 끝나는 ${dateText(s.expires_at)}부터 이어서 시작해요.\n결제: 시험 결제 (실제 돈이 나가지 않음)`, '연장하기')) return;
    try { await api(`/idols/${i.id}/renew`, {}); toast('구독을 연장했어요'); room.reload(); reloadList(); } catch (e) { toast(e.message); }
  }
  async function unsubscribe(i, r, room) {
    const text = `해지하면 지금 바로 새 메시지를 받을 수 없고, 일반 해지는 환불되지 않아요.${r.next_sub ? '\n미리 산 다음 이용권은 해지하면서 전액 환불돼요.' : ''}\n지난 대화는 계속 볼 수 있어요.`;
    if (!await confirmBox(`${i.name} 구독 해지`, text, '해지하기', { danger: true })) return;
    try { await api(`/idols/${i.id}/unsubscribe`, {}); toast('해지했어요'); room.reload(); reloadList(); } catch (e) { toast(e.message); }
  }
  async function changeNick(i, r, room) {
    const v = await promptBox(`${i.name}에게 불릴 닉네임`, { label: '닉네임 (1~10자)', value: r.nickname || S.me.name, max: 10 });
    if (!v) return;
    try { await api(`/idols/${i.id}/nickname`, { nickname: v }); toast('닉네임을 바꿨어요'); st.sig = ''; room.reload(); } catch (e) { toast(e.message); }
  }

  /* ───────── 구독 시작 ───────── */
  async function subscribeFlow(i) {
    const p = S.policy;
    const ok = await confirmBox(`${i.name} 구독`, h('div', { class: 'stack', style: 'gap:12px' }, kv([
      ['구독료', won(i.price)], ['이용 기간', `${p.sub_days}일`], ['결제', '시험 결제 (실제 돈이 나가지 않음)'],
    ]), h('p', { class: 'hint' }, `아티스트가 ${p.window_days}일 동안 ${p.min_chars}자 미만으로 보내면 전액 환불돼요.`)), '구독하기');
    if (!ok) return;
    try { await api(`/idols/${i.id}/subscribe`, {}); }
    catch (e) { return toast(e.message); }
    reconnect();
    const nick = await promptBox(`${i.name}에게 불릴 닉네임`, { label: '닉네임 (1~10자)', value: (S.me.name || '').slice(0, 10), max: 10, hint: '아티스트가 메시지에서 이 이름으로 불러 줘요. 나중에 바꿀 수 있어요.' });
    if (nick) await api(`/idols/${i.id}/nickname`, { nickname: nick }).catch(e => toast(e.message));
    await loadList();
    st.roomId === i.id ? st.room?.reload() : navigate(`/chats/${i.id}`);
  }

  /* ───────── 찾기 ───────── */
  async function findPage() {
    const { el: pg, inner } = page('아티스트 찾기');
    main.replaceChildren(pg);
    const q = h('input', { class: 'input', type: 'search', placeholder: '이름 · 소속사로 찾기', 'aria-label': '아티스트 검색' });
    const out = h('div', null, skeletonRows(5));
    inner.append(h('div', { style: 'margin-bottom:16px' }, q), out);
    let list;
    try { list = (await api('/idols')).idols; } catch (e) { out.replaceChildren(errorBox(e, findPage)); return; }
    const draw = () => {
      const t = q.value.trim().toLowerCase();
      const hit = i => !t || i.name.toLowerCase().includes(t) || (i.agency?.name || '').toLowerCase().includes(t);
      const act = list.filter(i => i.status === 'active' && hit(i)), ban = list.filter(i => i.status !== 'active' && hit(i));
      out.replaceChildren(
        h('section', { class: 'section' }, h('div', { class: 'section-h' }, h('h2', null, '활동 중'), h('span', { class: 'muted' }, `${act.length}명`)),
          act.length ? h('div', { class: 'list' }, act.map(i => h('a', { class: 'list-row artist-row', href: i.subscription ? `/chats/${i.id}` : `/artists/${i.id}`, 'data-link': '' },
            avatar(i, 46), h('div', { class: 'mid' }, h('div', { class: 't' }, i.name),
              h('div', { class: 's' }, `${i.agency ? i.agency.name : '개인 활동'} · 구독자 ${i.subscribers.toLocaleString()}명 · 최근 ${i.activity?.window_days || 7}일 ${(i.activity?.chars_7d || 0).toLocaleString()}자`)),
            h('div', { class: 'r' }, i.subscribed ? status(['구독 중', 'ok']) : h('span', { class: 'price' }, won(i.price)))))) : h('p', { class: 'hint' }, '맞는 아티스트가 없어요.')),
        ban.length ? h('section', { class: 'section' }, h('div', { class: 'section-h' }, h('h2', null, '정지된 아티스트'), h('span', { class: 'muted' }, `${ban.length}명`)),
          h('div', { class: 'list' }, ban.map(i => h('div', { class: 'list-row' }, avatar(i, 40),
            h('div', { class: 'mid' }, h('div', { class: 't' }, i.name, h('span', { class: 'muted small', style: 'margin-left:6px;font-weight:400' }, i.agency ? i.agency.name : '개인')),
              h('div', { class: 's' }, `${i.banned_at ? dateText(i.banned_at) + ' · ' : ''}${i.ban_reason || ''}`)))))) : null);
    };
    q.addEventListener('input', draw);
    draw();
  }

  /* ───────── 아티스트 소개 (구독 전) ───────── */
  async function artistPage(id) {
    const { el: pg, inner } = page('아티스트', { back: '/find' });
    main.replaceChildren(pg);
    inner.append(skeletonRows(3));
    let r;
    try { r = await api('/idols/' + id); } catch (e) { inner.replaceChildren(errorBox(e, () => artistPage(id))); return; }
    const i = r.idol, p = S.policy, off = i.status !== 'active';
    document.title = `${i.name} · Pulse`;
    const cta = off ? h('button', { class: 'btn lg', disabled: true }, '구독할 수 없는 아티스트')
      : i.subscribed ? h('a', { class: 'btn lg', href: `/chats/${i.id}`, 'data-link': '' }, icon('chat'), '대화방 열기')
        : h('button', { class: 'btn lg', onclick: () => subscribeFlow(i) }, i.subscription ? `${won(i.price)} 다시 구독하기` : `${won(i.price)}에 구독하기`);
    inner.replaceChildren(
      h('div', { class: 'profile-top', style: 'padding:8px 0 20px' }, avatar(i, 96), h('h2', null, i.name),
        h('div', { class: 'muted' }, i.agency ? i.agency.name : '개인 활동'), i.bio && h('p', null, i.bio),
        off && h('div', { class: 'notice-box bad', style: 'margin-top:10px' }, h('b', null, '정지된 아티스트'), h('br'), i.ban_reason)),
      h('div', { class: 'stats' },
        h('div', null, h('span', null, '구독자'), h('b', null, `${i.subscribers.toLocaleString()}명`)),
        h('div', null, h('span', null, `최근 ${p.window_days}일 작성`), h('b', null, i.activity ? `${i.activity.chars_7d.toLocaleString()}자` : '-')),
        h('div', null, h('span', null, '구독료'), h('b', null, won(i.price)), h('small', null, `${p.sub_days}일 이용`))),
      h('section', { class: 'section' }, h('div', { class: 'section-h' }, h('h2', null, '활동 보장')),
        h('p', { class: 'notice-box' }, `아티스트가 ${p.window_days}일 동안 ${p.min_chars}자 이상 메시지를 보내지 않으면 구독료를 전액 환불해 드려요. 그 아티스트는 영구 정지되고, 소속사가 있으면 소속사 전체가 함께 정지돼요.`)),
      h('section', { class: 'section' }, h('div', { class: 'section-h' }, h('h2', null, '이용 안내')),
        h('ul', { class: 'small', style: 'margin:0;padding-left:18px;line-height:1.8;color:var(--text-2)' },
          h('li', null, `아티스트 메시지 하나에 ${p.reply.per_msg}번까지 답장할 수 있어요.`),
          h('li', null, `답장 글자 수는 첫날 ${p.reply.base}자에서 하루에 ${p.reply.step}자씩 늘어 ${p.reply.max}자까지 늘어요.`),
          h('li', null, '아티스트가 내 닉네임을 불러 줘요.'),
          h('li', null, '답장에 사진과 음성 메시지를 보낼 수 있어요.'),
          h('li', null, '결제는 시험 결제로 기록돼요. 실제 돈은 나가지 않아요.'))),
      h('div', { class: 'row', style: 'gap:8px' }, cta));
  }

  /* ───────── 마이 ───────── */
  async function mePage() {
    const { el: pg, inner } = page('마이');
    main.replaceChildren(pg);
    inner.append(skeletonRows(4));
    let me;
    try { me = await loadMe(); } catch (e) { inner.replaceChildren(errorBox(e, mePage)); return; }
    const now = me.now || Date.now() / 1000;
    const active = me.subscriptions.filter(s => s.status === 'active' && s.started_at <= now);
    const muted = me.muted_until && me.muted_until > now;
    const pendingMute = (me.appeals || []).some(a => a.status === 'pending' && a.target === 'mute');
    const subRows = me.subscriptions.map(s => {
      const [l, tone] = subState(s, now);
      return h('tr', null,
        h('td', null, h('div', { class: 'who' }, avatar({ name: s.idol_name, color: s.color }, 28), s.idol_name)),
        h('td', { class: 'n' }, won(s.amount)),
        h('td', null, `${dateText(s.started_at)} ~ ${dateText(s.expires_at)}`),
        h('td', null, status([l, tone])),
        h('td', null, s.pay_status ? status([PAY_LABEL[s.pay_status] || s.pay_status, s.pay_status === 'paid' ? '' : 'info']) : '-'));
    });
    inner.replaceChildren(h('h1', { class: 'page-title pc-only' }, '마이'),
      h('div', { class: 'profile-top', style: 'flex-direction:row;text-align:left;gap:16px;padding:0 0 20px;align-items:center' }, avatar(me, 64),
        h('div', { class: 'grow' }, h('h2', { style: 'margin:0' }, me.name), h('div', { class: 'muted small' }, `아이디 ${me.username}`), me.bio && h('div', { class: 'small' }, me.bio)),
        h('a', { class: 'btn secondary sm', href: '/settings', 'data-link': '' }, '프로필 수정')),
      h('div', { class: 'stats' },
        h('div', null, h('span', null, '이용 중인 구독'), h('b', null, `${active.length}개`)),
        h('div', null, h('span', null, '이용 중 구독료'), h('b', null, won(active.reduce((n, s) => n + s.amount, 0)))),
        h('div', null, h('span', null, '받은 환불'), h('b', null, won(me.refund_total)), h('small', null, `${me.refunds.length}건`))),
      muted && h('section', { class: 'section' }, h('div', { class: 'notice-box warn' }, h('b', null, `${dateTime(me.muted_until)}까지 답장할 수 없어요`), h('br'),
        '욕설이 여러 번 감지돼 잠시 제한됐어요. 잘못된 제한이라면 이의제기를 보내 주세요.',
        h('div', { style: 'margin-top:8px' }, pendingMute ? h('span', { class: 'hint' }, '이의제기를 검토하고 있어요.')
          : h('button', { class: 'btn secondary sm', onclick: async () => { if (await appealDialog('채팅 제한')) mePage(); } }, '이의제기')))),
      h('section', { class: 'section' }, h('div', { class: 'section-h' }, h('h2', null, '구독 내역'), h('span', { class: 'muted' }, `${me.subscriptions.length}건`)),
        me.subscriptions.length ? h('div', { class: 'table-wrap' }, h('table', { class: 't' },
          h('thead', null, h('tr', null, h('th', null, '아티스트'), h('th', { class: 'n' }, '금액'), h('th', null, '이용 기간'), h('th', null, '구독 상태'), h('th', null, '결제 상태'))),
          h('tbody', null, subRows))) : h('p', { class: 'hint' }, '아직 구독한 적이 없어요.')),
      h('section', { class: 'section', id: 'refunds' }, h('div', { class: 'section-h' }, h('h2', null, '환불 내역'), h('span', { class: 'muted' }, `${me.refunds.length}건`)),
        me.refunds.length ? h('div', { class: 'list' }, me.refunds.map(r => h('button', { class: 'list-row', onclick: () => refundDialog(r.id) },
          icon('refund'), h('div', { class: 'mid' }, h('div', { class: 't' }, `${r.idol_name} · ${won(r.amount)}`), h('div', { class: 's' }, `${stamp(r.created_at)} · ${r.reason}`)),
          h('span', { class: 'r' }, '자세히', icon('next'))))) : h('p', { class: 'hint' }, '환불받은 내역이 없어요.')),
      me.appeals?.length ? h('section', { class: 'section' }, h('div', { class: 'section-h' }, h('h2', null, '이의제기')), appealList(me.appeals)) : null,
      h('section', { class: 'section' }, h('div', { class: 'list' },
        h('a', { class: 'list-row', href: '/emoticons?back=/me', 'data-link': '' }, icon('smile'), h('span', { class: 'mid' }, '내 이모티콘 만들기'), icon('next')),
        h('a', { class: 'list-row', href: '/settings', 'data-link': '' }, icon('gear'), h('span', { class: 'mid' }, '설정 · 로그아웃'), icon('next')))));
    const rid = query().refund;
    if (rid) { history.replaceState(null, '', '/me'); refundDialog(rid); }
  }

  /* ───────── 주소에 따라 ───────── */
  function setNav(p) {
    rail.querySelectorAll('[data-nav]').forEach(a => {
      const n = a.dataset.nav;
      const cur = n === '/' ? (p === '/' || p.startsWith('/chats')) : p.startsWith(n) || (n === '/find' && p.startsWith('/artists'));
      a.setAttribute('aria-current', cur ? 'page' : 'false');
    });
  }
  function routeTo(p) {
    setNav(p);
    const m = p.match(/^\/chats\/(\d+)$/);
    if (m) {
      el.dataset.view = 'room';
      if (!isMobile()) el.dataset.panel = localStorage.getItem(PANEL_KEY) === '0' || innerWidth < 1280 ? 'closed' : 'open';
      else el.dataset.panel = 'closed';
      openRoom(+m[1]);
      return;
    }
    closeRoom();
    el.dataset.panel = 'closed';
    drawList();
    const a = p.match(/^\/artists\/(\d+)$/);
    if (p === '/') {
      el.dataset.view = 'list';
      document.title = 'Pulse';
      main.replaceChildren(empty('대화방을 골라 주세요', '왼쪽 목록에서 아티스트를 고르면 대화가 열려요.', h('a', { class: 'btn secondary sm', href: '/find', 'data-link': '' }, icon('search'), '아티스트 찾기')));
      return;
    }
    el.dataset.view = 'page';
    if (p === '/find') { document.title = '찾기 · Pulse'; findPage(); }
    else if (a) artistPage(+a[1]);
    else if (p === '/me') { document.title = '마이 · Pulse'; mePage(); }
    else if (p === '/notifications') { document.title = '알림 · Pulse'; notificationsPage(main); }
    else if (p === '/settings') { document.title = '설정 · Pulse'; settingsPage(main); }
    else if (p === '/emoticons') { document.title = '이모티콘 만들기 · Pulse'; studioPage(main, { back: '/me' }); }
    else navigate('/', { replace: true });
  }

  /* ───────── 실시간 ───────── */
  const offs = [
    on('unread', n => { badge.noti.hidden = !n; badge.noti.textContent = n > 99 ? '99+' : n; }),
    on('rt:message', d => {
      reloadList();
      if (d.sender !== 'idol' || st.roomId === d.idol_id) return;
      const i = st.idols?.find(x => x.id === d.idol_id);
      if (i?.room?.muted || !S.me?.prefs?.messages) return;
      const text = `${d.name || i?.name || '아티스트'}의 새 메시지`;
      if (document.visibilityState === 'visible') toast(text, { label: '보기', onClick: () => navigate(`/chats/${d.idol_id}`) });
      else if (S.me.prefs.browser && window.Notification?.permission === 'granted') {
        try { const n = new Notification(text, { tag: 'pulse-room-' + d.idol_id, icon: '/icon-192.png' }); n.onclick = () => { focus(); navigate(`/chats/${d.idol_id}`); }; } catch (e) { /* 안 되는 브라우저 */ }
      }
      if (S.me.prefs.sound) beep();
    }),
    on('rt:read', reloadList), on('rt:room', reloadList),
    on('rt:subscribed', () => { reconnect(); reloadList(); }),
    on('rt-status', live => { if (live) reloadList(); }),
    on('profile', () => { st.sig = ''; }),
  ];
  badge.noti.hidden = !S.unread; badge.noti.textContent = S.unread;
  loadList();

  return {
    el,
    route: routeTo,
    destroy() { closeRoom(); offs.forEach(f => f()); el.remove(); },
  };
}

