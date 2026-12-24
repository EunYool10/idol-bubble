/* 로그인 상태: 내 정보 다시 받기 · 로그인 뒤 이동 · 로그아웃 · 관리자 화면으로 돌아가기 · 알림 링크 열기 */
import { api, emit, S } from './core.js';
import { toast } from './ui.js';
import { connect, disconnect } from './realtime.js';
import { navigate } from './router.js';

export async function loadMe() {
  try { S.me = await api('/me', undefined, { quiet: true }); }
  catch (e) { if (e.status === 401 || e.status === 403) S.me = null; else throw e; }
  S.unread = S.me?.unread || 0;
  emit('unread', S.unread);
  return S.me;
}

/* 로그인 · 로그아웃 · 계정 전환 뒤 */
export async function afterLogin(next) {
  await loadMe();
  if (!S.me) return navigate('/login', { replace: true });
  if (S.me.scope === 'full') connect();
  const saved = sessionStorage.getItem('pulse_next');
  sessionStorage.removeItem('pulse_next');
  navigate(next || (S.me.role === 'admin' && !S.me.acting ? '/admin' : saved && !saved.startsWith('/login') ? saved : '/'), { replace: true });
}
export async function logout({ toDemo = false } = {}) {
  try { await api('/logout', {}); } catch (e) { /* 이미 끊긴 경우 */ }
  disconnect();
  S.me = null;
  navigate(toDemo ? '/demo' : '/login', { replace: true });
}
export async function switchBack() {
  try { await api('/admin/switch-back', {}); } catch (e) { return toast(e.message); }
  await afterLogin('/admin');
}

export function openLink(link) {
  const [kind, id] = String(link).split(':');
  if (kind === 'room') navigate(S.me?.role === 'idol' ? '/' : `/chats/${id}`);
  else if (kind === 'refund') navigate(`/me?refund=${id}`);
  else navigate('/notifications');
}

let ac = null;
export function beep() {
  try {
    ac ||= new (window.AudioContext || window.webkitAudioContext)();
    const o = ac.createOscillator(), g = ac.createGain();
    o.type = 'sine'; o.frequency.value = 880;
    g.gain.setValueAtTime(0.0001, ac.currentTime);
    g.gain.exponentialRampToValueAtTime(0.12, ac.currentTime + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + 0.25);
    o.connect(g).connect(ac.destination);
    o.start(); o.stop(ac.currentTime + 0.26);
  } catch (e) { /* 소리를 낼 수 없는 경우 */ }
}

