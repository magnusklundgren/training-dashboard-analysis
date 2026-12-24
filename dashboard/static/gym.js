// The gym page: plus and minus buttons, the rest clock, and a clear message when a set was not saved.
(() => {
  const rest = document.getElementById('rest'), lost = document.getElementById('lost');
  let from = rest.dataset.ago === '' ? null : Date.now() - rest.dataset.ago * 1000;
  const tick = () => {
    const s = from === null ? 1 / 0 : Math.max(0, Math.floor((Date.now() - from) / 1000));
    rest.hidden = s >= 600;
    if (!rest.hidden) rest.querySelector('b').textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  };
  setInterval(tick, 500); tick();
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-by]'); if (!b) return;
    const i = b.parentElement.querySelector('input'), v = (parseFloat(i.value) || 0) + Number(b.dataset.by);
    i.value = Math.min(Number(i.max), Math.max(Number(i.min), Math.round(v * 100) / 100));
  });
  document.addEventListener('htmx:afterRequest', e => {
    if (e.detail.successful) { lost.hidden = true; if (e.detail.pathInfo.requestPath.endsWith('/set')) { from = Date.now(); tick() } return }
    lost.textContent = 'Not saved. Check the connection and tap again.'; lost.hidden = false; lost.scrollIntoView({ block: 'center' });
  });
})();
