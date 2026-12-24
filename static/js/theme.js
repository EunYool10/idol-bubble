/* 화면이 그려지기 전에 라이트 / 다크 테마를 정한다 (깜빡임 방지) */
(function () {
  var pref = 'system';
  try { pref = localStorage.getItem('pulse_theme') || 'system'; } catch (e) { /* 저장소를 못 쓰는 브라우저 */ }
  var dark = pref === 'dark' || (pref === 'system' && window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
})();
