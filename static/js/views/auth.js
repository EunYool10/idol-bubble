/* 로그인 · 가입 · 시연 역할 고르기 */
import { api, brandIcon, h, icon, S } from '../core.js';
import { alertBox, avatar, skeletonRows, toast } from '../ui.js';
import { navigate } from '../router.js';
import { afterLogin } from '../session.js';

const PROVIDERS = [['kakao', '카카오'], ['naver', '네이버'], ['google', 'Google']];

export function mount(stage) {
  const root = h('div', { class: 'auth' });
  stage.append(root);
  return {
    route(p) {
      const main = h('main', { class: 'auth-main view-enter', id: 'main', tabindex: '-1' });
      root.replaceChildren(side(), main);
      if (p === '/signup') signup(main);
      else if (p === '/demo') demo(main);
      else login(main);
      document.title = p === '/signup' ? '가입 · Pulse' : p === '/demo' ? '시연 · Pulse' : '로그인 · Pulse';
    },
    destroy() { root.remove(); },
  };
}

function side() {
  const p = S.policy || {};
  return h('aside', { class: 'auth-side', 'aria-label': 'Pulse 소개' },
    h('h1', null, '좋아하는 아티스트가', h('br'), '나에게 보내는 메시지'),
    h('p', null, '아티스트가 보낸 글이 1:1 대화방으로 와요. 아티스트가 내 닉네임을 불러 주고, 나는 메시지마다 답장할 수 있어요.'),
    h('div', { class: 'sample-chat', 'aria-hidden': 'true' },
      h('small', null, '오후 9:12'),
      h('div', { class: 'bubble' }, '오늘 연습 끝! 은하야 저녁은 먹었어?'),
      h('div', { class: 'bubble me' }, '방금 먹었어요. 오늘도 고생했어요'),
      h('div', { class: 'bubble' }, '내일 무대 사진 먼저 보여 줄게')),
    h('ul', null,
      h('li', null, icon('shield'), h('span', null, `아티스트가 ${p.window_days || 7}일 동안 ${p.min_chars || 100}자 미만으로 보내면 구독료를 전액 돌려드려요.`)),
      h('li', null, icon('reply'), h('span', null, `아티스트 메시지 하나에 ${p.reply?.per_msg || 3}번까지 답장할 수 있어요.`)),
      h('li', null, icon('lock'), h('span', null, '내 답장은 다른 팬에게 보이지 않아요.'))));
}

function wordmark() {
  return h('div', { class: 'wordmark' }, h('i', null, icon('pulse')), 'Pulse');
}

/* 소셜 로그인 버튼: 연결된 것만 보여 준다 (로그인 시험 모드에서는 시험 계정으로) */
function socialButtons() {
  const p = S.policy || {};
  const list = PROVIDERS.filter(([k]) => p.providers?.[k] || p.login_test);
  if (!list.length) return null;
  return h('div', { class: 'social' }, list.map(([k, name]) => h('button', {
    class: `btn lg block ${k}`, type: 'button',
    onclick: async e => {
      if (p.providers?.[k]) { location.href = `/auth/${k}/start`; return; }
      e.currentTarget.disabled = true;
      try { await api('/auth/demo', { provider: k }); await afterLogin(); }
      catch (err) { toast(err.message); e.currentTarget.disabled = false; }
    },
  }, brandIcon(k), `${name}로 계속하기`)));
}

function field(label, input, hint) {
  const id = 'f' + Math.random().toString(36).slice(2, 8);
  input.id = id;
  return h('div', { class: 'field' }, h('label', { for: id }, label), input, hint);
}

