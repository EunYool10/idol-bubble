/* 정지된 아티스트: 정지 사유 · 날짜 · 이의제기 (이 화면만 쓸 수 있는 하루짜리 로그인) */
import { api, h, icon, stamp } from '../core.js';
import { errorBox, skeletonRows, toast } from '../ui.js';
import { logout } from '../session.js';
import { appealList, kv, SANCTION_KIND } from './common.js';

export function mount(stage) {
  const box = h('div', { class: 'auth-box', style: 'width:min(560px,100%)' });
  const root = h('div', { class: 'auth', style: 'grid-template-columns:1fr' }, h('main', { class: 'auth-main', id: 'main', tabindex: '-1' }, box));
  stage.append(root);

  async function draw() {
    box.replaceChildren(skeletonRows(3));
    let d;
    try { d = await api('/idol/status'); } catch (e) { box.replaceChildren(errorBox(e, draw)); return; }
    const i = d.idol, s = d.sanction;
    document.title = '계정 정지 · Pulse';
    if (i.status === 'active') {
      box.replaceChildren(h('div', { class: 'wordmark' }, h('i', null, icon('pulse')), 'Pulse'),
        h('h2', null, '정지가 풀렸어요'), h('p', { class: 'sub' }, '다시 로그인하면 대화방을 쓸 수 있어요.'),
        appealList(d.appeals), h('button', { class: 'btn lg block', onclick: () => logout() }, '다시 로그인'));
      return;
    }
    const pending = d.appeals.some(a => a.status === 'pending');
    const msg = h('textarea', { class: 'textarea', rows: 6, maxlength: 1000, placeholder: '정지가 잘못되었다고 생각하는 이유를 적어 주세요. (10자 이상)', 'aria-label': '이의제기 내용' });
    const cnt = h('span', { class: 'hint' }, '0/1000');
    msg.addEventListener('input', () => { cnt.textContent = `${msg.value.length}/1000`; });
    const send = h('button', { class: 'btn', onclick: async () => {
      if (msg.value.trim().length < 10) { toast('10자 이상 적어 주세요.'); return msg.focus(); }
      send.disabled = true;
      try { await api('/appeals', { message: msg.value.trim() }); toast('이의제기를 보냈어요. 결과는 이 화면에서 볼 수 있어요.'); draw(); }
      catch (e) { toast(e.message); send.disabled = false; }
    } }, '이의제기 보내기');
    box.replaceChildren(
      h('div', { class: 'wordmark' }, h('i', null, icon('pulse')), 'Pulse'),
      h('h2', null, `'${i.name}' 계정이 정지됐어요`),
      h('p', { class: 'sub' }, '정지된 동안에는 메시지를 보낼 수 없고, 구독한 팬들에게는 구독료가 전액 환불됐어요.'),
      h('div', { class: 'card' }, kv([
        ['정지 사유', i.ban_reason || '-'],
        ['정지 일시', i.banned_at ? stamp(i.banned_at) : '-'],
        s && ['정지 종류', SANCTION_KIND[s.kind] || s.kind],
        d.cascade && ['함께 정지된 이유', `'${d.cascade.target_name}' 정지: ${d.cascade.reason}`],
      ])),
      d.appeals.length ? h('div', { class: 'stack', style: 'gap:8px' }, h('b', null, '보낸 이의제기'), appealList(d.appeals)) : null,
      pending ? h('p', { class: 'notice-box' }, '운영팀이 이의제기를 검토하고 있어요. 결과가 나오면 이 화면에 답변이 보여요.')
        : h('div', { class: 'stack', style: 'gap:8px' }, h('b', null, '이의제기'), msg, h('div', { class: 'row', style: 'justify-content:space-between' }, cnt, send)),
      h('button', { class: 'btn ghost block', onclick: () => logout() }, icon('logout'), '로그아웃'));
  }

  return { el: root, route() { draw(); }, destroy() { root.remove(); } };
}
