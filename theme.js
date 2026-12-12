
(function(){
  var root = document.documentElement;
  var btn = document.querySelector('.theme-toggle');
  function apply(theme){
    if (theme === 'dark') { root.setAttribute('data-theme', 'dark'); } else { root.removeAttribute('data-theme'); }
    if (btn) {
      btn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
      btn.setAttribute('aria-label', theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
    }
  }
  var saved = null;
  try { saved = localStorage.getItem('dr-theme'); } catch (e) {}
  var current = saved === 'dark' ? 'dark' : 'light';
  apply(current);
  // Light is the default. If a host page or extension stamps its own theme on
  // the document later, re-assert the visitor's choice.
  if (window.MutationObserver) {
    new MutationObserver(function(){
      var now = root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
      if (now !== current) apply(current);
    }).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
  }
  if (btn) {
    btn.addEventListener('click', function(){
      current = current === 'dark' ? 'light' : 'dark';
      apply(current);
      try { localStorage.setItem('dr-theme', current); } catch (e) {}
    });
  }
})();
