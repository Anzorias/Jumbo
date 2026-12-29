/* Optional adapter for the friend's NBA app. Add this script just before </body>. */
(() => {
  'use strict';
  function openRequestedGame() {
    const query = new URLSearchParams(location.search);
    const eid = String(query.get('live') || '').trim();
    const pair = String(query.get('pair') || '').trim();
    if (!/^\d+$/.test(eid) && !/^[A-Z]{2,4}@[A-Z]{2,4}$/.test(pair)) return;
    if (typeof openLiveGameModal !== 'function') return;
    const id = /^\d+$/.test(eid) ? eid : '';
    const teams = /^[A-Z]{2,4}@[A-Z]{2,4}$/.test(pair) ? pair : '';
    Promise.resolve(openLiveGameModal(id, false, teams, {tab:'ozet', period:0, scroll:0})).catch(console.error);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', openRequestedGame, {once:true});
  else openRequestedGame();
})();
