try {
  if (localStorage.getItem('baifai-theme') === 'dark') document.documentElement.dataset.theme = 'dark';
} catch {}
document.documentElement.classList.add('js');
