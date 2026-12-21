// Apply the saved theme before first paint to avoid a flash.
try {
  const t = localStorage.getItem('predictara-theme');
  const dark = t ? t === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.classList.toggle('dark', dark);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
} catch {}
