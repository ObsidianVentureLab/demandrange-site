(() => {
  const menu = document.querySelector('.menu');
  const pins = [...document.querySelectorAll('.pin')];
  const panels = [menu, ...pins];
  function close(panel, restoreFocus) {
    panel.open = false;
    if (restoreFocus) panel.querySelector('summary').focus({preventScroll:true});
  }
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') panels.filter(panel => panel.open).forEach(panel => close(panel,true));
  });
  document.addEventListener('click', e => {
    panels.forEach(panel => {
      if (panel.open && !panel.contains(e.target)) close(panel,false);
    });
  });
  document.addEventListener('focusin', e => {
    panels.forEach(panel => {
      if (panel.open && !panel.contains(e.target)) close(panel,false);
    });
  });
  const tabs = document.querySelector('.tabs');
  const controls = [...tabs.querySelectorAll('button')];
  function choose(button) {
    controls.forEach(item => {
      item.setAttribute('aria-pressed',String(item === button));
      document.getElementById(item.getAttribute('aria-controls')).hidden = item !== button;
    });
  }
  controls.forEach(button => button.addEventListener('click', () => choose(button)));
  choose(controls[0]);
  tabs.hidden = false;
  function followLink() {
    const target = document.getElementById(location.hash.slice(1));
    if (!target) return;
    const container = target.closest('details');
    if (container && !container.open) container.open = true;
    const record = target.closest('.record');
    if (record) choose(controls.find(item => item.getAttribute('aria-controls') === record.id));
    if (container || record) target.scrollIntoView();
  }
  window.addEventListener('hashchange',followLink);
  followLink();
})();
