/* 대화방 — 팬 화면과 아티스트 화면이 함께 쓴다.
   메시지는 번호(id)로 기억해 두고 바뀐 것만 다시 그린다. 새 소식은 실시간 연결로 받고, 끊겼을 때는 짧게 다시 확인한다. */
import { api, ApiError, clientId, clock, dayLabel, debounce, download, finePointer, h, icon, on, richText, S, secText, shortStamp, upload } from './core.js';
import { avatar, confirmBox, dialog, empty, lightbox, menu, onLongPress, promptBox, skeletonChat, toast } from './ui.js';
import { state as rt } from './realtime.js';
import { navigate } from './router.js';

export const REACTIONS = [['heart', '좋아요'], ['like', '최고예요'], ['check', '확인했어요'], ['laugh', '웃겨요'], ['wow', '놀라워요'], ['sad', '슬퍼요']];
const REACT_LABEL = Object.fromEntries(REACTIONS);
const MEDIA_LABEL = { image: '사진', video: '영상', voice: '음성 메시지', emoticon: '이모티콘' };
const players = new Map();          // 음성 재생기 (다시 그려도 재생이 끊기지 않게)

export function previewOf(m) {
  if (!m) return '';
  if (m.kind === 'deleted') return '삭제된 메시지';
  return MEDIA_LABEL[m.kind] || m.content || '';
}

/**
 * opt.role: 'fan' | 'idol'
 * opt.urls: { list, send, read, search, drawer, pins? }
 * opt.head / opt.strip: 방 위쪽에 붙일 요소
 * opt.onData(data): 서버 응답(방 정보 · 아티스트 · 공지)이 올 때마다
 * opt.limit(): 글자 수 한도 · opt.meta(): 입력창 아래 안내 · opt.locked(): 보낼 수 없을 때 보여 줄 요소(없으면 null)
 * opt.mediaKinds(): 보낼 수 있는 첨부 종류 · opt.chips: 입력창 위 버튼 · opt.onSent(result, body)
 * opt.nameOf(m) / opt.avatarOf(m): 상대 이름과 사진 · opt.idolId: 실시간 소식 구분용
 */
