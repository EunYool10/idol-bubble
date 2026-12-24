/* 실시간 연결 (서버가 보내는 이벤트). 끊기면 다시 연결하고, 그동안 화면은 짧은 주기로 새로 확인한다. */
import { emit } from './core.js';

let es = null, tries = 0, timer = null, wanted = false;
export const state = { live: false };

export function connect() {
  wanted = true;
  if (es) return;
  es = new EventSource('/api/events');
  es.onopen = () => { tries = 0; setLive(true); };
  es.onmessage = e => {
    let d;
    try { d = JSON.parse(e.data); } catch (err) { return; }
    emit('rt', d);
    emit('rt:' + d.type, d);
  };
  es.onerror = () => {
    setLive(false);
    if (es && es.readyState === EventSource.CLOSED) {      // 브라우저가 스스로 다시 붙지 않는 경우
      es = null;
      clearTimeout(timer);
      if (wanted) timer = setTimeout(connect, Math.min(30000, 1500 * 2 ** tries++));
    }
  };
}
export function disconnect() {
  wanted = false;
  clearTimeout(timer);
  es?.close(); es = null;
  setLive(false);
}
/* 새로 구독한 방의 소식도 받도록 다시 연결 */
export function reconnect() { es?.close(); es = null; if (wanted) connect(); }

function setLive(v) {
  if (state.live === v) return;
  state.live = v;
  emit('rt-status', v);
}
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible' && wanted && !es) connect();
});
