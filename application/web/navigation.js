const views = ['finance', 'history', 'chat', 'benchmark'];

function showView() {
  const hash = location.hash.slice(1);
  const active = views.includes(hash) ? hash : 'finance';
  for (const name of views) {
    document.getElementById(name + '-view').hidden = name !== active;
    // Model tests open from the footer link, so not every view has a tab.
    const link = document.querySelector('nav a[href="#' + name + '"]');
    if (!link) continue;
    if (name === active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}

showView();
window.addEventListener('hashchange', showView);