export function createRoom(opt) {
  const mine = m => m.sender === opt.role;
  const st = { msgs: new Map(), pending: [], cursor: 0, hasMore: false, detached: false, data: null, readAt: null,
    readSent: 0, query: '', replyTo: null, counts: {}, loading: false, olderBusy: false, newCount: 0, alive: true, cache: new Map() };

  const list = h('div', { class: 'room-list', role: 'log', 'aria-label': '대화 내용', 'aria-live': 'polite' });
  const scroller = h('div', { class: 'room-scroll', tabindex: '-1' }, skeletonChat());
  const jumpBtn = h('button', { class: 'room-jump', hidden: true, onclick: () => goLatest() }, icon('arrowDown'), h('span', null, '최신 메시지'));
  const noticeBox = h('div', { hidden: true });
  const searchBox = h('div', { hidden: true });
  const dock = h('div');
  const el = h('section', { class: 'room', 'aria-label': '대화방' }, opt.head, opt.strip, searchBox, noticeBox, scroller, jumpBtn, dock);
  const nearBottom = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 140;
  const bottom = () => { scroller.scrollTop = scroller.scrollHeight; };
  // 대화 칸 안에서만 움직인다 (scrollIntoView 는 바깥 화면까지 밀어 올린다)
  const center = (node, smooth) => {
    const top = node.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop - scroller.clientHeight / 2 + node.offsetHeight / 2;
    scroller.scrollTo({ top: Math.max(0, top), behavior: smooth ? 'smooth' : 'auto' });
  };

  /* ───────── 불러오기 ───────── */
  const url = (q = '') => opt.urls.list + (q ? (opt.urls.list.includes('?') ? '&' : '?') + q : '');
  async function initial() {
    let d;
    try { d = await api(url()); }
    catch (e) {
      if ((e.status === 403 || e.status === 404) && opt.onGone) return opt.onGone(e);
      scroller.replaceChildren(h('div', { class: 'room-list' }, empty('불러오지 못했어요', e.message, h('button', { class: 'btn secondary sm', onclick: initial }, icon('refresh'), '다시 시도'), 'alert')));
      return;
    }
    if (!st.alive) return;
    st.msgs.clear(); st.cache.clear();
    put(d.messages);
    st.hasMore = d.has_more; st.cursor = d.cursor || 0; st.detached = false;
    st.readAt = opt.role === 'fan' ? d.room?.last_read_id || 0 : d.last_read_id || 0;
    applyData(d);
    scroller.replaceChildren(list);
    render();
    const div = list.querySelector('.unread-sep');
    if (div) { center(div); if (nearBottom()) bottom(); }
    else bottom();
    markRead();
  }
  let busy = false, again = false;
  async function delta() {
    if (!st.data || busy) { again = !!st.data; return; }
    busy = true;
    try {
      const d = await api(url('since=' + st.cursor));
      if (!st.alive) return;
      const before = nearBottom();
      let added = 0;
      for (const m of d.messages) {
        if (st.detached && !st.msgs.has(m.id) && m.id > maxId()) { st.newCount++; continue; }
        if (!st.msgs.has(m.id) && !mine(m)) added++;
        st.msgs.set(m.id, m);
        dropPending(m);
      }
      st.cursor = Math.max(st.cursor, d.cursor || 0);
      applyData(d);
      render();
      if (before) { bottom(); markRead(); }
      else if (added) { st.newCount += added; showJump(); }
    } catch (e) {
      if (e.status === 403 || e.status === 404) opt.onGone?.(e);
    } finally {
      busy = false;
      if (again) { again = false; delta(); }
    }
  }
  async function latestCounts() {        // 아티스트: 팬들이 읽은 수 새로 받기
    if (opt.role !== 'idol' || st.detached) return;
    try { const d = await api(url()); if (st.alive) { put(d.messages); applyData(d); render(); } } catch (e) { /* 다음에 다시 */ }
  }
  async function older() {
    if (st.olderBusy || !st.hasMore) return;
    st.olderBusy = true;
    const first = Math.min(...st.msgs.keys());
    const h0 = scroller.scrollHeight, t0 = scroller.scrollTop;
    try {
      const d = await api(url('before=' + first));
      put(d.messages);
      st.hasMore = d.has_more;
      render();
      scroller.scrollTop = t0 + (scroller.scrollHeight - h0);
    } catch (e) { toast(e.message); }
    finally { st.olderBusy = false; }
  }
  async function around(id) {
    const d = await api(url('around=' + id));
    st.msgs.clear();
    put(d.messages);
    st.hasMore = d.has_more;
    st.detached = true;
    applyData(d);
    render();
    showJump();
  }
  async function goLatest() {
    jumpBtn.hidden = true; st.newCount = 0;
    if (st.detached) { await initial(); return; }
    bottom(); markRead();
  }
  function showJump() {
    jumpBtn.hidden = false;
    jumpBtn.lastChild.textContent = st.newCount ? `새 메시지 ${st.newCount}개` : '최신 메시지';
  }
  const put = arr => { for (const m of arr) { st.msgs.set(m.id, m); dropPending(m); } };
  const maxId = () => Math.max(0, ...st.msgs.keys());
  function dropPending(m) {
    const k = st.pending.findIndex(p => (m.client_id && p.cid === m.client_id) || p.id === m.id);
    if (k >= 0) st.pending.splice(k, 1);
  }
  function applyData(d) {
    st.data = { ...st.data, ...d };
    if (d.unread_counts) Object.assign(st.counts, d.unread_counts);
    drawNotice();
    opt.onData?.(st.data, api_);
    drawDock();
  }

  /* ───────── 읽음 ───────── */
  const markRead = debounce(async () => {
    if (!st.alive || st.detached || document.visibilityState !== 'visible' || !nearBottom()) return;
    let top = 0;
    for (const m of st.msgs.values()) if (m.sender !== opt.role && m.sender !== 'system' && m.id > top) top = m.id;
    if (!top || top <= st.readSent) return;
    st.readSent = top;
    try { await api(opt.urls.read, { last_id: top }); } catch (e) { st.readSent = 0; }
  }, 500);
  scroller.addEventListener('scroll', () => {
    if (scroller.scrollTop < 240 && st.hasMore) older();
    if (nearBottom()) { if (!st.detached) { jumpBtn.hidden = true; st.newCount = 0; } markRead(); }
  }, { passive: true });

  /* ───────── 그리기 ───────── */
  function render() {
    const nodes = [];
    if (!st.hasMore && opt.intro) nodes.push(keep('intro', opt.intro(), () => opt.intro()));
    if (st.hasMore) nodes.push(keep('more', 'more', () => h('div', { class: 'room-more' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), ' 이전 메시지 불러오는 중')));
    const arr = [...st.msgs.values()].sort((a, b) => a.created_at - b.created_at || a.id - b.id);
    const all = st.detached ? arr : arr.concat(st.pending);
    let lastDay = '', unreadShown = false;
    all.forEach((m, k) => {
      const day = new Date(m.created_at * 1000).toDateString();
      if (day !== lastDay) { lastDay = day; nodes.push(keep('d' + day, day, () => h('div', { class: 'day-sep', role: 'separator' }, dayLabel(m.created_at)))); }
      if (!unreadShown && st.readAt && m.id && m.id > st.readAt && m.sender !== opt.role && m.sender !== 'system' && !m.cid) {
        unreadShown = true;
        nodes.push(keep('unread', 'u', () => h('div', { class: 'unread-sep', role: 'separator' }, '여기부터 안 읽은 메시지')));
      }
      const prev = all[k - 1], next = all[k + 1];
      const first = !same(prev, m), last = !same(m, next);
      if (m.cid) nodes.push(keep('p' + m.cid, JSON.stringify([m.status, m.progress, first, last, m.error]), () => pendingEl(m, first, last)));
      else nodes.push(keep('m' + m.id, sig(m, first, last), () => msgEl(m, first, last)));
    });
    sync(list, nodes);
  }
  function same(a, b) {
    if (!a || !b || a.sender === 'system' || b.sender === 'system') return false;
    const who = x => x.cid ? opt.role + ':me' : x.sender + ':' + (x.sender === 'fan' && opt.role === 'idol' ? x.user_id : '');
    return who(a) === who(b) && Math.floor(a.created_at / 60) === Math.floor(b.created_at / 60) &&
      new Date(a.created_at * 1000).toDateString() === new Date(b.created_at * 1000).toDateString();
  }
  function sig(m, first, last) {
    return JSON.stringify([m.kind, m.content, m.edited, m.reactions, m.my_reaction, m.pinned, m.reply, first, last, st.query,
      readMark(m), m.fan_name, m.fan_avatar, opt.role === 'fan' ? st.data?.idol?.avatar : 0, canReact(m), m.removed_by_admin]);
  }
  function keep(key, s, make) {
    const c = st.cache.get(key);
    if (c && c.sig === s) return c.el;
    const e = make();
    st.cache.set(key, { sig: s, el: e });
    return e;
  }
  function sync(parent, nodes) {
    let cur = parent.firstChild;
    for (const n of nodes) {
      if (n === cur) { cur = cur.nextSibling; continue; }
      parent.insertBefore(n, cur);
    }
    while (cur) { const nx = cur.nextSibling; cur.remove(); cur = nx; }
  }
  function readMark(m) {
    if (!mine(m) || m.kind === 'deleted') return null;
    if (opt.role === 'fan') return m.id > (st.data?.room?.idol_read_upto || 0) ? '1' : null;
    const n = st.counts[m.id] ?? st.counts[String(m.id)];
    return n ? String(n) : null;
  }

  function msgEl(m, first, last) {
    if (m.sender === 'system') {
      return h('div', { class: 'msg sys-msg first', dataset: { id: m.id } }, h('div', { class: 'msg-body' },
        h('div', { class: 'msg-name' }, '운영 안내'),
        h('div', { class: 'msg-row' }, h('div', { class: 'bubble sys', tabindex: '0' }, m.content), h('div', { class: 'msg-meta' }, clock(m.created_at)))));
    }
    const me = mine(m);
    const bubble = bubbleEl(m, me);
    const mark = readMark(m);
    const meta = h('div', { class: 'msg-meta' },
      mark && h('span', { class: 'unread-n', title: opt.role === 'fan' ? '아티스트가 아직 읽지 않았어요' : `아직 읽지 않은 팬 ${mark}명` }, mark),
      m.edited && h('span', null, '수정됨'),
      last && h('time', null, clock(m.created_at)));
    const tools = m.kind === 'deleted' ? null : h('div', { class: 'msg-tools' },
      canReact(m) && h('button', { class: 'icon-btn', 'aria-label': '반응 남기기', onclick: e => openActions(m, e.currentTarget) }, icon('smile')),
      canReply(m) && h('button', { class: 'icon-btn', 'aria-label': '답장하기', onclick: () => startReply(m) }, icon('reply')),
      h('button', { class: 'icon-btn', 'aria-label': '메시지 메뉴', onclick: e => openActions(m, e.currentTarget) }, icon('more')));
    const reacts = reactEl(m);
    const who = me ? '나' : opt.nameOf(m);
    const body = h('div', { class: 'msg-body' },
      !me && first && h('div', { class: 'msg-name' }, who),
      h('div', { class: 'msg-row' }, h('span', { class: 'sr-only' }, `${who}, ${clock(m.created_at)}: `), bubble, meta, tools), reacts);
    if (m.kind !== 'deleted') {
      onLongPress(bubble, p => openActions(m, bubble, p));
      bubble.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target === bubble || e.key === 'ContextMenu') { e.preventDefault(); openActions(m, bubble); } });
    }
    return h('div', { class: 'msg' + (me ? ' me' : '') + (first ? ' first' : '') + (last ? ' last' : ''), dataset: { id: m.id } },
      !me && h('div', { class: 'av-slot' }, first && opt.avatarOf(m)), body);
  }
  function bubbleEl(m, me) {
    if (m.kind === 'deleted') return h('div', { class: 'bubble gone', tabindex: '0' }, m.removed_by_admin ? '운영정책에 따라 가려진 메시지예요' : '삭제된 메시지예요');
    const quote = m.reply && h('button', { class: 'quote', onclick: () => jumpTo(m.reply.id), 'aria-label': `${m.reply.name}의 메시지로 이동` },
      h('b', null, m.reply.sender === opt.role ? '나에게 답장' : `${m.reply.name}에게 답장`), h('span', null, m.reply.preview));
    if (m.kind === 'emoticon') return h('div', { class: 'bubble emo', tabindex: '0' }, quote, h('img', { src: m.emoticon, alt: '이모티콘', width: 120, height: 120, loading: 'lazy' }));
    if (m.kind === 'image' && m.media) return h('div', { class: 'bubble media', tabindex: '0' }, quote,
      h('img', { src: m.media.url, alt: '보낸 사진', loading: 'lazy', onclick: () => lightbox(m.media.url) }));
    if (m.kind === 'video' && m.media) return h('div', { class: 'bubble media', tabindex: '0' }, quote,
      h('video', { src: m.media.url, controls: true, preload: 'metadata', playsinline: true }));
    if (m.kind === 'voice' && m.media) return h('div', { class: 'bubble', tabindex: '0' }, quote, voiceEl(m.media));
    return h('div', { class: 'bubble', tabindex: '0' }, quote, richText(m.content || '', st.query));
  }
  function reactEl(m) {
    const r = m.reactions || {};
    const kinds = REACTIONS.map(x => x[0]).filter(k => r[k]);
    if (!kinds.length) return null;
    const can = canReact(m);
    return h('div', { class: 'reacts' }, kinds.map(k => h('button', {
      class: 'react' + (m.my_reaction === k ? ' mine' : ''), disabled: !can, 'aria-pressed': m.my_reaction === k ? 'true' : 'false',
      'aria-label': `${REACT_LABEL[k]} ${r[k]}`, onclick: () => can && react(m, m.my_reaction === k ? null : k),
    }, icon(k), r[k] > 1 || opt.role === 'idol' ? r[k] : '')));
  }
  function voiceEl(media) {
    let p = players.get(media.id);
    if (!p) { p = { audio: new Audio(), dur: media.duration || 0 }; p.audio.preload = 'none'; p.audio.src = media.url; players.set(media.id, p); }
    const a = p.audio;
    const btn = h('button', { class: 'play', 'aria-label': '재생' }, icon(a.paused ? 'play' : 'pause'));
    const bar = h('i');
    const tm = h('span', { class: 'tm' }, secText(p.dur));
    const track = h('div', { class: 'track', role: 'slider', 'aria-label': '재생 위치', tabindex: '0', 'aria-valuemin': 0, 'aria-valuemax': Math.round(p.dur) }, bar);
    const paint = () => {
      const d = isFinite(a.duration) && a.duration ? a.duration : p.dur;
      bar.style.width = d ? `${a.currentTime / d * 100}%` : '0';
      tm.textContent = secText(a.paused && !a.currentTime ? d : a.currentTime);
      btn.replaceChildren(icon(a.paused ? 'play' : 'pause'));
      btn.setAttribute('aria-label', a.paused ? '재생' : '일시 정지');
    };
    for (const ev of ['timeupdate', 'play', 'pause', 'ended', 'loadedmetadata']) a.addEventListener(ev, paint);
    a.addEventListener('ended', () => { a.currentTime = 0; });
    btn.onclick = () => {
      if (a.paused) { players.forEach(o => o !== p && o.audio.pause()); a.play().catch(() => toast('재생할 수 없어요.')); } else a.pause();
    };
    track.onclick = e => { const r = track.getBoundingClientRect(), d = a.duration || p.dur; if (d) { a.currentTime = (e.clientX - r.left) / r.width * d; } };
    track.onkeydown = e => { if (e.key === 'ArrowRight') a.currentTime += 3; if (e.key === 'ArrowLeft') a.currentTime -= 3; };
    paint();
    return h('div', { class: 'voice' }, btn, track, tm);
  }
  function pendingEl(p, first, last) {
    const content = p.kind === 'text' ? richText(p.body.content || '')
      : p.kind === 'emoticon' ? h('img', { src: p.preview, alt: '이모티콘', width: 120, height: 120 })
        : p.previewUrl && p.kind === 'image' ? h('img', { src: p.previewUrl, alt: '보내는 사진' })
          : `${MEDIA_LABEL[p.kind]} ${p.status === 'sending' && p.progress != null && p.progress < 1 ? Math.round(p.progress * 100) + '%' : ''}`;
    const failed = p.status === 'failed';
    return h('div', { class: 'msg me' + (first ? ' first' : '') + (failed ? ' failed' : ' pending') },
      h('div', { class: 'msg-body' },
        h('div', { class: 'msg-row' },
          h('div', { class: 'bubble' + (p.kind === 'emoticon' ? ' emo' : p.kind === 'image' && p.previewUrl ? ' media' : '') },
            p.reply && h('div', { class: 'quote' }, h('b', null, `${p.reply.name}에게 답장`), h('span', null, p.reply.preview)), content),
          h('div', { class: 'msg-meta' }, failed ? h('span', { class: 'fail' }, '보내지 못함') : h('span', { class: 'spinner', role: 'img', 'aria-label': '보내는 중' }))),
        failed && h('div', { class: 'row', style: 'margin-top:4px;gap:6px' }, h('span', { class: 'hint bad' }, p.error),
          h('button', { class: 'btn secondary sm', onclick: () => deliver(p) }, icon('refresh'), '다시 보내기'),
          h('button', { class: 'btn ghost sm', onclick: () => { st.pending.splice(st.pending.indexOf(p), 1); render(); } }, '지우기'))));
  }

  /* ───────── 메시지 동작 ───────── */
  const active = () => opt.role === 'idol' || st.data?.idol?.status === 'active';
  const canSend = () => !opt.locked?.(st.data);
  function canReact(m) {
    if (!active() || m.kind === 'deleted' || m.sender === 'system' || !m.id) return false;
    return opt.role === 'fan' ? m.sender === 'idol' : m.sender === 'fan';
  }
  function canReply(m) {
    if (!canSend() || m.kind === 'deleted' || m.sender === 'system' || !m.id) return false;
    return opt.role === 'fan' ? true : m.sender === 'idol';
  }
  function openActions(m, anchor, point) {
    if (m.kind === 'deleted') return;
    const me = mine(m);
    const items = [
      canReply(m) && { label: '답장', icon: 'reply', onClick: () => startReply(m) },
      m.kind === 'text' && { label: '복사', icon: 'copy', onClick: () => navigator.clipboard.writeText(m.content).then(() => toast('복사했어요'), () => toast('복사할 수 없어요')) },
      (m.kind === 'image' || m.kind === 'video') && { label: '크게 보기', icon: 'eye', onClick: () => lightbox(m.media.url, m.kind) },
      opt.role === 'fan' && m.sender !== 'system' && { label: m.pinned ? '내 고정 풀기' : '내 고정에 두기', icon: 'pin', onClick: () => pin(m) },
      opt.role === 'idol' && me && active() && { label: st.data?.notice?.id === m.id ? '공지 내리기' : '모든 팬에게 공지로 올리기', icon: 'megaphone', onClick: () => setNotice(st.data?.notice?.id === m.id ? null : m.id) },
      me && active() && m.kind === 'text' && { label: '수정', icon: 'edit', onClick: () => edit(m) },
      me && active() && '-',
      me && active() && { label: '삭제', icon: 'trash', danger: true, onClick: () => remove(m) },
    ].filter(Boolean);
    const head = previewOf(m).slice(0, 120);
    menu(anchor, items, {
      head, point: point && finePointer() ? point : null,
      top: canReact(m) ? close => h('div', { class: 'react-pick', role: 'group', 'aria-label': '반응' }, REACTIONS.map(([k, label]) => h('button', {
        'aria-label': label, title: label, 'aria-pressed': m.my_reaction === k ? 'true' : 'false',
        onclick: () => { close(); react(m, m.my_reaction === k ? null : k); },
      }, icon(k)))) : null,
    });
  }
  async function react(m, kind) {
    const old = { r: { ...(m.reactions || {}) }, mine: m.my_reaction };
    const r = { ...(m.reactions || {}) };
    if (m.my_reaction) { r[m.my_reaction]--; if (!r[m.my_reaction]) delete r[m.my_reaction]; }
    if (kind) r[kind] = (r[kind] || 0) + 1;
    m.reactions = r; m.my_reaction = kind; render();
    try { await api(`/messages/${m.id}/react`, { kind }); delta(); }
    catch (e) { m.reactions = old.r; m.my_reaction = old.mine; render(); toast(e.message); }
  }
  async function pin(m) {
    try { const r = await api(`/messages/${m.id}/pin`, {}); m.pinned = r.pinned; render(); toast(r.pinned ? '내 고정에 두었어요' : '고정을 풀었어요'); }
    catch (e) { toast(e.message); }
  }
  async function setNotice(id) {
    try { await api('/idol/notice', { message_id: id }); toast(id ? '모든 팬의 대화방 위에 공지로 올렸어요' : '공지를 내렸어요'); delta(); }
    catch (e) { toast(e.message); }
  }
  async function edit(m) {
    const v = await promptBox('메시지 수정', { value: m.content, max: opt.limit(st.data), multiline: true, ok: '수정' });
    if (v == null || v === m.content) return;
    try { await api(`/messages/${m.id}/edit`, { content: v }); toast('수정했어요'); delta(); } catch (e) { toast(e.message); }
  }
  async function remove(m) {
    const extra = opt.role === 'idol' && m.kind === 'text' ? '\n지운 메시지의 글자 수는 활동 기준에서도 빠져요.' : '';
    if (!await confirmBox('메시지 삭제', '지우면 상대 화면에서도 "삭제된 메시지"로 보여요.' + extra, '삭제', { danger: true })) return;
    try { await api(`/messages/${m.id}/delete`, {}); toast('삭제했어요'); delta(); } catch (e) { toast(e.message); }
  }
  function startReply(m) {
    st.replyTo = { id: m.id, name: mine(m) ? '나' : opt.nameOf(m), preview: previewOf(m).slice(0, 80) };
    drawDock();
    dock.querySelector('textarea')?.focus();
  }

  /* ───────── 공지 ───────── */
  function drawNotice() {
    const n = st.data?.notice;
    if (!n) { noticeBox.hidden = true; noticeBox.replaceChildren(); return; }
    noticeBox.hidden = false;
    noticeBox.replaceChildren(h('div', { class: 'room-notice', role: 'button', tabindex: '0', 'aria-label': '공지 메시지로 이동',
      onclick: e => { if (!e.target.closest('.icon-btn')) jumpTo(n.id); },
      onkeydown: e => { if (e.key === 'Enter') jumpTo(n.id); } },
    icon('megaphone'), h('span', { class: 'tx' }, h('b', null, '공지 '), previewOf(n)),
    opt.role === 'idol' && h('button', { class: 'icon-btn', 'aria-label': '공지 내리기', onclick: () => setNotice(null) }, icon('close'))));
  }

  /* ───────── 검색 ───────── */
  function openSearch() {
    if (!searchBox.hidden) { searchBox.querySelector('input')?.focus(); return; }
    let results = [], idx = -1;
    const inp = h('input', { class: 'input', type: 'search', placeholder: '대화 내용 검색', 'aria-label': '대화 내용 검색', autocomplete: 'off' });
    const res = h('div', { class: 'res', role: 'listbox', hidden: true });
    const cnt = h('span', { class: 'hint num', style: 'white-space:nowrap' });
    const go = k => { if (!results.length) return; idx = (k + results.length) % results.length; cnt.textContent = `${idx + 1}/${results.length}`; res.hidden = true; jumpTo(results[idx].id); };
    const run = debounce(async () => {
      const q = inp.value.trim();
      st.query = q; render();
      if (!q) { results = []; res.hidden = true; cnt.textContent = ''; return; }
      try { results = (await api(opt.urls.search + (opt.urls.search.includes('?') ? '&' : '?') + 'q=' + encodeURIComponent(q))).results; }
      catch (e) { results = []; cnt.textContent = ''; return toast(e.message); }
      idx = -1;
      cnt.textContent = results.length ? `${results.length}건` : '결과 없음';
      res.replaceChildren(...results.slice(0, 50).map((r, k) => h('button', { role: 'option', onclick: () => go(k) },
        h('small', null, `${r.sender === opt.role ? '나' : r.sender === 'idol' ? st.data?.idol?.name || '아티스트' : '팬'} · ${shortStamp(r.created_at)}`), r.snippet)));
      res.hidden = !results.length;
    }, 300);
    inp.addEventListener('input', run);
    inp.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); go(idx + 1); }
      if (e.key === 'Escape') close();
    });
    inp.addEventListener('focus', () => { if (results.length) res.hidden = false; });
    const close = () => { searchBox.hidden = true; searchBox.replaceChildren(); st.query = ''; render(); };
    searchBox.hidden = false;
    searchBox.replaceChildren(h('div', { class: 'room-search' }, icon('search'), inp, cnt,
      h('button', { class: 'icon-btn', 'aria-label': '이전 결과', onclick: () => go(idx + 1) }, icon('up')),
      h('button', { class: 'icon-btn', 'aria-label': '다음 결과', onclick: () => go(idx - 1) }, icon('down')),
      h('button', { class: 'icon-btn', 'aria-label': '검색 닫기', onclick: close }, icon('close')), res));
    inp.focus();
  }
  async function jumpTo(id) {
    let node = list.querySelector(`.msg[data-id="${id}"]`);
    if (!node) {
      try { await around(id); } catch (e) { return toast(e.message); }
      node = list.querySelector(`.msg[data-id="${id}"]`);
    }
    if (!node) return toast('메시지를 찾을 수 없어요.');
    center(node, true);
    node.classList.remove('flash'); void node.offsetWidth; node.classList.add('flash');
  }

  /* ───────── 입력창 ───────── */
  let ta = null;
  function drawDock() {
    const lock = opt.locked?.(st.data);
    if (lock) { if (dock.dataset.mode !== 'lock:' + lock.textContent) { dock.dataset.mode = 'lock:' + lock.textContent; dock.replaceChildren(lock); ta = null; } return; }
    if (dock.dataset.mode !== 'compose') { dock.dataset.mode = 'compose'; dock.replaceChildren(buildComposer()); }
    composerSync?.();
  }
  let composerSync = null;
  function buildComposer() {
    const saved = sessionStorage.getItem('draft:' + opt.urls.send) || '';
    ta = h('textarea', { rows: 1, placeholder: '메시지 입력', 'aria-label': '메시지 입력', value: saved, enterkeyhint: 'send' });
    const sendBtn = h('button', { class: 'send', 'aria-label': '보내기', disabled: true }, icon('send'));
    const metaL = h('span'), metaR = h('span', { class: 'num' });
    const replyBar = h('div');
    const panel = h('div', { hidden: true });
    const rec = h('div', { hidden: true });
    const emoBtn = h('button', { class: 'icon-btn', 'aria-label': '이모티콘', 'aria-expanded': 'false' }, icon('smile'));
    const attachBtn = h('button', { class: 'icon-btn', 'aria-label': '첨부' }, icon('plus'));
    const row = h('div', { class: 'composer-row' }, attachBtn, emoBtn, ta, sendBtn);
    composerSync = () => {
      const lim = opt.limit(st.data), n = ta.value.length;
      ta.style.height = 'auto'; ta.style.height = Math.min(160, ta.scrollHeight + 2) + 'px';
      metaL.textContent = opt.meta?.(st.data) || '';
      metaR.textContent = `${n}/${lim}`;
      metaR.className = 'num' + (n > lim ? ' over' : '');
      sendBtn.disabled = !ta.value.trim() || n > lim;
      attachBtn.hidden = !(opt.mediaKinds?.(st.data) || []).length;
      replyBar.replaceChildren(st.replyTo ? h('div', { class: 'composer-reply' }, icon('reply'),
        h('div', { class: 'tx' }, h('b', null, `${st.replyTo.name}에게 답장`), h('span', null, st.replyTo.preview)),
        h('button', { class: 'icon-btn', 'aria-label': '답장 취소', onclick: () => { st.replyTo = null; composerSync(); } }, icon('close'))) : '');
    };
    ta.addEventListener('input', () => { composerSync(); sessionStorage.setItem('draft:' + opt.urls.send, ta.value); });
    ta.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && finePointer()) { e.preventDefault(); sendText(); }
      if (e.key === 'Escape' && st.replyTo) { st.replyTo = null; composerSync(); }
    });
    sendBtn.onclick = sendText;
    function sendText() {
      const v = ta.value.trim();
      if (!v || v.length > opt.limit(st.data)) return;
      ta.value = ''; sessionStorage.removeItem('draft:' + opt.urls.send); composerSync();
      submit({ kind: 'text', body: { content: v } });
      ta.focus();
    }
    emoBtn.onclick = async () => {
      const open = panel.hidden;
      panel.hidden = !open; emoBtn.setAttribute('aria-expanded', String(open)); emoBtn.classList.toggle('on', open);
      if (!open) return;
      panel.replaceChildren(h('div', { class: 'emo-panel' }, h('span', { class: 'spinner' })));
      try {
        const r = await api('/emoticons');
        panel.replaceChildren(h('div', { class: 'emo-panel', role: 'list' },
          h('button', { onclick: () => navigate('/emoticons?back=' + encodeURIComponent(location.pathname)) }, icon('plus'), '만들기'),
          r.emoticons.map(e => h('button', { 'aria-label': `이모티콘 ${e.name} 보내기`, title: e.name,
            onclick: () => { panel.hidden = true; emoBtn.classList.remove('on'); submit({ kind: 'emoticon', body: { emoticon_id: e.id }, preview: e.url }); } },
          h('img', { src: e.url, alt: '' })))));
      } catch (e) { panel.replaceChildren(h('p', { class: 'hint' }, e.message)); }
    };
    attachBtn.onclick = () => {
      const kinds = opt.mediaKinds?.(st.data) || [];
      menu(attachBtn, [
        kinds.includes('image') && { label: '사진', icon: 'image', onClick: () => pickFile('image/*', f => sendImage(f)) },
        kinds.includes('video') && { label: '영상 (3분까지)', icon: 'video', onClick: () => pickFile('video/*', f => sendVideo(f)) },
        kinds.includes('voice') && { label: '음성 녹음 (2분까지)', icon: 'mic', onClick: () => record(row, rec) },
      ]);
    };
    // 붙여넣은 사진 보내기
    ta.addEventListener('paste', e => {
      const f = [...(e.clipboardData?.files || [])].find(x => x.type.startsWith('image/'));
      if (f && (opt.mediaKinds?.(st.data) || []).includes('image')) { e.preventDefault(); sendImage(f); }
    });
    return h('div', { class: 'composer' }, h('div', { class: 'composer-in' }, replyBar,
      opt.chips && h('div', { class: 'composer-chips' }, opt.chips(txt => { insert(txt); })), row, rec, panel,
      h('div', { class: 'composer-meta' }, metaL, metaR)));
  }
  function insert(txt) {
    if (!ta) return;
    const s = ta.selectionStart ?? ta.value.length;
    ta.value = ta.value.slice(0, s) + txt + ta.value.slice(ta.selectionEnd ?? s);
    ta.focus(); ta.selectionStart = ta.selectionEnd = s + txt.length;
    composerSync?.();
  }
  function pickFile(accept, cb) {
    const inp = h('input', { type: 'file', accept, style: 'display:none' });
    inp.onchange = () => { const f = inp.files[0]; inp.remove(); if (f) cb(f); };
    document.body.append(inp); inp.click();
  }
  async function sendImage(file) {
    const lim = S.policy?.media?.image?.bytes || 5 * 1024 * 1024;
    let blob = file;
    if (file.type !== 'image/gif') {
      try { blob = await shrink(file); } catch (e) { return toast('사진을 열 수 없어요. JPG·PNG·WEBP 사진을 골라 주세요.'); }
    }
    if (blob.size > lim) return toast(`사진이 너무 커요. ${Math.floor(lim / 1048576)}MB까지 보낼 수 있어요.`);
    submit({ kind: 'image', file: blob, previewUrl: URL.createObjectURL(blob) });
  }
  async function sendVideo(file) {
    const lim = S.policy?.media?.video || { bytes: 25 * 1048576, seconds: 180 };
    if (file.size > lim.bytes) return toast(`영상이 너무 커요. ${Math.floor(lim.bytes / 1048576)}MB까지 보낼 수 있어요.`);
    const dur = await new Promise(res => {
      const v = document.createElement('video'); v.preload = 'metadata';
      v.onloadedmetadata = () => { res(v.duration); URL.revokeObjectURL(v.src); };
      v.onerror = () => res(null);
      v.src = URL.createObjectURL(file);
    });
    if (dur && dur > lim.seconds + 1) return toast(`영상은 ${lim.seconds / 60}분까지 보낼 수 있어요.`);
    submit({ kind: 'video', file, duration: dur || null });
  }
  async function record(row, box) {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) return toast('이 브라우저에서는 음성 녹음을 할 수 없어요.');
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (e) { return toast('마이크를 쓸 수 있게 브라우저에서 허용해 주세요.'); }
    const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'].find(t => MediaRecorder.isTypeSupported(t));
    const r = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    const chunks = [], t0 = Date.now(), max = S.policy?.media?.voice?.seconds || 120;
    let cancelled = false;
    const tm = h('span', { class: 'tm', 'aria-live': 'off' }, '0:00');
    const tick = setInterval(() => { const s = (Date.now() - t0) / 1000; tm.textContent = `${secText(s)} / ${secText(max)}`; if (s >= max) r.stop(); }, 250);
    r.ondataavailable = e => e.data.size && chunks.push(e.data);
    r.onstop = () => {
      clearInterval(tick); stream.getTracks().forEach(t => t.stop());
      box.hidden = true; row.hidden = false;
      if (cancelled) return;
      const blob = new Blob(chunks, { type: (r.mimeType || 'audio/webm').split(';')[0] });
      const dur = Math.min(max, (Date.now() - t0) / 1000);
      if (dur < 1) return toast('너무 짧아요. 조금 더 길게 녹음해 주세요.');
      submit({ kind: 'voice', file: blob, duration: dur });
    };
    box.replaceChildren(h('div', { class: 'recorder', role: 'group', 'aria-label': '음성 녹음 중' }, h('span', { class: 'dot', 'aria-hidden': 'true' }), h('b', null, '녹음 중'), tm,
      h('span', { class: 'grow' }),
      h('button', { class: 'btn ghost sm', onclick: () => { cancelled = true; r.stop(); } }, '취소'),
      h('button', { class: 'btn sm', onclick: () => r.stop() }, icon('send'), '보내기')));
    row.hidden = true; box.hidden = false;
    r.start(1000);
  }
  async function shrink(file) {
    const bmp = await (window.createImageBitmap ? createImageBitmap(file) : new Promise((res, rej) => {
      const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = URL.createObjectURL(file);
    }));
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = h('canvas', { width: Math.round(bmp.width * k), height: Math.round(bmp.height * k) });
    c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
    return new Promise((res, rej) => c.toBlob(b => b ? res(b) : rej(new Error('변환 실패')), 'image/jpeg', 0.86));
  }

  /* ───────── 보내기 (먼저 화면에 보이고, 실패하면 다시 보내기) ───────── */
  function submit(p) {
    p.cid = clientId();
    p.status = 'sending';
    p.created_at = Date.now() / 1000;
    p.sender = opt.role;
    p.body = p.body || {};
    if (st.replyTo) { p.reply = st.replyTo; p.body.reply_to = st.replyTo.id; st.replyTo = null; composerSync?.(); }
    st.pending.push(p);
    if (st.detached) { goLatest(); }
    render(); bottom();
    deliver(p);
  }
  async function deliver(p) {
    p.status = 'sending'; p.error = null; render();
    try {
      if (p.file && !p.body.media_id) {
        const media = await upload(p.kind, p.file, { duration: p.duration, onProgress: f => { p.progress = f; render(); } });
        p.body.media_id = media.id;
      }
      const r = await api(opt.urls.send, { ...p.body, client_id: p.cid });
      p.id = r.id; p.status = 'sent';
      opt.onSent?.(r, p);
      await delta();
      if (st.pending.includes(p)) { st.pending.splice(st.pending.indexOf(p), 1); render(); }
      if (p.previewUrl) setTimeout(() => URL.revokeObjectURL(p.previewUrl), 5000);
    } catch (e) {
      const retry = e instanceof ApiError && (e.status === 0 || e.status >= 500 || e.code === 'rate_limited');
      if (retry) { p.status = 'failed'; p.error = e.message; render(); return; }
      st.pending.splice(st.pending.indexOf(p), 1); render();
      toast(e.message);
      if (p.kind === 'text' && ta && !ta.value) { ta.value = p.body.content; composerSync?.(); }
      if (e.code === 'muted' || e.status === 403) delta();
    }
  }

  /* ───────── 서랍 · 내 고정 · 내보내기 ───────── */
  async function openDrawer() {
    let d;
    try { d = await api(opt.urls.drawer); } catch (e) { return toast(e.message); }
    const tabs = [['media', '사진·영상'], ['voice', '음성'], ['emoticons', '이모티콘'], ['links', '링크']];
    let cur = 'media';
    const body = h('div');
    const bar = h('div', { class: 'tabs', role: 'tablist' });
    const draw = () => {
      bar.replaceChildren(...tabs.map(([k, label]) => h('button', { role: 'tab', 'aria-selected': String(k === cur), onclick: () => { cur = k; draw(); } }, `${label} ${d[k].length}`)));
      const items = d[cur];
      if (!items.length) return body.replaceChildren(h('p', { class: 'hint', style: 'padding:24px 0;text-align:center' }, '아직 주고받은 것이 없어요.'));
      if (cur === 'media' || cur === 'emoticons') body.replaceChildren(h('div', { class: 'thumbs' }, items.map(x => h('button', {
        'aria-label': cur === 'media' ? (x.kind === 'video' ? '영상' : '사진') : '이모티콘', onclick: () => x.kind ? lightbox(x.url, x.kind) : (close(), jumpTo(x.id)),
      }, x.kind === 'video' ? icon('video', 28) : h('img', { src: x.url, alt: '', loading: 'lazy' })))));
      else if (cur === 'voice') body.replaceChildren(h('div', { class: 'list' }, items.map(x => h('div', { class: 'list-row' },
        h('div', { class: 'mid' }, voiceEl({ id: Number(x.url.split('/').pop()), url: x.url, duration: x.duration })),
        h('button', { class: 'btn ghost sm', onclick: () => { close(); jumpTo(x.id); } }, shortStamp(x.created_at))))));
      else body.replaceChildren(h('div', { class: 'list' }, items.map(x => h('div', { class: 'list-row' }, icon('link'),
        h('a', { class: 'mid ellipsis', href: x.url, target: '_blank', rel: 'noopener noreferrer' }, x.url),
        h('button', { class: 'btn ghost sm', onclick: () => { close(); jumpTo(x.id); } }, shortStamp(x.created_at))))));
    };
    let close = () => {};
    draw();
    dialog({ title: '대화방 서랍', body: h('div', null, bar, body), actions: [], wide: true, onOpen: (m, c) => { close = () => c(null); } });
  }
  async function openPins() {
    let pins;
    try { pins = (await api(opt.urls.pins)).pins; } catch (e) { return toast(e.message); }
    let close = () => {};
    const body = pins.length ? h('div', { class: 'list' }, pins.map(p => h('button', { class: 'list-row', onclick: () => { close(); jumpTo(p.id); } },
      icon('pin'), h('div', { class: 'mid' }, h('div', { class: 't ellipsis' }, previewOf(p)), h('div', { class: 's' }, `${p.sender === 'fan' ? '나' : opt.nameOf(p)} · ${shortStamp(p.created_at)}`)))))
      : h('p', { class: 'hint' }, '고정한 메시지가 없어요. 메시지를 길게 누르거나 오른쪽 클릭해서 "내 고정에 두기"를 고르세요.');
    dialog({ title: '내 고정 메시지', body, actions: [], onOpen: (m, c) => { close = () => c(null); } });
  }
  async function exportChat(title, nameOf) {
    toast('대화 내용을 모으는 중이에요');
    const all = new Map();
    try {
      let d = await api(url());
      d.messages.forEach(m => all.set(m.id, m));
      let guard = 0;
      while (d.has_more && guard++ < 200) {
        d = await api(url('before=' + Math.min(...all.keys())));
        d.messages.forEach(m => all.set(m.id, m));
      }
    } catch (e) { return toast(e.message); }
    const lines = [`${title} 대화 · ${new Date().toLocaleString('ko-KR')} 내보냄`, ''];
    let day = '';
    for (const m of [...all.values()].sort((a, b) => a.created_at - b.created_at || a.id - b.id)) {
      const dl = dayLabel(m.created_at);
      if (dl !== day) { lines.push('', `--- ${dl} ---`); day = dl; }
      const body = m.kind === 'text' ? m.content : `(${previewOf(m)})`;
      lines.push(`[${clock(m.created_at)}] ${m.sender === 'system' ? '운영 안내' : nameOf(m)}: ${body}`);
    }
    download(`${title}_대화.txt`, new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' }));
  }

  /* ───────── 실시간 ───────── */
  const offs = [
    on('rt', d => {
      if (d.idol_id !== opt.idolId) return;
      if (d.type === 'message' || d.type === 'read' || d.type === 'room') delta();
    }),
    on('rt-status', live => { if (live) delta(); }),
  ];
  const poll = setInterval(() => { if (!rt.live && document.visibilityState === 'visible') delta(); }, 4000);
  const slow = setInterval(() => { if (document.visibilityState === 'visible') latestCounts(); }, 30000);
  const vis = () => { if (document.visibilityState === 'visible') { delta(); markRead(); } };
  document.addEventListener('visibilitychange', vis);

  const api_ = {
    el, refresh: delta, reload: initial, openSearch, jumpTo, openDrawer, openPins, exportChat, data: () => st.data,
    focus: () => ta?.focus(),
    destroy() {
      st.alive = false;
      offs.forEach(f => f()); clearInterval(poll); clearInterval(slow);
      document.removeEventListener('visibilitychange', vis);
      players.forEach(p => p.audio.pause());
    },
  };
  initial();
  return api_;
}
