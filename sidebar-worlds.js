(() => {
  const root = document.getElementById('portfolio-readme');
  const connect = root?.querySelector('.nav-connect');
  if (!root || !connect) return;

  // Click-to-copy email with brief status confirmation
  const emailLink = connect.querySelector('[data-copy-email]');
  const emailTitle = emailLink?.querySelector('.connect-copy strong');
  const emailStatus = connect.querySelector('[data-email-status]');
  const mobileMq = matchMedia('(max-width: 780px)');
  let copyTimer = 0;

  emailLink?.addEventListener('click', (e) => {
    e.preventDefault();
    const addr = emailLink.dataset.copyEmail;
    if (!addr) return;
    navigator.clipboard?.writeText(addr).catch(() => {});
    clearTimeout(copyTimer);
    emailLink.dataset.copied = 'true';
    if (emailStatus) {
      emailStatus.textContent = 'Copied email';
      emailStatus.dataset.emailCopied = 'true';
    }
    if (emailTitle && mobileMq.matches) emailTitle.textContent = 'Copied';
    copyTimer = setTimeout(() => {
      delete emailLink.dataset.copied;
      if (emailStatus) {
        emailStatus.textContent = 'Copy gmail';
        delete emailStatus.dataset.emailCopied;
      }
      if (emailTitle) emailTitle.textContent = 'Email';
    }, 1900);
  });

  // Mobile (< 780px): place compact Connect + Resume row cleanly next to hero name
  const navEl = root.querySelector('nav');
  const introHead = root.querySelector('.intro-mobile-head');

  function syncPlacement() {
    if (!navEl || !introHead) return;
    if (mobileMq.matches) {
      if (connect.parentElement !== introHead) introHead.appendChild(connect);
    } else {
      if (connect.parentElement !== navEl) navEl.appendChild(connect);
      if (emailTitle) emailTitle.textContent = 'Email';
    }
  }

  mobileMq.addEventListener('change', syncPlacement);
  syncPlacement();
})();
