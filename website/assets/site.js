const $ = (s, base=document) => base.querySelector(s);
const $$ = (s, base=document) => [...base.querySelectorAll(s)];

const theme = $('#theme');
function updateTheme() {
  const mode = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  theme.title = 'Switch to ' + mode + ' mode';
  theme.setAttribute('aria-label', theme.title);
}
theme.onclick = () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  try { localStorage.setItem('baifai-theme', root.dataset.theme); } catch {}
  updateTheme();
};
updateTheme();

// Accounts are a service of their own. It leaves the signed-in name, and nothing else, in a cookie that this page can read.
const user = document.cookie.match(/(?:^|; )baifai-user=([\w-]{1,64})(?:;|$)/)?.[1];
const account = document.createElement('a');
account.id = 'account';
account.href = 'https://account.baifai.dev/';
account.innerHTML = '<svg aria-hidden="true" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21q0-7 8-7t8 7"/></svg>';
// The menu leaves no room for words here: the label says who is signed in, and the icon is then green.
account.classList.toggle('signed-in', !!user);
account.title = user ? 'Your programs, signed in as ' + user : 'Sign in with GitHub';
account.setAttribute('aria-label', account.title);
theme.before(account);

const menu = $('#menu');
function toggleMenu(on) {
  menu.setAttribute('aria-expanded', String(on));
  $('#nav').classList.toggle('open', on);
}
menu.onclick = () => toggleMenu(menu.getAttribute('aria-expanded') !== 'true');
document.addEventListener('click', e => {
  if (!e.target.closest('header')) toggleMenu(false);
});

for (const button of $$('.copy')) {
  button.onclick = async () => {
    const source = $('pre code', button.closest('.snippet,.editor'));
    const label = $('span', button);
    try {
      await navigator.clipboard.writeText(source.textContent.trimEnd());
      button.classList.add('copied');
      label.textContent = 'Copied';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(source);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      label.textContent = 'Selected';
    }
    clearTimeout(button.resetTimer);
    button.resetTimer = setTimeout(() => {
      label.textContent = 'Copy';
      button.classList.remove('copied');
    }, 2200);
  };
}

const choices = $('#choices');
if (choices) {
  const tabs = $$('a', choices);
  choices.setAttribute('role','tablist');
  choices.setAttribute('aria-label','Example programs');
  function choose(index) {
    tabs.forEach((tab,i) => {
      const active = i === index;
      const panel = $('#sample-' + tab.dataset.name);
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      panel.hidden = !active;
    });
  }
  tabs.forEach((tab,i) => {
    const panel = $('#sample-' + tab.dataset.name);
    tab.id = 'tab-' + tab.dataset.name;
    tab.setAttribute('role','tab');
    panel.setAttribute('role','tabpanel');
    panel.setAttribute('aria-labelledby',tab.id);
    tab.setAttribute('aria-controls',panel.id);
    tab.onclick = e => { e.preventDefault(); choose(i); };
    tab.onkeydown = e => {
      const target = { ArrowLeft:i-1, ArrowRight:i+1, Home:0, End:tabs.length-1 }[e.key];
      if (target === undefined) return;
      e.preventDefault();
      const next = (target + tabs.length) % tabs.length;
      choose(next);
      tabs[next].focus();
    };
  });
  choose(0);
}

const dialog = $('#search');
const query = $('#query');
const matches = $('#matches');
let entries;
function showMatches() {
  const terms = query.value.toLowerCase().trim().split(/\s+/);
  const ranked = entries.map(([label,url,context,body]) => {
    const score = terms.map(word => label.toLowerCase() === word ? 18 :
      label.toLowerCase().startsWith(word) ? 11 : label.toLowerCase().includes(word) ? 8 :
      context.toLowerCase().includes(word) ? 3 : body.toLowerCase().includes(word) ? 1 : 0);
    return {label,url,context,score:score.includes(0) ? 0 : score.reduce((a,b) => a+b,0)};
  }).filter(x => x.score).sort((a,b) => b.score-a.score).slice(0,8);
  matches.replaceChildren();
  for (const item of ranked) {
    const link = document.createElement('a');
    link.href = item.url;
    const label = document.createElement('strong');
    label.textContent = item.label;
    const context = document.createElement('span');
    context.textContent = item.context;
    link.append(label,context);
    link.onclick = () => dialog.close();
    matches.append(link);
  }
  if (!ranked.length) matches.textContent = 'No matches. Try “holes”, “verification” or “binary”.';
}
async function openSearch() {
  toggleMenu(false);
  query.value = '';
  matches.textContent = 'Loading documentation…';
  dialog.showModal();
  query.focus();
  try {
    if (!entries) entries = (await Promise.all(['/search.json', '/search-guide.json'].map(async url => (await fetch(url)).json()))).flat();
    showMatches();
  } catch {
    matches.textContent = 'Search unavailable. Open the documentation from the main menu.';
  }
}
$('#search-open').onclick = openSearch;
dialog.onclick = e => { if (e.target === dialog) dialog.close(); };
query.oninput = () => { if (entries) showMatches(); };
dialog.onkeydown = e => {
  const links = $$('a',matches);
  const i = links.indexOf(document.activeElement);
  if (e.key === 'Enter' && e.target === query) {
    e.preventDefault();
    links[0]?.click();
  }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const next = i + (e.key === 'ArrowUp' ? -1 : 1);
    (links[next] || query).focus();
  }
};
document.addEventListener('keydown', e => {
  if (dialog.open) return;
  if (e.key === 'Escape') toggleMenu(false);
  if (e.key === '/' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) {
    e.preventDefault();
    openSearch();
  }
});

const measure = $('#measure');
if (measure) {
  const encoding = $('#encoding');
  const proofEncoding = $('#proof-encoding');
  const descriptions = [
    'Visible tokens in the reading prompt and the answer. The prompt includes the source.',
    'Input tokens to load the three functions and any helpers, excluding the task and questions.',
    'Output tokens in the first accepted code. BAIFAI used the brief guide.',
    'Output tokens for replacing the sum function. Excludes the previous conversation.',
    'All visible tokens to write and edit, including replayed history. BAIFAI used the brief guide.',
    'Median elapsed milliseconds for a fresh process to run 12 calls, including startup.',
    'Median peak resident memory in MiB per fresh process, including the runtime.'
  ];
  function updateChart() {
    const col = measure.selectedIndex;
    const enc = encoding.selectedIndex;
    if (proofEncoding) proofEncoding.selectedIndex = enc;
    const bars = $$('.metric');
    const values = bars.map(row => JSON.parse(row.dataset.values)[enc][col]);
    const max = Math.max(...values);
    bars.forEach((row,i) => {
      $('rect',row).setAttribute('width', (100*values[i]/max) + '%');
      $('span',row).textContent = col > 4 ? values[i].toFixed(2) : values[i].toLocaleString('en-US');
    });
    $('#legend').textContent = descriptions[col];
    $$('[data-enc]').forEach(el => {el.textContent = el.dataset.enc.split('|')[enc];});
  }
  encoding.onchange = measure.onchange = updateChart;
  if (proofEncoding) proofEncoding.onchange = () => {
    encoding.selectedIndex = proofEncoding.selectedIndex;
    updateChart();
  };
  updateChart();
}
