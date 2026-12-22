STYLE = """
html, body { overscroll-behavior-y: contain; }
.loading-bar { position: fixed; left: 0; right: 0; top: var(--top, 0); height: 3px;
  z-index: 30; overflow: hidden; pointer-events: none; opacity: 0;
  transition: opacity .2s; }
.loading-bar::before { content: ""; position: absolute; top: 0; bottom: 0;
  width: 40%; left: -40%; border-radius: 3px; background: var(--accent);
  animation: slide 1.1s ease-in-out infinite; }
body.loading .loading-bar { opacity: 1; }
@property --around { syntax: "<angle>"; initial-value: 0deg; inherits: false; }
.pressed { position: relative; }
.pressed::after { content: ""; position: absolute; inset: -1px; padding: 2px;
  border-radius: inherit; pointer-events: none;
  background: conic-gradient(from var(--around), transparent 0 65%,
    var(--accent) 95%, transparent);
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  -webkit-mask-composite: xor; mask-composite: exclude;
  animation: around 1.1s linear infinite; }
.on.pressed, .note.pressed { border-color: var(--line); }
.pull { position: fixed; left: 50%; top: var(--top, 0); z-index: 30; width: 40px;
  height: 40px; margin-left: -20px; border-radius: 50%; display: flex;
  align-items: center; justify-content: center; background: var(--card);
  border: 1px solid var(--line); color: var(--accent); pointer-events: none;
  opacity: 0; transform: translateY(-48px);
  transition: transform .2s, opacity .2s; }
.pull svg.icon { width: 20px; height: 20px; margin: 0; }
.pull.spin svg.icon { animation: spin .8s linear infinite; }
@keyframes slide { to { left: 100%; } }
@keyframes around { to { --around: 360deg; } }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) {
  .loading-bar::before { animation: none; left: 0; width: 100%; opacity: .6; }
  .pressed::after { animation: none; background: var(--accent); }
  .pull.spin svg.icon { animation: none; }
}
@media (pointer: coarse) { button.refresh { display: none; } }
"""

SCRIPT = """
(function () {
  var bar = document.createElement('div');
  bar.className = 'loading-bar';
  document.body.appendChild(bar);
  var pull = document.createElement('div');
  pull.className = 'pull';
  pull.innerHTML = "REFRESH_ICON";
  document.body.appendChild(pull);
  function busy(spot) {
    document.body.classList.add('loading');
    if (spot) spot.classList.add('pressed');
  }
  addEventListener('pageshow', function () {
    document.body.classList.remove('loading');
    pull.className = 'pull';
    pull.style.cssText = '';
    document.querySelectorAll('.pressed').forEach(function (x) {
      x.classList.remove('pressed');
    });
  });
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey) return;
    var link = e.target.closest('a[href]');
    if (!link || link.target || link.origin !== location.origin) return;
    if (link.pathname === location.pathname && link.search === location.search &&
      link.hash) return;
    setTimeout(function () { if (!e.defaultPrevented) busy(link); });
  });
  document.addEventListener('submit', function (e) {
    setTimeout(function () { if (!e.defaultPrevented) busy(e.submitter); });
  });
  var startY = null;
  var pulled = 0;
  var enough = 70;
  addEventListener('touchstart', function (e) {
    startY = scrollY > 0 || e.touches.length !== 1 ||
      document.querySelector('dialog[open]') ? null : e.touches[0].clientY;
    pulled = 0;
  }, {passive: true});
  addEventListener('touchmove', function (e) {
    if (startY === null) return;
    pulled = Math.max(0, e.touches[0].clientY - startY) / 2;
    pull.style.transition = 'none';
    pull.style.opacity = Math.min(1, pulled / enough);
    pull.style.transform = 'translateY(' + (Math.min(pulled, enough + 20) - 48) + 'px)';
    pull.firstChild.style.transform = 'rotate(' + pulled * 4 + 'deg)';
  }, {passive: true});
  addEventListener('touchend', function () {
    if (startY === null) return;
    startY = null;
    pull.style.transition = '';
    if (pulled < enough) {
      pull.style.opacity = 0;
      pull.style.transform = 'translateY(-48px)';
      return;
    }
    pull.style.transform = 'translateY(' + (enough - 48) + 'px)';
    pull.classList.add('spin');
    busy();
    var again = document.querySelector('form[action$="/refresh"]');
    if (again) again.submit();
    else location.reload();
  });
})();
"""

LOADING = f"<style>{STYLE}</style><script>{SCRIPT}</script>"
