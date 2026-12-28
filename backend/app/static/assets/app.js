/* ShortcutLearning 前台公共脚本 */
(function () {
  const SL = {};
  SL.user = null;
  SL.site = null;

  SL.esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  SL.qs = (name) => new URLSearchParams(location.search).get(name);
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
    text = text.replace(/`([^`\n]+)`/g, '<code>$1</code>');
    text = text.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, url) => (/^(\/|https?:\/\/)/.test(url) ? `<img alt="${alt}" src="${url}">` : alt));
    text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, label, url) => (/^(\/|https?:\/\/)/.test(url) ? `<a href="${url}" target="_blank" rel="noopener">${label}</a>` : label));
    text = text.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    text = text.replace(/(^|\n)###\s*(.+)/g, '$1<h3>$2</h3>').replace(/(^|\n)##\s*(.+)/g, '$1<h2>$2</h2>').replace(/(^|\n)#\s*(.+)/g, '$1<h1>$2</h1>');
    text = text.replace(/(^|\n)((?:&gt;\s*.+\n?)+)/g, (m, p, body) => p + '<blockquote>' + body.replace(/&gt;\s?/g, '').replace(/\n/g, '<br>') + '</blockquote>');
    text = text.replace(/(^|\n)((?:[-*]\s+.+\n?)+)/g, (m, p, body) => p + '<ul>' + body.split('\n').filter(Boolean).map((l) => '<li>' + l.replace(/^[-*]\s+/, '') + '</li>').join('') + '</ul>');
    text = text.replace(/(^|\n)((?:\d+\.\s+.+\n?)+)/g, (m, p, body) => p + '<ol>' + body.split('\n').filter(Boolean).map((l) => '<li>' + l.replace(/^\d+\.\s+/, '') + '</li>').join('') + '</ol>');
    text = text.replace(/\n/g, '<br>');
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
      } catch (e) { SL.user = null; SL.site = null; }
      finally { SL._meInflight = null; }
      return SL.user;
    })();
    return SL._meInflight;
  };

  SL.activeNav = function () {
    const p = location.pathname;
    if (p === '/') return '/';
    if (p.startsWith('/course')) return '/courses';
    if (p.startsWith('/resource')) return '/resources';
    if (p.startsWith('/skill')) return '/skills';
    if (p.startsWith('/projects')) return '/projects';
    if (p.startsWith('/blog')) return '/blog';
    if (p.startsWith('/about')) return '/about';
    if (p.startsWith('/learn')) return '/courses';
    if (p.startsWith('/me')) return '/me';
    return '';
  };

  SL.mountHeader = async function () {
    const el = document.getElementById('site-header');
    if (!el) return;
    await SL.loadMe();
    const active = SL.activeNav();
    const u = SL.user;
    const nav = [['/', '首页'], ['/courses', '课程'], ['/skills', 'Skills'], ['/resources', '资源库'], ['/projects', '生态'], ['/blog', '博客'], ['/about', '关于']]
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
            ${u.role === 'admin' ? '<a role="menuitem" href="/admin">🛠 管理后台</a>' : ''}
            <button role="menuitem" type="button" id="user-logout">🚪 退出登录</button>
          </div>
        </div>`;
    } else {
      right = `<a class="btn btn-sm btn-primary" href="/login?next=${encodeURIComponent(location.pathname + location.search)}">登录</a>`;
    }
    el.className = 'site-header';
    el.innerHTML = `<div class="inner">
      <a class="brand" href="/"><span class="logo"><img src="/assets/img/ai-logo.png" alt="AI快捷键"></span>ShortcutLearning</a>
      <nav class="nav">${nav}</nav>
      <div class="header-right">${right}</div></div>`;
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
    el.innerHTML = `<div class="inner">
      <div class="footer-grid">
        <div class="footer-col footer-brand">
          <a class="brand" href="/"><span class="logo"><img src="/assets/img/ai-logo.png" alt="AI快捷键"></span>ShortcutLearning</a>
          <p style="margin-top:12px;max-width:280px">成为 AI 生产力落地的实践社区，一个开放、共创的分布式 AI 知识社区。</p>
          <span class="ft-pill">职场提效 · 商业实战 · AI资产配置</span>
        </div>
        <div class="footer-col">
          <h5>学习</h5>
          <a href="/courses">AI 课程</a>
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
        <span>© ${year} ShortcutLearning · 探索 AI 生产力最佳实践，帮助个人和组织提升效率、重构业务、把握 AI 时代的长期机会</span>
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
    return `<a class="card c-card" href="/course/${c.id}">
      <div class="c-cover">${SL.coverHtml(c.cover, isArticle ? '📖' : '🎬')}
        <div class="badge"><span class="tag ${isArticle ? 'tag-purple' : 'tag-blue'}">${isArticle ? '图文' : '视频'}</span>${c.purchased ? '<span class="tag tag-green">已购</span>' : ''}</div>
      </div>
      <div class="c-body">
        <div class="c-title">${SL.esc(c.title)}</div>
        <div class="c-intro">${SL.esc(c.intro || '')}</div>
        <div class="c-meta"><span class="${priceCls}">${SL.money(c.price_cents)}</span>
          <span class="muted small">${c.skill ? SL.esc(c.skill.name) : (isArticle ? '图文阅读' : '视频课程')}</span></div>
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