function login(main) {
  const p = S.policy || {};
  const user = h('input', { class: 'input', name: 'username', autocomplete: 'username', required: true, maxlength: 80, autocapitalize: 'off', spellcheck: 'false' });
  const pw = h('input', { class: 'input', type: 'password', name: 'password', autocomplete: 'current-password', required: true, maxlength: 128 });
  const err = h('p', { class: 'hint bad', role: 'alert' });
  const btn = h('button', { class: 'btn lg block', type: 'submit' }, '로그인');
  const form = h('form', { class: 'stack', style: 'gap:12px', novalidate: true, onsubmit: async e => {
    e.preventDefault();
    err.textContent = '';
    if (!user.value.trim() || !pw.value) { err.textContent = '아이디와 비밀번호를 입력하세요.'; (user.value.trim() ? pw : user).focus(); return; }
    btn.disabled = true;
    try {
      await api('/login', { username: user.value.trim(), password: pw.value }, { quiet: true });
      await afterLogin();
    } catch (x) {
      btn.disabled = false;
      if (x.code === 'idol_banned') { await afterLogin('/appeal'); return; }
      err.textContent = x.message;
      pw.value = ''; pw.focus();
      user.setAttribute('aria-invalid', 'true'); pw.setAttribute('aria-invalid', 'true');
    }
  } }, field('아이디', user), field('비밀번호', pw), err, btn);
  const social = socialButtons();
  main.append(h('div', { class: 'auth-box' }, wordmark(),
    h('h2', null, '로그인'),
    h('p', { class: 'sub' }, '아티스트 계정과 관리자 계정도 여기서 로그인해요.'),
    form,
    h('p', { class: 'auth-foot' }, '처음이세요? ', h('a', { href: '/signup', 'data-link': '' }, '아이디 만들기')),
    social && h('div', { class: 'or' }, '또는 소셜 계정으로'), social,
    p.demo && h('div', { class: 'notice-box' }, h('b', null, '시연으로 둘러보기'), h('br'),
      '가입하지 않고 팬 · 아티스트 화면을 직접 써 볼 수 있어요. ',
      h('a', { href: '/demo', 'data-link': '' }, '역할 고르기')),
    p.login_test && h('button', { class: 'btn ghost block', type: 'button', onclick: async () => {
      try { await api('/auth/browse', {}); await afterLogin(); } catch (x) { toast(x.message); }
    } }, '로그인 없이 둘러보기'),
    h('p', { class: 'auth-foot' }, h('button', { class: 'link-btn', type: 'button', onclick: () => alertBox('문의하기', '서비스 문의는 운영팀 이메일로 보내 주세요.') }, '문의하기'))));
  setTimeout(() => user.focus(), 50);
}

/* 비밀번호 규칙 (서버와 같은 규칙: 8~128자 · 영문과 숫자 · 흔한 비밀번호 아님 · 아이디 포함 안 됨) */
export function passwordRules(get, getUser = () => '') {
  const rules = [
    ['8자 이상', v => v.length >= 8 && v.length <= 128],
    ['영문과 숫자를 함께', v => /[A-Za-z]/.test(v) && /\d/.test(v)],
    ['같은 글자만 반복하지 않기', v => new Set(v).size >= 4],
    ['아이디가 들어가지 않게', v => { const u = getUser().toLowerCase(); return !(u.length >= 3 && v.toLowerCase().includes(u)); }],
  ];
  const items = rules.map(([t]) => h('li', null, t));
  const el = h('ul', { class: 'check-list', 'aria-live': 'polite' }, items);
  const sync = () => { const v = get(); rules.forEach(([, f], k) => items[k].classList.toggle('ok', !!v && f(v))); return rules.every(([, f]) => f(v)); };
  sync();
  return { el, sync };
}

function signup(main) {
  const user = h('input', { class: 'input', name: 'username', autocomplete: 'username', maxlength: 20, autocapitalize: 'off', spellcheck: 'false' });
  const nick = h('input', { class: 'input', name: 'nickname', autocomplete: 'nickname', maxlength: 12, placeholder: '비워 두면 아이디로 보여요' });
  const pw = h('input', { class: 'input', type: 'password', autocomplete: 'new-password', maxlength: 128 });
  const pw2 = h('input', { class: 'input', type: 'password', autocomplete: 'new-password', maxlength: 128 });
  const rules = passwordRules(() => pw.value, () => user.value.trim());
  const userHint = h('p', { class: 'hint' }, '한글 · 영문 · 숫자 · _ 로 2~20자');
  const pw2Hint = h('p', { class: 'hint' });
  const err = h('p', { class: 'hint bad', role: 'alert' });
  const btn = h('button', { class: 'btn lg block', type: 'submit' }, '가입하고 시작하기');
  const checkUser = () => {
    const v = user.value.trim();
    const ok = /^[A-Za-z0-9_가-힣]{2,20}$/.test(v);
    userHint.className = 'hint' + (v && !ok ? ' bad' : '');
    userHint.textContent = v && !ok ? '한글 · 영문 · 숫자 · _ 만 쓸 수 있고 2~20자예요.' : '한글 · 영문 · 숫자 · _ 로 2~20자';
    return ok;
  };
  const checkPw2 = () => {
    const same = pw2.value && pw.value === pw2.value;
    pw2Hint.className = 'hint ' + (pw2.value ? (same ? 'good' : 'bad') : '');
    pw2Hint.textContent = pw2.value ? (same ? '비밀번호가 같아요.' : '비밀번호가 서로 달라요.') : '';
    return same;
  };
  user.addEventListener('input', () => { checkUser(); rules.sync(); });
  pw.addEventListener('input', () => { rules.sync(); checkPw2(); });
  pw2.addEventListener('input', checkPw2);
  const social = socialButtons();
  const form = h('form', { class: 'stack', style: 'gap:12px', novalidate: true, onsubmit: async e => {
    e.preventDefault();
    err.textContent = '';
    if (!checkUser()) return user.focus();
    if (!rules.sync()) { err.textContent = '비밀번호 규칙을 모두 맞춰 주세요.'; return pw.focus(); }
    if (!checkPw2()) return pw2.focus();
    btn.disabled = true;
    try {
      await api('/signup', { username: user.value.trim(), password: pw.value, nickname: nick.value.trim() }, { quiet: true });
      await afterLogin('/find');
      toast('가입했어요. 구독할 아티스트를 찾아보세요.');
    } catch (x) { btn.disabled = false; err.textContent = x.message; }
  } }, field('아이디', user, userHint), field('닉네임', nick), field('비밀번호', pw, rules.el), field('비밀번호 확인', pw2, pw2Hint), err, btn);
  main.append(h('div', { class: 'auth-box' }, wordmark(), h('h2', null, '아이디 만들기'),
    h('p', { class: 'sub' }, '가입하면 팬 계정으로 시작해요.'),
    form,
    h('p', { class: 'auth-foot' }, '이미 계정이 있어요. ', h('a', { href: '/login', 'data-link': '' }, '로그인')),
    social && h('div', { class: 'or' }, '또는 소셜 계정으로'), social));
  setTimeout(() => user.focus(), 50);
}

