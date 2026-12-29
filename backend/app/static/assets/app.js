/* ShortcutLearning 前台公共脚本 */
(function () {
  const SL = {};
  SL.user = null;
  SL.site = null;
  SL._titlePage = '';
  SL._titleHome = false;
  /* 站点名称 / 副标题统一取后台「站点设置」下发的 site 配置（未加载或为空时回退默认值） */
  SL.siteName = function () { return (SL.site && SL.site.name) || 'ShortcutLearning'; };
  SL.siteTagline = function () { return (SL.site && SL.site.tagline) || '学快捷键 · 玩 Agent 技能包'; };
  SL.setTitle = function (pageTitle, isHome) {
    SL._titlePage = pageTitle || '';
    SL._titleHome = !!isHome;
    SL.applyTitle();
  };
  SL.TEMPLATES = ['classic', 'timedao'];
  /* 前台 UI 模板：仅作用于前台页面；后台管理固定经典样式，不受模板切换影响。 */
  SL.applyTemplate = function (template) {
    if (location.pathname.startsWith('/admin')) return;
    let chosen = SL.TEMPLATES.includes(template) ? template : null;
    const preview = new URLSearchParams(location.search).get('ui');
    if (SL.TEMPLATES.includes(preview)) chosen = preview;
    if (!chosen) {
      try { const cached = localStorage.getItem('sl_ui_template'); if (SL.TEMPLATES.includes(cached)) chosen = cached; } catch (e) {}
    }
    chosen = chosen || 'classic';
    if (chosen === 'timedao') document.documentElement.setAttribute('data-theme', 'timedao');
    else document.documentElement.removeAttribute('data-theme');
    document.documentElement.setAttribute('data-ui-template', chosen);
  };
  SL.applyTitle = function () {
    const name = SL.siteName();
    if (SL._titleHome) {
      const tag = SL.siteTagline();
      document.title = tag ? `${name} · ${tag}` : name;
      return;
    }
    if (SL._titlePage) document.title = `${SL._titlePage} · ${name}`;
  };
  /* 把配置值同步到页面标记：data-site-name（站点名称）、data-site-tagline（副标题）与浏览器标题 */
  SL.applySite = function () {
    SL.applyTitle();
    SL.applyTemplate(SL.site && SL.site.ui_template);
    document.querySelectorAll('[data-site-name]').forEach((el) => { el.textContent = SL.siteName(); });
    document.querySelectorAll('[data-site-tagline]').forEach((el) => { el.textContent = SL.siteTagline(); });
  };

  SL.esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  SL.qs = (name) => new URLSearchParams(location.search).get(name);
  /* 前台始终挂载新模板样式表（样式只在 html[data-theme="timedao"] 下生效）；后台页面不加载。 */
  if (!location.pathname.startsWith('/admin') && !document.getElementById('theme-timedao-css')) {
    const tl = document.createElement('link');
    tl.id = 'theme-timedao-css'; tl.rel = 'stylesheet'; tl.href = '/assets/theme-timedao.css?v=20261229ad';
    document.head.appendChild(tl);
  }
  (function initTemplateEarly() {
    if (location.pathname.startsWith('/admin')) return;
    const preview = SL.qs('ui');
    let cached = null;
    try { cached = localStorage.getItem('sl_ui_template'); } catch (e) {}
    SL.applyTemplate(SL.TEMPLATES.includes(preview) ? preview : cached);
  })();
  /* 头像：有 SSO 同步来的头像就走同源代理 /api/media/avatar/{id}?v=版本号，图片盖在首字上；
     无头像或加载失败（img 被 onerror 移除）时露出底下的昵称首字。 */
  SL.avatarHtml = function (u, cls = '', style = '') {
    const initial = SL.esc(((u && u.nickname) || '学').slice(0, 1));
    const klass = ('avatar ' + (cls || '')).trim();
    const st = style ? ` style="${style}"` : '';
    if (!u || !u.id || !u.avatar) return `<span class="${klass}"${st}>${initial}</span>`;
    const src = `/api/media/avatar/${u.id}?v=${encodeURIComponent(u.avatar_ver || '')}`;
    return `<span class="${klass}"${st}>${initial}<img src="${src}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()"></span>`;
  };
  SL.money = (cents) => (cents > 0 ? '¥' + (cents / 100).toFixed(cents % 100 === 0 ? 0 : 2) : '免费');
  SL.fmtSize = (n) => {
    n = Number(n || 0);
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    return (n / 1024 / 1024).toFixed(1) + ' MB';
  };
  SL.fmtDur = (sec) => {
    sec = Math.max(0, Math.round(Number(sec || 0)));
    const m = Math.floor(sec / 60), s = sec % 60;
    return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`;
  };
  SL.fmtTime = (iso) => {
    if (!iso) return '-';
    const d = new Date(iso);
    const p = (x) => String(x).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  SL.dateOnly = (iso) => (iso ? SL.fmtTime(iso).slice(0, 10) : '-');

  SL.api = async function (path, opts = {}) {
    const init = { method: opts.method || 'GET', credentials: 'same-origin', headers: {} };
    if (opts.body !== undefined) {
      if (opts.body instanceof FormData) { init.body = opts.body; }
      else { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    }
    const resp = await fetch(path, init);
    let data = null;
    try { data = await resp.json(); } catch (e) { data = null; }
    if (!resp.ok) {
      const err = new Error((data && (data.message || data.detail)) || `请求失败（${resp.status}）`);
      err.status = resp.status; err.code = data && data.code; err.data = data;
      /* 会话失效 / 被踢 / 未登录：统一提示并回登录页（/api/auth/* 由调用方自行处理，避免登录页循环跳转） */
      if (resp.status === 401 && !path.startsWith('/api/auth/')) {
        const code = err.code || 'not_authenticated';
        if (!location.pathname.startsWith('/login')) {
          const next = location.pathname + location.search;
          location.href = `/login?err=${encodeURIComponent(code)}&next=${encodeURIComponent(next)}`;
        }
      }
      throw err;
    }
    return data;
  };

  SL.toast = function (msg, type = '') {
    let root = document.getElementById('toast-root');
    if (!root) { root = document.createElement('div'); root.id = 'toast-root'; document.body.appendChild(root); }
    const el = document.createElement('div');
    el.className = 'toast ' + type;
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => el.remove(), 2600);
  };

  SL.modal = function (html) {
    const mask = document.createElement('div');
    mask.className = 'modal-mask';
    mask.innerHTML = `<div class="modal">${html}</div>`;
    mask.addEventListener('click', (e) => { if (e.target === mask) mask.remove(); });
    document.body.appendChild(mask);
    return mask;
  };
  SL.confirm = function (title, text, okText = '确认') {
    return new Promise((resolve) => {
      const m = SL.modal(`<h3>${SL.esc(title)}</h3><div class="muted">${text}</div>
        <div class="actions"><button class="btn" data-x="no">取消</button><button class="btn btn-pink" data-x="yes">${SL.esc(okText)}</button></div>`);
      m.querySelector('[data-x="no"]').onclick = () => { m.remove(); resolve(false); };
      m.querySelector('[data-x="yes"]').onclick = () => { m.remove(); resolve(true); };
    });
  };

  /* 轻量安全 Markdown 渲染：先转义 HTML 再还原语法，杜绝注入 */
  SL.md = function (src) {
    if (!src) return '';
    let text = SL.esc(src).replace(/\r\n/g, '\n');
    const blocks = [];
    text = text.replace(/```(\w*)\n([\s\S]*?)```/g, (m, lang, code) => {
      blocks.push(`<pre><button class="copy" type="button">复制</button><code>${code.replace(/\n$/, '')}</code></pre>`);
      return `\u0000BLOCK${blocks.length - 1}\u0000`;
    });
    const inlineFmt = (s) => s
      .replace(/`([^`\n]+)`/g, '<code>$1</code>')
      .replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, url) => (/^(\/|https?:\/\/)/.test(url) ? `<img alt="${alt}" src="${url}">` : alt))
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, label, url) => (/^(\/|https?:\/\/)/.test(url) ? `<a href="${url}" target="_blank" rel="noopener">${label}</a>` : label))
      .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    const splitRow = (line) => {
      let s = line.trim();
      if (s.startsWith('|')) s = s.slice(1);
      if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
      const cells = []; let cur = '';
      for (let i = 0; i < s.length; i++) {
        const ch = s[i];
        if (ch === '\\' && s[i + 1] === '|') { cur += '|'; i++; continue; }
        if (ch === '|') { cells.push(cur.trim()); cur = ''; } else cur += ch;
      }
      cells.push(cur.trim());
      return cells;
    };
    const isTableDelim = (line) => {
      if (!line || !line.includes('|')) return false;
      const cells = splitRow(line);
      return cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c));
    };
    const lines = text.split('\n');
    const outLines = [];
    const tables = [];
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      if (line.includes('|') && i + 1 < lines.length && isTableDelim(lines[i + 1])) {
        const header = splitRow(line);
        const aligns = splitRow(lines[i + 1]).map((c) => (c.startsWith(':') && c.endsWith(':') ? 'center' : c.endsWith(':') ? 'right' : c.startsWith(':') ? 'left' : ''));
        let j = i + 2;
        const rows = [];
        while (j < lines.length && lines[j].trim() && lines[j].includes('|')) { rows.push(splitRow(lines[j])); j++; }
        const attr = (idx) => (aligns[idx] ? ` style="text-align:${aligns[idx]}"` : '');
        const headHtml = `<tr>${header.map((c, idx) => `<th${attr(idx)}>${inlineFmt((c || '').trim())}</th>`).join('')}</tr>`;
        const bodyHtml = rows.map((r) => `<tr>${Array.from({ length: header.length }, (_, idx) => `<td${attr(idx)}>${inlineFmt((r[idx] || '').trim())}</td>`).join('')}</tr>`).join('');
        tables.push(`<div class="md-table-wrap"><table><thead>${headHtml}</thead><tbody>${bodyHtml}</tbody></table></div>`);
        outLines.push(`\u0000TABLE${tables.length - 1}\u0000`);
        i = j - 1;
        continue;
      }
      outLines.push(line);
    }
    text = inlineFmt(outLines.join('\n'));
    text = text.replace(/(^|\n)###\s*(.+)/g, '$1<h3>$2</h3>').replace(/(^|\n)##\s*(.+)/g, '$1<h2>$2</h2>').replace(/(^|\n)#\s*(.+)/g, '$1<h1>$2</h1>');
    text = text.replace(/(^|\n)((?:&gt;\s*.+\n?)+)/g, (m, p, body) => p + '<blockquote>' + body.replace(/&gt;\s?/g, '').replace(/\n/g, '<br>') + '</blockquote>');
    text = text.replace(/(^|\n)((?:[-*]\s+.+\n?)+)/g, (m, p, body) => p + '<ul>' + body.split('\n').filter(Boolean).map((l) => '<li>' + l.replace(/^[-*]\s+/, '') + '</li>').join('') + '</ul>');
    text = text.replace(/(^|\n)((?:\d+\.\s+.+\n?)+)/g, (m, p, body) => p + '<ol>' + body.split('\n').filter(Boolean).map((l) => '<li>' + l.replace(/^\d+\.\s+/, '') + '</li>').join('') + '</ol>');
    text = text.replace(/\n/g, '<br>');
    text = text.replace(/\u0000TABLE(\d+)\u0000/g, (m, i) => tables[Number(i)]);
    text = text.replace(/\u0000BLOCK(\d+)\u0000/g, (m, i) => blocks[Number(i)]);
    return text;
  };

  /* 给 .md 里的代码块加上复制按钮（事件委托只绑一次） */
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.md pre .copy');
    if (!btn) return;
    const code = btn.parentElement.querySelector('code');
    if (code) navigator.clipboard.writeText(code.textContent || '').then(() => { btn.textContent = '已复制'; setTimeout(() => (btn.textContent = '复制'), 1200); });
  });

  SL.loadMe = async function () {
    /* 同一次页面加载里 header / 页面脚本可能同时要用户信息，共享同一个在途请求，避免重复打 /api/auth/me；
       请求结束即清空，不缓存结果（签到后 mountHeader 仍会拿到最新豆数）。 */
    if (SL._meInflight) return SL._meInflight;
    SL._meInflight = (async () => {
      try {
        const data = await SL.api('/api/auth/me');
        SL.user = data.user; SL.site = data.site; SL.checkin = data.checkin;
        SL.applySite();
      } catch (e) { SL.user = null; SL.site = null; }
      finally { SL._meInflight = null; }
      return SL.user;
    })();
    return SL._meInflight;
  };

  SL.activeNav = function () {
    const p = location.pathname;
    if (p === '/') return '/';
    if (p.startsWith('/camp')) return '/camps';
    if (p.startsWith('/course')) return '/courses';
    if (p.startsWith('/resource')) return '/resources';
    if (p.startsWith('/skill')) return '/skills';
    if (p.startsWith('/projects')) return '/projects';
    if (p.startsWith('/blog')) return '/blog';
    if (p.startsWith('/about')) return '/about';
    if (p.startsWith('/learn')) return '/courses';
    if (p.startsWith('/vip')) return '/vip';
    if (p.startsWith('/me')) return '/me';
    return '';
  };
  SL.SOURCE_LABEL = { online: '线上支付', offline: '线下人工' };
  SL.sourceLabel = (s) => SL.SOURCE_LABEL[s] || s || '-';

  SL.mountHeader = async function () {
    const el = document.getElementById('site-header');
    if (!el) return;
    await SL.loadMe();
    const active = SL.activeNav();
    const u = SL.user;
    const navVis = {};
    ((SL.site && SL.site.nav) || []).forEach((x) => { if (x && x.key) navVis[x.key] = x.visible !== false; });
    const NAV_KEY = { '/': 'home', '/courses': 'courses', '/camps': 'camps', '/vip': 'vip', '/skills': 'skills', '/resources': 'resources', '/projects': 'projects', '/blog': 'blog', '/about': 'about' };
    const nav = [['/', '首页'], ['/courses', '课程'], ['/camps', '行动营'], ['/vip', '会员'], ['/skills', 'Skills'], ['/resources', '资源库'], ['/projects', '生态'], ['/blog', '博客'], ['/about', '关于']]
      .filter(([href]) => navVis[NAV_KEY[href]] !== false)
      .map(([href, label]) => `<a href="${href}" class="${active === href ? 'active' : ''}">${label}</a>`).join('');
    let right = '';
    if (u) {
      const signed = SL.checkin && SL.checkin.checked_in_today;
      right = `<span class="beans-pill" title="效率豆余额"><span class="dot"></span>${u.beans} 豆</span>
        <button class="btn btn-sm ${signed ? '' : 'btn-yellow'}" id="hdr-checkin" ${signed ? 'disabled' : ''}>${signed ? '今日已签' : '签到领豆'}</button>
        <div class="user-menu" id="user-menu">
          <a class="user-chip" href="/me" title="个人中心">
            ${SL.avatarHtml(u)}<span>${SL.esc(u.nickname || '学员')}</span></a>
          <button class="user-caret" id="user-caret" type="button" aria-haspopup="menu" aria-expanded="false" title="账号菜单">▾</button>
          <div class="user-drop hidden" id="user-drop" role="menu">
            <a role="menuitem" href="/me">👤 个人中心</a>
            <a role="menuitem" href="/me/membership">💎 我的会员</a>
            <a role="menuitem" href="/vip">✨ 会员权益</a>
            ${u.role === 'admin' ? '<a role="menuitem" href="/admin">🛠 管理后台</a>' : ''}
            <button role="menuitem" type="button" id="user-logout">🚪 退出登录</button>
          </div>
        </div>`;
    } else {
      const nxt = encodeURIComponent(location.pathname + location.search);
      right = `<a class="btn btn-sm" href="/api/auth/sso-login?next=${nxt}">登录</a><a class="btn btn-sm btn-pink" href="/api/auth/sso-register?next=${nxt}">注册</a>`;
    }
    el.className = 'site-header';
    const siteName = SL.siteName();
    el.innerHTML = `<div class="inner">
      <a class="brand" href="/"><span class="logo"><img src="/assets/img/ai-logo.png" alt="${SL.esc(siteName)}"></span>${SL.esc(siteName)}</a>
      <button class="nav-toggle" id="nav-toggle" type="button" aria-label="打开导航" aria-expanded="false">☰</button>
      <nav class="nav" id="site-nav">${nav}</nav>
      <div class="header-right">${right}</div></div>`;
    const navToggle = document.getElementById('nav-toggle');
    if (navToggle) {
      navToggle.onclick = (e) => {
        e.stopPropagation();
        const open = el.classList.toggle('nav-open');
        navToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      };
      document.addEventListener('click', (e) => {
        if (el.classList.contains('nav-open') && !e.target.closest('#site-header .inner')) {
          el.classList.remove('nav-open'); navToggle.setAttribute('aria-expanded', 'false');
        }
      });
    }
    const btn = document.getElementById('hdr-checkin');
    if (btn) btn.onclick = async () => {
      try {
        const r = await SL.api('/api/checkin', { method: 'POST' });
        SL.toast(r.message || '签到成功', r.already ? '' : 'ok');
        await SL.mountHeader();
        document.dispatchEvent(new CustomEvent('sl:beans', { detail: r }));
      } catch (e) { SL.toast(e.message, 'err'); }
    };
    /* 头像/用户名 → 个人中心 /me；鼠标悬浮即可展开下拉菜单（个人中心 / 管理后台[仅管理员] / 退出登录），▾ 点击也能切换 */
    const menu = document.getElementById('user-menu');
    const caret = document.getElementById('user-caret');
    const drop = document.getElementById('user-drop');
    if (menu && caret && drop) {
      let hideTimer = null;
      const openMenu = () => {
        clearTimeout(hideTimer);
        drop.classList.remove('hidden');
        caret.setAttribute('aria-expanded', 'true');
      };
      const closeMenu = () => {
        clearTimeout(hideTimer);
        drop.classList.add('hidden');
        caret.setAttribute('aria-expanded', 'false');
      };
      menu.addEventListener('mouseenter', openMenu);
      menu.addEventListener('mouseleave', () => {
        hideTimer = setTimeout(() => { drop.classList.add('hidden'); caret.setAttribute('aria-expanded', 'false'); }, 220);
      });
      caret.onclick = (e) => {
        e.stopPropagation();
        if (drop.classList.contains('hidden')) openMenu(); else closeMenu();
      };
      const lo = document.getElementById('user-logout');
      if (lo) lo.onclick = () => SL.logout();
      if (!document._slUserMenuBound) {
        document._slUserMenuBound = true;
        document.addEventListener('click', (e) => {
          const d = document.getElementById('user-drop'), c = document.getElementById('user-caret');
          if (d && c && !d.classList.contains('hidden') && !e.target.closest('#user-menu')) {
            d.classList.add('hidden'); c.setAttribute('aria-expanded', 'false');
          }
        });
        document.addEventListener('keydown', (e) => {
          if (e.key !== 'Escape') return;
          const d = document.getElementById('user-drop'), c = document.getElementById('user-caret');
          if (d && c && !d.classList.contains('hidden')) { d.classList.add('hidden'); c.setAttribute('aria-expanded', 'false'); }
        });
      }
    }
  };

  SL.mountFooter = function () {
    const el = document.getElementById('site-footer');
    if (!el) return;
    el.className = 'site-footer';
    const year = new Date().getFullYear();
    const siteName = SL.siteName();
    const tagline = SL.siteTagline();
    el.innerHTML = `<div class="inner">
      <div class="footer-grid">
        <div class="footer-col footer-brand">
          <a class="brand" href="/"><span class="logo"><img src="/assets/img/ai-logo.png" alt="${SL.esc(siteName)}"></span>${SL.esc(siteName)}</a>
          <p style="margin-top:12px;max-width:280px">${SL.esc(tagline)}</p>
          <span class="ft-pill">职场提效 · 商业实战 · AI资产配置</span>
        </div>
        <div class="footer-col">
          <h5>学习</h5>
          <a href="/courses">AI 课程</a>
          <a href="/camps">行动营</a>
          <a href="/skills">Skills 技能包</a>
          <a href="/resources">资源库</a>
          <a href="https://aimap.link/" target="_blank" rel="noopener noreferrer">AI 地图 ↗</a>
        </div>
        <div class="footer-col">
          <h5>共建</h5>
          <a href="/projects">生态项目</a>
          <a href="/blog">最新博客</a>
          <a href="/me">个人中心</a>
          <a href="/about">关于 AI快捷键</a>
        </div>
        <div class="footer-col">
          <h5>社区主张</h5>
          <p>真实 · 诚实 · 主动</p>
          <p>长期主义 · 共生</p>
          <p>像种树一样自然生长</p>
        </div>
      </div>
      <div class="footer-bottom">
        <span>© ${year} ${SL.esc(siteName)} · ${SL.esc(tagline)}</span>
        <span>Powered by <a class="footer-power" href="https://kuaijiejian.xyz" target="_blank" rel="noopener noreferrer">AI快捷键</a></span>
      </div>
      <span class="footer-copyright" style="display:none" aria-hidden="true">版权声明：本页脚标识禁止删除或修改。</span>
    </div>`;
  };

  SL.logout = async function () {
    try {
      const r = await SL.api('/api/auth/logout', { method: 'POST' });
      location.href = (r && r.sso_logout_url) || '/';
    } catch (e) { location.href = '/'; }
  };

  SL.goLogin = function () {
    location.href = `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
  };

  SL.coverHtml = function (cover, fallbackEmoji, cls) {
    if (cover) return `<img src="${SL.esc(cover)}" alt="">`;
    return `<span>${fallbackEmoji || '📘'}</span>`;
  };

  SL.courseCard = function (c) {
    const isArticle = c.type === 'article';
    const priceCls = c.price_cents > 0 ? 'price' : 'price free';
    const via = c.access_via;
    const stateTags = via === 'member'
      ? '<span class="tag tag-pink">会员免费学</span>'
      : (c.purchased ? '<span class="tag tag-green">已购</span>' : (c.member_free ? '<span class="tag tag-yellow">会员免费</span>' : ''));
    return `<a class="card c-card" href="/course/${c.id}">
      <div class="c-cover">${SL.coverHtml(c.cover, isArticle ? '📖' : '🎬')}
        <div class="badge"><span class="tag ${isArticle ? 'tag-purple' : 'tag-blue'}">${isArticle ? '图文' : '视频'}</span>${stateTags}</div>
      </div>
      <div class="c-body">
        <div class="c-title">${SL.esc(c.title)}</div>
        <div class="c-intro">${SL.esc(c.intro || '')}</div>
        <div class="c-meta"><span class="${priceCls}">${SL.money(c.price_cents)}</span>
          <span class="muted small">${isArticle ? '图文阅读' : '视频课程'}</span></div>
      </div></a>`;
  };

  SL.resourceCard = function (r) {
    const ext = (r.file_ext || 'file').toUpperCase();
    return `<a class="card c-card" href="/resource/${r.id}">
      <div class="c-cover" style="background:linear-gradient(135deg,var(--orange-soft),var(--yellow-soft))">${SL.coverHtml(r.cover, '📦')}
        <div class="badge"><span class="tag tag-orange">${SL.esc(ext)}</span></div>
        <div class="badge-r">${r.unlocked ? '<span class="tag tag-green">已解锁</span>' : ''}</div>
      </div>
      <div class="c-body">
        <div class="c-title">${SL.esc(r.title)}</div>
        <div class="c-meta"><span class="price ${r.price_beans > 0 ? 'beans' : 'free'}">${r.price_beans > 0 ? r.price_beans + ' 效率豆' : '免费'}</span>
          <span class="muted small">${SL.fmtSize(r.file_size)}</span></div>
      </div></a>`;
  };

  SL.skillCard = function (s) {
    const color = s.color || '#DCEBFF';
    const icon = s.icon ? `<img src="${SL.esc(s.icon)}" alt="">` : SL.esc((s.name || '技')[0]);
    const priceTag = s.price_beans > 0 ? `<span class="tag tag-yellow">${s.price_beans} 豆</span>` : '<span class="tag tag-green">免费</span>';
    const tags = (s.tags || []).map((t) => `<span class="tag tag-gray">${SL.esc(t)}</span>`).join('');
    return `<a class="card s-card" href="/skill/${encodeURIComponent(s.slug)}">
      <div class="s-head"><div class="s-icon" style="background:${SL.esc(color)}">${icon}</div>
        <div><div class="s-name">${SL.esc(s.name)}</div><div class="muted small">${s.version ? 'v' + SL.esc(s.version) : ''}</div></div></div>
      <div class="s-summary">${SL.esc(s.summary || '')}</div>
      <div class="tags">${tags}</div>
      <div class="s-foot">${priceTag}${s.unlocked ? '<span class="tag tag-green">已获取</span>' : '<span class="muted">查看介绍 →</span>'}</div>
    </a>`;
  };

  SL.hostOf = function (url) {
    try { return new URL(url).host; } catch (e) { return ''; }
  };

  SL.projectCard = function (p) {
    const logo = p.icon ? `<img src="${SL.esc(p.icon)}" alt="">` : SL.esc(p.emoji || '🚀');
    const tags = (p.tags || []).map((t) => `<span class="tag tag-gray">${SL.esc(t)}</span>`).join('');
    return `<a class="card p-card" href="${SL.esc(p.url)}" target="_blank" rel="noopener noreferrer" data-pid="${p.id}" data-purl="${SL.esc(p.url)}" title="打开 ${SL.esc(p.url)}">
      <div class="p-head">
        <div class="p-logo" style="background:${SL.esc(p.color || '#DCEBFF')}">${logo}</div>
        <div class="p-head-txt">
          <div class="p-name">${SL.esc(p.name)}<span class="p-arrow">↗</span></div>
          <div class="p-host mono">${SL.esc(SL.hostOf(p.url))}</div>
        </div>
      </div>
      <div class="p-tagline">${SL.esc(p.tagline || '')}</div>
      <div class="tags">${p.category ? `<span class="tag tag-blue">${SL.esc(p.category)}</span>` : ''}${tags}</div>
      <div class="p-foot"><span class="p-live"><i class="badge-dot" style="background:var(--green)"></i>已上线</span><span class="p-go">访问项目 →</span></div>
    </a>`;
  };

  SL.postCard = function (p) {
    const cover = p.cover ? `<img src="${SL.esc(p.cover)}" alt="">` : `<span class="b-emoji">${SL.esc(p.emoji || '📝')}</span>`;
    const tags = (p.tags || []).map((t) => `<span class="tag tag-gray">${SL.esc(t)}</span>`).join('');
    return `<a class="card b-card" href="/blog/${encodeURIComponent(p.slug)}">
      <div class="b-cover">${cover}${p.featured ? '<span class="b-badge"><span class="tag tag-pink">精选</span></span>' : ''}</div>
      <div class="b-body">
        <div class="b-title">${SL.esc(p.title)}</div>
        <div class="b-summary">${SL.esc(p.summary || '')}</div>
        <div class="tags">${tags}</div>
        <div class="b-meta"><span>${SL.esc(p.author || '')}</span><span>${SL.dateOnly(p.published_at)} · ${p.read_minutes || 1} 分钟阅读</span></div>
      </div></a>`;
  };

  SL.skeletonGrid = (n = 4) => `<div class="grid grid-4">${Array.from({ length: n }).map(() => '<div class="skeleton" style="height:230px"></div>').join('')}</div>`;

  window.SL = SL;
  document.addEventListener('DOMContentLoaded', () => { SL.mountHeader().then(() => SL.mountFooter()); });
})();