/* 시연: 팬(방문할 때마다 새 시연 계정) · 아티스트 · 관리자(서버 PC에서만) */
function demo(main) {
  const p = S.policy || {};
  const box = h('div', { class: 'auth-box' });
  main.append(box);
  const enter = async (body, btn) => {
    if (btn) btn.disabled = true;
    try { await api('/auth/demo-as', body, { quiet: true }); await afterLogin('/'); }
    catch (x) { toast(x.message); if (btn) btn.disabled = false; }
  };
  const roles = h('div', { class: 'role-list' },
    h('button', { class: 'role-card', onclick: e => enter({ role: 'fan' }, e.currentTarget) },
      h('span', { class: 'ic' }, icon('user')), h('span', null, h('b', null, '팬으로 보기'),
        h('span', null, '아티스트를 구독하고 메시지에 답장해요. 들어올 때마다 새 시연 계정이 만들어져요.'))),
    h('button', { class: 'role-card', onclick: () => pickArtist() },
      h('span', { class: 'ic' }, icon('megaphone')), h('span', null, h('b', null, '아티스트로 보기'),
        h('span', null, '팬들에게 메시지를 보내고 활동 기준을 확인해요.'))),
    p.dev_tools && h('button', { class: 'role-card', onclick: e => enter({ role: 'admin' }, e.currentTarget) },
      h('span', { class: 'ic' }, icon('shield')), h('span', null, h('b', null, '관리자로 보기'),
        h('span', null, '통계 · 정지 · 환불 · 기록을 확인해요. 서버 PC에서만 들어갈 수 있어요.'))));
  box.append(wordmark(), h('h2', null, '시연으로 둘러보기'),
    h('p', { class: 'sub' }, '시연 계정으로 실제 화면을 써 봐요. 결제는 실제로 되지 않아요.'),
    roles, h('p', { class: 'auth-foot' }, h('a', { href: '/login', 'data-link': '' }, '로그인 화면으로')));

  async function pickArtist() {
    const list = h('div', { class: 'list' }, skeletonRows(3));
    box.replaceChildren(wordmark(), h('h2', null, '어떤 아티스트로 볼까요?'),
      h('p', { class: 'sub' }, '자동 답장 아티스트는 팬이 보낸 메시지에 시연용 답장을 보내요.'), list,
      h('button', { class: 'btn ghost block', onclick: () => navigate('/demo', { replace: true }) }, icon('back'), '역할 다시 고르기'));
    let r;
    try { r = await api('/demo/artists'); } catch (x) { list.replaceChildren(h('p', { class: 'hint bad', style: 'padding:16px' }, x.message)); return; }
    list.replaceChildren(...r.artists.map(a => {
      const off = a.status !== 'active';
      return h('button', { class: 'list-row', disabled: off, 'aria-disabled': off ? 'true' : null, onclick: e => enter({ role: 'idol', idol_id: a.id }, e.currentTarget) },
        avatar(a, 42), h('div', { class: 'mid' }, h('div', { class: 't' }, a.name),
          h('div', { class: 's' }, off ? '정지된 아티스트 · 고를 수 없어요' : `구독자 ${a.subscribers.toLocaleString()}명${a.bio ? ' · ' + a.bio : ''}`)),
        h('span', { class: 'r' }, off ? h('span', { class: 'status bad' }, '정지') : a.demo ? h('span', { class: 'status info' }, '자동 답장') : icon('next')));
    }));
  }
}
