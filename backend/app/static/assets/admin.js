/* ShortcutLearning 管理后台（hash 路由，无依赖） */
(function () {
  const root = document.getElementById('admin-root');
  const esc = SL.esc;
  const PAGE_SIZE = 20;
  const state = { me: null, courses: [], skills: [], memberLevels: null };

  const COURSE_STATUS = { draft: ['草稿', 'tag-gray'], on: ['已上架', 'tag-green'], off: ['已下架', 'tag-orange'] };
  const RES_STATUS = { draft: ['草稿', 'tag-gray'], on: ['已上架', 'tag-green'], off: ['已下架', 'tag-orange'] };
  const SKILL_STATUS = { draft: ['未发布', 'tag-gray'], published: ['已发布', 'tag-green'] };
  const PROJECT_STATUS = { published: ['已上线', 'tag-green'], hidden: ['已下线', 'tag-gray'] };
  const POST_STATUS = { draft: ['草稿', 'tag-gray'], published: ['已发布', 'tag-green'] };
  const ORDER_STATUS = { 0: ['待支付', 'tag-yellow'], 1: ['已支付', 'tag-green'], 2: ['已退款', 'tag-gray'], 3: ['已关闭', 'tag-gray'] };
const ORDER_TYPE = { course: ['课程', 'tag-blue'], member: ['会员', 'tag-pink'], camp: ['行动营', 'tag-yellow'] };
const ORDER_SOURCE = { online: ['线上支付', 'tag-green'], offline: ['线下人工', 'tag-orange'] };
const PERIOD_LABEL = { yearly: '年卡', lifetime: '终身卡' };
const LEVEL_STATUS = { on: ['上架', 'tag-green'], off: ['下架', 'tag-gray'] };
const MEMBERSHIP_STATUS = { active: ['生效中', 'tag-green'], scheduled: ['未开始', 'tag-yellow'], expired: ['已过期', 'tag-orange'], revoked: ['已撤销', 'tag-gray'] };
  const BIZ = { register: '注册赠送', checkin: '每日签到', resource_unlock: '解锁资源', skill_unlock: '解锁技能包', admin_adjust: '管理员调整' };
  const ROLE = { admin: '管理员', user: '学员' };

  /* 左侧导航：一级菜单（内容为可展开的子页面分组） */
  const CONTENT_CHILDREN = [
    ['courses', '📚 课程'], ['camps', '🏕️ 行动营'], ['resources', '📦 资源'], ['skills', '🔌 技能包'], ['projects', '🧭 生态'],
  ];
  const NAV = [
    ['overview', '📊 概览'],
    { group: 'content', label: '🗂 内容', children: CONTENT_CHILDREN },
    ['posts', '📝 文章'],
    ['orders', '🧾 订单'], ['members', '💎 会员'], ['users', '👥 用户'],
    ['beans', '🫘 效率豆'], ['settings', '⚙️ 站点设置'],
  ];

  function shell(active) {
    const contentActive = CONTENT_CHILDREN.some(([k]) => k === active);
    const contentOpen = shell._contentOpen == null ? contentActive : shell._contentOpen;
    const navHtml = NAV.map((item) => {
      if (Array.isArray(item)) {
        const [k, label] = item;
        return `<a class="nav-item ${active === k ? 'active' : ''}" href="#/${k}">${label}</a>`;
      }
      return `<div class="nav-group ${contentOpen ? 'open' : ''} ${contentActive ? 'has-active' : ''}" id="nav-group-content">
        <button type="button" class="nav-group-title" id="nav-content-toggle" aria-expanded="${contentOpen}"><span>${item.label}</span><span class="nav-caret" aria-hidden="true">▾</span></button>
        <div class="nav-sub">${item.children.map(([k, label]) => `<a class="nav-item ${active === k ? 'active' : ''}" href="#/${k}">${label}</a>`).join('')}</div>
      </div>`;
    }).join('');
    root.innerHTML = `<div class="admin-shell">
      <aside class="admin-side">
        <a class="brand" href="/" title="返回前台"><span class="logo"><img src="/assets/img/ai-logo.png" alt="${esc(SL.siteName())}"></span>${esc(SL.siteName())}</a>
        ${navHtml}
        <div class="admin-me" id="admin-me">
          <div class="admin-me-menu hidden" id="admin-me-menu" role="menu">
            <a role="menuitem" href="/"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v9.5h13V10"/></svg>返回前台</a>
            <button role="menuitem" type="button" class="admin-me-logout" id="admin-logout"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9.5 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h3.5"/><path d="M15 8l4 4-4 4"/><path d="M19 12H9"/></svg>退出登录</button>
          </div>
          <button class="admin-me-btn" type="button" id="admin-me-toggle" aria-haspopup="menu" aria-expanded="false" title="账号菜单">
            ${SL.avatarHtml(state.me, 'admin-me-avatar')}
            <div class="admin-me-txt">
              <div class="admin-me-name" title="${esc(state.me.nickname)}">${esc(state.me.nickname)}</div>
              <div class="admin-me-role">管理员</div>
            </div>
            <span class="admin-me-caret" aria-hidden="true">▾</span>
          </button>
        </div>
      </aside>
      <main class="admin-main" id="admin-view"></main></div>`;
    /* 左下角管理员块：点击向上展开菜单（返回前台 / 退出登录），点空白或 Esc 收起。
       shell() 每次切路由都会重建 DOM，文档级监听只绑一次，通过 id 取当前节点。 */
    const meBox = document.getElementById('admin-me');
    const meBtn = document.getElementById('admin-me-toggle');
    const meMenu = document.getElementById('admin-me-menu');
    if (meBtn && meMenu) {
      meBtn.onclick = (e) => {
        e.stopPropagation();
        const willOpen = meMenu.classList.contains('hidden');
        meMenu.classList.toggle('hidden', !willOpen);
        meBox.classList.toggle('open', willOpen);
        meBtn.setAttribute('aria-expanded', String(willOpen));
      };
    }
    if (!shell._meDocBound) {
      shell._meDocBound = true;
      const closeMe = () => {
        const box = document.getElementById('admin-me');
        const menu = document.getElementById('admin-me-menu');
        const btn = document.getElementById('admin-me-toggle');
        if (!box || !menu) return;
        menu.classList.add('hidden');
        box.classList.remove('open');
        if (btn) btn.setAttribute('aria-expanded', 'false');
      };
      document.addEventListener('click', (e) => {
        const box = document.getElementById('admin-me');
        if (box && !box.contains(e.target)) closeMe();
      });
      document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMe(); });
    }
    const lo = document.getElementById('admin-logout');
    if (lo) lo.onclick = () => SL.logout();
    const cg = document.getElementById('nav-group-content');
    const ct = document.getElementById('nav-content-toggle');
    if (cg && ct) {
      ct.onclick = () => {
        const willOpen = !cg.classList.contains('open');
        cg.classList.toggle('open', willOpen);
        ct.setAttribute('aria-expanded', String(willOpen));
        shell._contentOpen = willOpen;
      };
    }
    return document.getElementById('admin-view');
  }
  function top(title, sub, actions) {
    return `<div class="admin-top"><div><h1>${title}</h1>${sub ? `<div class="sub">${sub}</div>` : ''}</div><div class="row">${actions || ''}</div></div>`;
  }
  /* 独立表单页：统一标题 + 返回按钮 + 面板容器；返回 view 以便沿用表单事件绑定 */
  function renderFormPage(view, title, sub, backHref, html) {
    view.innerHTML = top(title, sub, `<a class="btn" href="${backHref}">← 返回</a>`) + `<div class="panel">${html}</div>`;
    return view;
  }
  const opt = (v, label, cur) => `<option value="${esc(v)}" ${String(cur) === String(v) ? 'selected' : ''}>${esc(label)}</option>`;
  const emptyRow = (cols, text) => `<tr><td colspan="${cols}" class="muted center" style="padding:30px">${text}</td></tr>`;
  const boolTag = (ok, yes = '是', no = '否') => (ok ? `<span class="tag tag-green">${yes}</span>` : `<span class="tag tag-gray">${no}</span>`);
  /* 会员等级下拉（按 rank 去重，rank=0 为普通用户基线） */
  function levelOptionsHtml(cur, includeBase = false) {
    const seen = new Map();
    if (includeBase) seen.set(0, '普通用户（注册即享）');
    (state.memberLevels || []).forEach((l) => { if (!seen.has(l.rank)) seen.set(l.rank, `${l.name}（rank ${l.rank}${l.status === 'off' ? ' · 已下架' : ''}）`); });
    return Array.from(seen.entries()).sort((a, b) => a[0] - b[0]).map(([rank, label]) => opt(rank, label, cur)).join('');
  }

  /* 上传：kind = image | video | resource | skill */
  async function upload(kind, file) {
    const fd = new FormData();
    fd.append('file', file);
    return SL.api(`/api/admin/uploads?kind=${kind}`, { method: 'POST', body: fd });
  }
  /* 图片上传通用绑定：input[type=file] → hidden[name=cover] + 预览 */
  function bindImageUpload(m, { fileSel, hiddenName, previewSel, nameSel }) {
    const f = m.querySelector(fileSel);
    if (!f) return;
    f.onchange = async () => {
      const file = f.files[0];
      if (!file) return;
      const nameEl = m.querySelector(nameSel);
      if (nameEl) nameEl.textContent = '上传中…';
      try {
        const r = await upload('image', file);
        m.querySelector(`[name="${hiddenName}"]`).value = r.url;
        const pv = m.querySelector(previewSel);
        if (pv) pv.innerHTML = `<img src="${esc(r.url)}" alt="">`;
        if (nameEl) nameEl.textContent = `已上传（${SL.fmtSize(r.size)}）`;
      } catch (e) { SL.toast(e.message, 'err'); if (nameEl) nameEl.textContent = '上传失败'; }
    };
  }

  /* ====================================================================== 概览 */
  async function renderOverview(view) {
    const o = await SL.api('/api/admin/overview');
    const max = Math.max(1, ...o.revenue_7d.map((d) => d.cents));
    const rev7 = o.revenue_7d.reduce((a, d) => a + d.cents, 0);
    view.innerHTML = top('概览', '只读聚合，不做复杂 BI', '<button class="btn btn-sm" id="ov-refresh">↻ 刷新</button>') + `
      <div class="stat-grid">
        <div class="stat-card hl-y"><div class="lb">今日营收</div><div class="v">${SL.money(o.today_revenue_cents)}</div><div class="hint">今日支付订单 ${o.today_orders} 笔</div></div>
        <div class="stat-card hl-p"><div class="lb">近 7 日营收</div><div class="v">${SL.money(rev7)}</div><div class="hint">累计营收 ${SL.money(o.total_revenue_cents)}</div></div>
        <div class="stat-card hl-b"><div class="lb">课程</div><div class="v">${o.courses_total}</div><div class="hint">已上架 ${o.courses_on} 门</div></div>
        <div class="stat-card hl-g"><div class="lb">学员</div><div class="v">${o.users_total}</div><div class="hint">今日签到 ${o.today_checkins} 人</div></div>
      </div>
      <div class="stat-grid">
        <div class="stat-card"><div class="lb">Agent 技能包</div><div class="v">${o.skills_total}</div><div class="hint">已发布 ${o.skills_published} 个</div></div>
        <div class="stat-card"><div class="lb">资源</div><div class="v">${o.resources_on}</div><div class="hint">累计下载 ${o.resource_downloads} 次</div></div>
        <div class="stat-card"><div class="lb">订单</div><div class="v">${o.paid_orders}</div><div class="hint">已支付 · 待支付 ${o.pending_orders} 笔</div></div>
        <div class="stat-card"><div class="lb">效率豆</div><div class="v">${o.beans_issued - o.beans_spent}</div><div class="hint">累计发放 ${o.beans_issued} · 累计消耗 ${o.beans_spent}</div></div>
      </div>
      <div class="panel"><div class="panel-head"><h3>近 7 日营收</h3><span class="muted small">单位：元</span></div>
        <div style="display:flex;align-items:flex-end;gap:12px;height:170px;padding:6px 4px 0">
          ${o.revenue_7d.map((d) => `<div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:6px;height:100%;justify-content:flex-end">
            <div class="small muted">${d.cents ? SL.money(d.cents) : ''}</div>
            <div style="width:100%;max-width:54px;border-radius:8px 8px 4px 4px;background:${d.cents ? 'linear-gradient(180deg,var(--pink),#FFB3C1)' : 'var(--line-2)'};height:${Math.max(4, Math.round((d.cents / max) * 100))}%"></div>
            <div class="small muted">${d.date.slice(5)}</div></div>`).join('')}
        </div></div>
      <div class="panel"><div class="panel-head"><h3>快捷维护</h3></div>
        <div class="row"><button class="btn" id="ov-close">清理超时未支付订单</button><button class="btn" id="ov-recon">效率豆对账</button>
          <a class="btn" href="#/courses">管理课程</a><a class="btn" href="#/skills">管理技能包</a><a class="btn" href="#/resources">管理资源</a><a class="btn" href="#/projects">管理项目</a><a class="btn" href="#/posts">管理博客</a></div>
        <div class="muted small" style="margin-top:10px">待支付订单超过有效期（默认 48 小时）会自动关闭，服务端定时任务也会巡检；「对账」会比较每个用户的余额与账本流水汇总是否一致。</div></div>`;
    document.getElementById('ov-refresh').onclick = () => route();
    document.getElementById('ov-close').onclick = async (e) => {
      e.target.disabled = true;
      try { const r = await SL.api('/api/admin/maintenance/close-orders', { method: 'POST' }); SL.toast(`已关闭 ${r.closed} 笔超时订单`, 'ok'); route(); } catch (err) { SL.toast(err.message, 'err'); e.target.disabled = false; }
    };
    document.getElementById('ov-recon').onclick = async () => {
      try { const r = await SL.api('/api/admin/beans/reconcile'); if (r.ok) SL.toast('对账通过：余额与流水一致', 'ok'); else SL.modal(`<h3>对账发现不一致</h3><pre class="mono small" style="white-space:pre-wrap">${esc(JSON.stringify(r.mismatches, null, 2))}</pre><div class="actions"><button class="btn" onclick="this.closest('.modal-mask').remove()">关闭</button></div>`); }
      catch (err) { SL.toast(err.message, 'err'); }
    };
  }

  /* ====================================================================== 课程 */
  async function renderCourseForm(view, courseId) {
    if (!state.skills || !state.skills.length) state.skills = (await SL.api('/api/admin/skills')).items;
    if (!state.memberLevels || !state.memberLevels.length) state.memberLevels = (await SL.api('/api/admin/member/levels')).items;
    let c = null;
    if (courseId) {
      if (!state.courses || !state.courses.length) state.courses = (await SL.api('/api/admin/courses')).items;
      c = state.courses.find((x) => String(x.id) === String(courseId));
      if (!c) { view.innerHTML = '<div class="empty card"><h3>课程不存在</h3><a class="btn" href="#/courses">返回课程列表</a></div>'; return; }
    }
    const isEdit = !!c;
    const d = c || { title: '', type: 'video', price_cents: 0, valid_days: 0, trial_seconds: 180, trial_chapters: 1, sort: 0, cover: '', intro: '', status: 'draft', member_free: false, member_free_level: 1 };
    const m = renderFormPage(view, isEdit ? '编辑课程' : '新建课程', isEdit ? `课程 #${c.id} · ${esc(c.title)}` : '填写课程基础信息、价格、试看与会员免费规则', '#/courses', `
      <div class="form-grid">
        <div class="field full"><label class="req">课程标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="150"></div>
        <div class="field"><label class="req">课程类型</label><select class="input" name="type" ${isEdit ? 'disabled' : ''}>${opt('video', '视频课程', d.type)}${opt('article', '图文课程', d.type)}</select><span class="hint">${isEdit ? '创建后不可修改类型' : '创建后不可修改'}</span></div>
        <div class="field"><label>售价（元）</label><input class="input" name="price_yuan" type="number" min="0" step="0.01" value="${d.price_cents ? (d.price_cents / 100).toFixed(2) : '0'}"><span class="hint">填 0 为免费课程，领取时直接开通</span></div>
        <div class="field"><label>有效期（天）</label><input class="input" name="valid_days" type="number" min="0" value="${d.valid_days}"><span class="hint">0 = 永久有效</span></div>
        <div class="field"><label>试看秒数（视频课）</label><input class="input" name="trial_seconds" type="number" min="0" value="${d.trial_seconds}"><span class="hint">按章节顺序累计，默认 180 秒（3 分钟）</span></div>
        <div class="field"><label>试读章数（图文课）</label><input class="input" name="trial_chapters" type="number" min="0" value="${d.trial_chapters}"><span class="hint">未购可免费读前 N 章</span></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort}"></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['draft', 'on', 'off'].map((k) => opt(k, COURSE_STATUS[k][0], d.status)).join('')}</select></div>
        <div class="field"><label>会员免费看课</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="member_free" ${d.member_free ? 'checked' : ''}> 开启后，有效会员可免费学习本课程</label><span class="hint">仅对「会员免费课程」生效，需同时启用权益「免费学习全站所有课程」</span></div>
        <div class="field"><label>最低会员等级</label><select class="input" name="member_free_level">${levelOptionsHtml(d.member_free_level || 1)}</select><span class="hint">达到该等级及以上的有效会员可免费学（高等级自动继承）</span></div>
        <div class="field full"><label>封面图</label>
          <div class="upload-line"><div class="thumb-sm" id="cover-prev">${d.cover ? `<img src="${esc(d.cover)}" alt="">` : '🖼'}</div>
            <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" id="cover-file"><span class="file-name" id="cover-name">${d.cover ? '已设置' : '支持 png / jpg / webp / gif，建议 16:10'}</span>
            <button class="btn btn-sm" type="button" id="cover-clear">清空</button></div>
          <input type="hidden" name="cover" value="${esc(d.cover || '')}"></div>
        <div class="field full"><label>课程介绍（支持 Markdown）</label><textarea class="input" name="intro" style="min-height:130px">${esc(d.intro || '')}</textarea></div>
      </div>
      <div class="actions"><a class="btn" href="#/courses">取消</a><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建课程'}</button></div>`);
    bindImageUpload(m, { fileSel: '#cover-file', hiddenName: 'cover', previewSel: '#cover-prev', nameSel: '#cover-name' });
    m.querySelector('#cover-clear').onclick = () => { m.querySelector('[name="cover"]').value = ''; m.querySelector('#cover-prev').innerHTML = '🖼'; m.querySelector('#cover-name').textContent = '已清空'; };
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const priceYuan = parseFloat(g('price_yuan') || '0');
      if (!g('title').trim()) return SL.toast('课程标题不能为空', 'err');
      if (isNaN(priceYuan) || priceYuan < 0) return SL.toast('售价不合法', 'err');
      const payload = {
        title: g('title').trim(), price_cents: Math.round(priceYuan * 100),
        valid_days: parseInt(g('valid_days') || '0', 10), trial_seconds: parseInt(g('trial_seconds') || '0', 10),
        trial_chapters: parseInt(g('trial_chapters') || '0', 10),
        sort: parseInt(g('sort') || '0', 10), status: g('status'), cover: g('cover') || null, intro: g('intro'),
        member_free: !!m.querySelector('[name="member_free"]').checked,
        member_free_level: parseInt(g('member_free_level') || '1', 10),
      };
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/courses/${c.id}`, { method: 'PATCH', body: payload });
        else { payload.type = g('type'); await SL.api('/api/admin/courses', { method: 'POST', body: payload }); }
        SL.toast(isEdit ? '已保存' : '课程已创建', 'ok'); location.hash = '#/courses';
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderCourses(view, parts = []) {
    if (parts[0] && parts[1] === 'chapters') {
      if (parts[2] === 'new') return renderChapterForm(view, parts[0], null);
      if (parts[2] && parts[3] === 'edit') return renderChapterForm(view, parts[0], parts[2]);
      return renderChapters(view, parts[0]);
    }
    if (parts[0] === 'new') return renderCourseForm(view, null);
    if (parts[0] && parts[1] === 'edit') return renderCourseForm(view, parts[0]);
    if (!state.memberLevels) state.memberLevels = (await SL.api('/api/admin/member/levels')).items;
    const q = state.courseQ || '';
    const data = await SL.api('/api/admin/courses?q=' + encodeURIComponent(q));
    state.courses = data.items;
    view.innerHTML = top('课程管理', '课程 ID 永不复用；编辑只改字段，已购用户的订单快照不受影响', '<a class="btn btn-pink" href="#/courses/new">+ 新建课程</a>') + `
      <div class="panel"><div class="panel-head">
        <div class="row"><input class="input" id="course-q" placeholder="搜索课程标题" value="${esc(q)}" style="max-width:240px;padding:8px 12px"><button class="btn btn-sm" id="course-search">搜索</button></div>
        <span class="muted small">共 ${data.items.length} 门</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>课程</th><th>类型</th><th>价格</th><th>有效期</th><th>试看</th><th>章节</th><th>状态</th><th>排序</th><th>操作</th></tr></thead><tbody>
        ${data.items.map((c) => `<tr>
          <td>${c.id}</td>
          <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm">${c.cover ? `<img src="${esc(c.cover)}" alt="">` : (c.type === 'article' ? '📖' : '🎬')}</div><b>${esc(c.title)}</b></div></td>
          <td><span class="tag ${c.type === 'article' ? 'tag-purple' : 'tag-blue'}">${c.type === 'article' ? '图文' : '视频'}</span></td>
          <td>${SL.money(c.price_cents)}${c.member_free ? `<div class="small"><span class="tag tag-yellow">${esc((state.memberLevels.find((l) => l.rank === c.member_free_level) || {}).name || '会员')}免费学</span></div>` : ''}</td>
          <td>${c.valid_days > 0 ? c.valid_days + ' 天' : '永久'}</td>
          <td class="small">${c.type === 'article' ? '前 ' + c.trial_chapters + ' 章' : c.trial_seconds + ' 秒'}</td>
          <td>${c.chapters}</td>
          <td><span class="tag ${COURSE_STATUS[c.status][1]}">${COURSE_STATUS[c.status][0]}</span></td>
          <td>${c.sort}</td>
          <td><div class="actions-cell">
            <a class="btn btn-sm" href="#/courses/${c.id}/edit">编辑</a>
            <a class="btn btn-sm" href="#/courses/${c.id}/chapters">章节</a>
            ${c.status === 'on' ? `<button class="btn btn-sm" data-status="${c.id}" data-to="off">下架</button>` : `<button class="btn btn-sm btn-primary" data-status="${c.id}" data-to="on">上架</button>`}
            <a class="btn btn-sm" href="/course/${c.id}" target="_blank">预览</a></div></td></tr>`).join('') || emptyRow(10, '还没有课程，点击右上角「新建课程」')}
        </tbody></table></div></div>`;
    document.getElementById('course-search').onclick = () => { state.courseQ = document.getElementById('course-q').value.trim(); route(); };
    document.getElementById('course-q').onkeydown = (e) => { if (e.key === 'Enter') { state.courseQ = e.target.value.trim(); route(); } };
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/courses/${b.dataset.status}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'on' ? '已上架' : '已下架', 'ok'); route(); }
      catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
  }

  /* ====================================================================== 章节 */
  async function renderChapterForm(view, courseId, chapterId) {
    let course = state.courses.find((c) => String(c.id) === String(courseId));
    if (!course) { state.courses = (await SL.api('/api/admin/courses')).items; course = state.courses.find((c) => String(c.id) === String(courseId)); }
    if (!course) { view.innerHTML = '<div class="empty card"><h3>课程不存在</h3><a class="btn" href="#/courses">返回课程列表</a></div>'; return; }
    const data = await SL.api(`/api/admin/courses/${course.id}/chapters`);
    const ch = chapterId ? data.items.find((x) => String(x.id) === String(chapterId)) : null;
    if (chapterId && !ch) { view.innerHTML = '<div class="empty card"><h3>章节不存在</h3><a class="btn" href="#/courses/' + course.id + '/chapters">返回章节列表</a></div>'; return; }
    const isEdit = !!ch;
    const d = ch || { title: '', is_trial: false, content_md: '', video_key: '', duration_sec: 0, sort: 0 };
    const isVideo = course.type === 'video';
    const back = `#/courses/${course.id}/chapters`;
    const matInit = d.materials || [];
    const matRowHtml = (cat, item) => {
      item = item || {};
      if (cat === 'prompt') return `<div class="mat-row prompt" data-cat="prompt">
        <input class="input" name="mat_name" maxlength="200" placeholder="提示词标题" value="${esc(item.name || '')}">
        <button type="button" class="btn btn-sm link-danger" data-del-mat>删除</button>
        <textarea class="input" name="mat_content" style="min-height:70px" placeholder="提示词内容">${esc(item.content || '')}</textarea>
      </div>`;
      const ph = cat === 'tool' ? '工具名称' : '资料名称';
      return `<div class="mat-row" data-cat="${cat}">
        <input class="input" name="mat_name" maxlength="200" placeholder="${ph}" value="${esc(item.name || '')}">
        <input class="input" name="mat_intro" placeholder="简短介绍" value="${esc(item.intro || '')}">
        <input class="input" name="mat_url" placeholder="https://..." value="${esc(item.url || '')}">
        <button type="button" class="btn btn-sm link-danger" data-del-mat>删除</button>
      </div>`;
    };
    const matGroupsHtml = [
      ['tool', '🛠 工具', '+ 添加工具'],
      ['doc', '📚 学习资料', '+ 添加学习资料'],
      ['prompt', '💬 提示词', '+ 添加提示词'],
    ].map(([cat, label, btn]) => `<div class="mat-admin-group">
        <div class="row between" style="margin-bottom:8px"><b>${label}</b><button type="button" class="btn btn-sm" data-add-mat="${cat}">${btn}</button></div>
        <div class="mat-rows" id="mat-${cat}"></div>
      </div>`).join('');
    const m = renderFormPage(view, isEdit ? '编辑章节' : '新增章节', `${esc(course.title)} · ${isVideo ? '视频课程' : '图文课程'}`, back, `
      <div class="form-grid">
        <div class="field full"><label class="req">章节标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="200"></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort || 0}"></div>
        <div class="field"><label>试看</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="is_trial" ${d.is_trial ? 'checked' : ''}> 整章对未购用户开放</label></div>
        ${isVideo
          ? `<div class="field full"><label class="${isEdit ? '' : 'req'}">视频文件（仅 MP4）</label>
              <div class="upload-line"><input type="file" accept=".mp4,video/mp4" id="video-file"><span class="file-name" id="video-name">${d.video_key ? '已上传' + (d.duration_sec ? ' · ' + SL.fmtDur(d.duration_sec) : '') : '请选择 MP4（保存时自动解析时长）'}</span></div>
              <input type="hidden" name="video_key" value="${esc(d.video_key || '')}"></div>`
          : `<div class="field full"><label>章节正文（Markdown）</label><textarea class="input" name="content_md" style="min-height:280px">${esc(d.content_md || '')}</textarea></div>`}
        <div class="field full"><label>章节资料库</label>
          <div class="muted small" style="margin-bottom:8px">配置本章工具、学习资料和提示词；仅已购课程或有效会员可查看，试看/试读不展示。</div>
          ${matGroupsHtml}
        </div>
      </div>
      <div class="actions"><a class="btn" href="${back}">取消</a><button class="btn btn-pink" data-x="save">${isEdit ? '保存' : '创建章节'}</button></div>`);
    ['tool', 'doc', 'prompt'].forEach((cat) => {
      const wrap = m.querySelector(`#mat-${cat}`);
      wrap.addEventListener('click', (e) => { const b = e.target.closest('[data-del-mat]'); if (b) b.closest('.mat-row').remove(); });
    });
    m.querySelectorAll('[data-add-mat]').forEach((btn) => {
      btn.onclick = () => {
        const cat = btn.dataset.addMat;
        m.querySelector(`#mat-${cat}`).insertAdjacentHTML('beforeend', matRowHtml(cat, {}));
      };
    });
    matInit.forEach((item) => {
      const wrap = m.querySelector(`#mat-${item.category}`);
      if (wrap) wrap.insertAdjacentHTML('beforeend', matRowHtml(item.category, item));
    });
    if (isVideo) {
      const vf = m.querySelector('#video-file'), vn = m.querySelector('#video-name');
      vf.onchange = async () => {
        const f = vf.files[0]; if (!f) return;
        vn.textContent = '上传并解析中…（大文件请稍候）';
        try {
          const r = await upload('video', f);
          m.querySelector('[name="video_key"]').value = r.video_key;
          vn.textContent = `已上传 · 时长 ${SL.fmtDur(r.duration_sec)} · ${SL.fmtSize(r.size)}${r.faststart ? '' : ' · ⚠ moov 在尾部（可播放）'}`;
        } catch (e) { SL.toast(e.message, 'err'); vn.textContent = '上传失败'; }
      };
    }
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`);
      const title = g('title').value.trim();
      if (!title) return SL.toast('章节标题不能为空', 'err');
      const payload = { title, sort: parseInt(g('sort').value || '0', 10), is_trial: g('is_trial').checked };
      const materials = [];
      ['tool', 'doc', 'prompt'].forEach((cat) => {
        m.querySelectorAll(`#mat-${cat} .mat-row`).forEach((row) => {
          const val = (sel) => { const el = row.querySelector(sel); return el ? el.value : ''; };
          const name = val('[name="mat_name"]').trim();
          const intro = cat === 'prompt' ? '' : val('[name="mat_intro"]').trim();
          const url = cat === 'prompt' ? '' : val('[name="mat_url"]').trim();
          const content = cat === 'prompt' ? val('[name="mat_content"]') : '';
          if (cat === 'prompt' ? (!name && !content.trim()) : (!name && !intro && !url)) return;
          materials.push({ category: cat, name, intro, url, content });
        });
      });
      if (materials.some((x) => !x.name)) return SL.toast('请填写资料名称 / 提示词标题', 'err');
      if (materials.some((x) => x.category !== 'prompt' && x.url && !/^https?:\/\//i.test(x.url))) return SL.toast('链接需以 http:// 或 https:// 开头', 'err');
      payload.materials = materials;
      const videoKey = isVideo ? g('video_key').value : '';
      if (isVideo) { if (!videoKey) return SL.toast('请先上传视频文件', 'err'); payload.video_key = videoKey; }
      else payload.content_md = g('content_md').value;
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/chapters/${ch.id}`, { method: 'PATCH', body: payload });
        else await SL.api(`/api/admin/courses/${course.id}/chapters`, { method: 'POST', body: payload });
        SL.toast(isEdit ? '章节已保存' : '章节已创建', 'ok'); location.hash = back;
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderChapters(view, courseId) {
    let course = state.courses.find((c) => String(c.id) === String(courseId));
    if (!course) { state.courses = (await SL.api('/api/admin/courses')).items; course = state.courses.find((c) => String(c.id) === String(courseId)); }
    if (!course) { view.innerHTML = '<div class="empty card"><h3>课程不存在</h3><a class="btn" href="#/courses">返回课程列表</a></div>'; return; }
    const data = await SL.api(`/api/admin/courses/${course.id}/chapters`);
    const items = data.items;
    view.innerHTML = top(`${esc(course.title)} · 章节与视频`, `${course.type === 'article' ? '图文课程' : '视频课程'} · 共 ${items.length} 节 · ${COURSE_STATUS[course.status][0]}`,
      `<a class="btn" href="#/courses">← 返回课程列表</a><a class="btn btn-pink" href="#/courses/${course.id}/chapters/new">+ 新增章节</a>`) + `
      <div class="panel"><div class="panel-head"><h3>章节列表</h3><span class="muted small">↑ ↓ 调序后立即生效；删除为软删除（不影响已购用户的历史学习进度）</span></div>
        ${items.map((ch, i) => `<div class="chapter-row">
          <span class="muted mono" style="width:26px">${String(i + 1).padStart(2, '0')}</span>
          <span class="tag ${ch.type === 'video' ? 'tag-blue' : 'tag-purple'}">${ch.type === 'video' ? '视频' : '图文'}</span>
          <span class="t">${esc(ch.title)}</span>
          ${ch.is_trial ? '<span class="tag tag-green">整章试看</span>' : ''}
          <span class="muted small">${ch.type === 'video' ? (ch.duration_sec ? SL.fmtDur(ch.duration_sec) : '未上传视频') : ((ch.content_md || '').length + ' 字')}</span>
          <button class="btn btn-sm" data-up="${ch.id}" ${i === 0 ? 'disabled' : ''}>↑</button>
          <button class="btn btn-sm" data-down="${ch.id}" ${i === items.length - 1 ? 'disabled' : ''}>↓</button>
          <a class="btn btn-sm" href="#/courses/${course.id}/chapters/${ch.id}/edit">编辑</a>
          <button class="btn btn-sm link-danger" data-del="${ch.id}">删除</button>
        </div>`).join('') || '<div class="empty">还没有章节，点击右上角「新增章节」</div>'}
      </div>`;
    view.querySelectorAll('[data-del]').forEach((b) => b.onclick = async () => {
      const ch = items.find((x) => String(x.id) === b.dataset.del);
      if (!(await SL.confirm('删除章节', `确认删除《${esc(ch.title)}》？删除后学员端不再可见。`, '删除'))) return;
      try { await SL.api(`/api/admin/chapters/${ch.id}`, { method: 'DELETE' }); SL.toast('已删除', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
    const swap = async (a, b) => {
      const ids = items.map((x) => x.id);
      const i = ids.indexOf(a), j = ids.indexOf(b);
      [ids[i], ids[j]] = [ids[j], ids[i]];
      try { await SL.api(`/api/admin/courses/${course.id}/chapters/reorder`, { method: 'POST', body: { ids } }); route(); } catch (e) { SL.toast(e.message, 'err'); }
    };
    view.querySelectorAll('[data-up]').forEach((b) => b.onclick = () => {
      const i = items.findIndex((x) => String(x.id) === b.dataset.up); if (i > 0) swap(items[i].id, items[i - 1].id);
    });
    view.querySelectorAll('[data-down]').forEach((b) => b.onclick = () => {
      const i = items.findIndex((x) => String(x.id) === b.dataset.down); if (i < items.length - 1) swap(items[i].id, items[i + 1].id);
    });
  }

  /* ====================================================================== 资源 */
  async function renderResourceForm(view, resourceId) {
    if (!state.courses || !state.courses.length) state.courses = (await SL.api('/api/admin/courses')).items;
    const courses = state.courses;
    let r = null;
    if (resourceId) {
      const list = (await SL.api('/api/admin/resources')).items;
      r = list.find((x) => String(x.id) === String(resourceId));
      if (!r) { view.innerHTML = '<div class="empty card"><h3>资源不存在</h3><a class="btn" href="#/resources">返回资源列表</a></div>'; return; }
    }
    const isEdit = !!r;
    const d = r || { title: '', description: '', cover: '', price_beans: 0, course_id: null, status: 'draft', sort: 0, file_key: '', file_name: '', file_size: 0, file_ext: '' };
    const m = renderFormPage(view, isEdit ? '编辑资源' : '新建资源', isEdit ? `资源 #${r.id} · ${esc(r.title)}` : '填写资源信息、价格与关联课程', '#/resources', `
      <div class="form-grid">
        <div class="field full"><label class="req">资源标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="150"></div>
        <div class="field"><label>价格（效率豆）</label><input class="input" name="price_beans" type="number" min="0" value="${d.price_beans}"><span class="hint">0 = 免费资源</span></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['draft', 'on', 'off'].map((k) => opt(k, RES_STATUS[k][0], d.status)).join('')}</select></div>
        <div class="field"><label>关联课程（已购可免费下载）</label><select class="input" name="course_id"><option value="">不关联</option>${courses.map((c) => opt(c.id, c.title, d.course_id == null ? '' : d.course_id)).join('')}</select></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort}"></div>
        <div class="field full"><label>封面图（可选）</label>
          <div class="upload-line"><div class="thumb-sm" id="cover-prev">${d.cover ? `<img src="${esc(d.cover)}" alt="">` : '📦'}</div><input type="file" accept="image/*" id="cover-file"><span class="file-name" id="cover-name">${d.cover ? '已设置' : '不传则用默认样式'}</span><button class="btn btn-sm" type="button" id="cover-clear">清空</button></div>
          <input type="hidden" name="cover" value="${esc(d.cover || '')}"></div>
        ${isEdit
          ? `<div class="field full"><label>资源文件</label><div class="muted small">📎 ${esc(d.file_name || '-')}（${SL.fmtSize(d.file_size)}）· 文件不可替换；如需替换请新建资源并把旧资源下架</div></div>`
          : `<div class="field full"><label class="req">资源文件</label>
              <div class="upload-line"><input type="file" id="res-file"><span class="file-name" id="res-file-name">支持 zip / rar / 7z / pdf / docx / xlsx / md / txt / 图片等</span></div>
              <input type="hidden" name="file_key"><input type="hidden" name="file_name"><input type="hidden" name="file_size"><input type="hidden" name="file_ext"></div>`}
        <div class="field full"><label>资源描述（支持 Markdown）</label><textarea class="input" name="description" style="min-height:110px">${esc(d.description || '')}</textarea></div>
      </div>
      <div class="actions"><a class="btn" href="#/resources">取消</a><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建资源'}</button></div>`);
    bindImageUpload(m, { fileSel: '#cover-file', hiddenName: 'cover', previewSel: '#cover-prev', nameSel: '#cover-name' });
    m.querySelector('#cover-clear').onclick = () => { m.querySelector('[name="cover"]').value = ''; m.querySelector('#cover-prev').innerHTML = '📦'; m.querySelector('#cover-name').textContent = '已清空'; };
    if (!isEdit) {
      const rf = m.querySelector('#res-file'), rn = m.querySelector('#res-file-name');
      rf.onchange = async () => {
        const f = rf.files[0]; if (!f) return;
        rn.textContent = '上传中…';
        try {
          const up = await upload('resource', f);
          m.querySelector('[name="file_key"]').value = up.file_key;
          m.querySelector('[name="file_name"]').value = up.file_name;
          m.querySelector('[name="file_size"]').value = up.file_size;
          m.querySelector('[name="file_ext"]').value = up.file_ext;
          rn.textContent = `已上传：${up.file_name}（${SL.fmtSize(up.file_size)}）`;
        } catch (e) { SL.toast(e.message, 'err'); rn.textContent = '上传失败'; }
      };
    }
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      if (!g('title').trim()) return SL.toast('资源标题不能为空', 'err');
      const payload = {
        title: g('title').trim(), description: g('description'), cover: g('cover') || null,
        price_beans: parseInt(g('price_beans') || '0', 10), course_id: g('course_id') || null,
        status: g('status'), sort: parseInt(g('sort') || '0', 10),
      };
      if (!isEdit) {
        if (!g('file_key')) return SL.toast('请先上传资源文件', 'err');
        Object.assign(payload, { file_key: g('file_key'), file_name: g('file_name'), file_size: parseInt(g('file_size') || '0', 10), file_ext: g('file_ext') });
      }
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/resources/${r.id}`, { method: 'PATCH', body: payload });
        else await SL.api('/api/admin/resources', { method: 'POST', body: payload });
        SL.toast(isEdit ? '已保存' : '资源已创建', 'ok'); location.hash = '#/resources';
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderResources(view, parts = []) {
    if (parts[0] === 'new') return renderResourceForm(view, null);
    if (parts[0] && parts[1] === 'edit') return renderResourceForm(view, parts[0]);
    const [data, courses] = await Promise.all([SL.api('/api/admin/resources'), SL.api('/api/admin/courses')]);
    state.courses = courses.items;
    const items = data.items;
    view.innerHTML = top('资源管理', '资源用效率豆买断解锁；关联课程的资源，已购该课程的用户可免费下载', '<a class="btn btn-pink" href="#/resources/new">+ 新建资源</a>') + `
      <div class="panel"><div class="panel-head"><h3>资源列表</h3><span class="muted small">共 ${items.length} 份</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>资源</th><th>文件</th><th>价格</th><th>关联</th><th>下载</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${items.map((r) => `<tr>
        <td>${r.id}</td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm">${r.cover ? `<img src="${esc(r.cover)}" alt="">` : '📦'}</div><b>${esc(r.title)}</b></div></td>
        <td class="small"><span class="tag tag-orange">${esc((r.file_ext || 'FILE').toUpperCase())}</span> ${SL.fmtSize(r.file_size)}<div class="muted small">${esc(r.file_name || '')}</div></td>
        <td class="price ${r.price_beans > 0 ? 'beans' : 'free'}">${r.price_beans > 0 ? r.price_beans + ' 豆' : '免费'}</td>
        <td class="small">${r.course ? '🎬 ' + esc(r.course.title) : '<span class="muted">-</span>'}</td>
        <td>${r.download_count}</td>
        <td><span class="tag ${RES_STATUS[r.status][1]}">${RES_STATUS[r.status][0]}</span></td>
        <td><div class="actions-cell"><a class="btn btn-sm" href="#/resources/${r.id}/edit">编辑</a>
          ${r.status === 'on' ? `<button class="btn btn-sm" data-toggle="${r.id}" data-to="off">下架</button>` : `<button class="btn btn-sm btn-primary" data-toggle="${r.id}" data-to="on">上架</button>`}
          <a class="btn btn-sm" href="/resource/${r.id}" target="_blank">预览</a></div></td></tr>`).join('') || emptyRow(8, '还没有资源，点击右上角「新建资源」')}
      </tbody></table></div></div>`;
    view.querySelectorAll('[data-toggle]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/resources/${b.dataset.toggle}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'on' ? '已上架' : '已下架', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
  }

  /* ====================================================================== 技能包 */
  async function renderSkillForm(view, skillId) {
    let s = null;
    if (skillId) {
      const list = (await SL.api('/api/admin/skills')).items;
      s = list.find((x) => String(x.id) === String(skillId));
      if (!s) { view.innerHTML = '<div class="empty card"><h3>技能包不存在</h3><a class="btn" href="#/skills">返回技能包列表</a></div>'; return; }
    }
    const isEdit = !!s;
    const d = s || { name: '', slug: '', icon: '', cover: '', color: '#DCEBFF', summary: '', description_md: '', tags: [], version: '', source_url: '', price_beans: 0, file_key: '', file_name: '', file_size: 0, file_ext: '', featured: false, sort: 0, status: 'draft' };
    const m = renderFormPage(view, isEdit ? '编辑技能包' : '新建技能包', 'Agent 技能包：先上传 zip 技能包自动识别字段；免费 = 登录即可看全部并下载；付费 = 用效率豆一次解锁后看技能内容 + 下载附件。', '#/skills', `
      <div class="skill-upload-box" id="skill-upload-box">
        <div style="font-size:40px;line-height:1">📦</div>
        <h3 style="margin:8px 0 4px">上传技能包</h3>
        <p class="muted" style="margin:0 0 14px">上传 zip 技能包后，自动识别名称、slug、版本号、一句话介绍、SKILL.md 内容和主题色</p>
        <input type="file" id="skill-file" accept=".zip,.skill,.skl" style="display:none">
        <button type="button" class="btn btn-pink" id="skill-upload-btn">选择技能包上传</button>
        <div class="muted small" id="skill-file-name" style="margin-top:10px">${d.file_key ? '当前：' + esc(d.file_name || '') + '（' + SL.fmtSize(d.file_size) + '）' : '支持 zip 格式，内含 SKILL.md'}</div>
        <input type="hidden" name="file_key" value="${esc(d.file_key || '')}"><input type="hidden" name="file_name" value="${esc(d.file_name || '')}"><input type="hidden" name="file_size" value="${d.file_size || 0}"><input type="hidden" name="file_ext" value="${esc(d.file_ext || '')}">
      </div>
      <div class="row" id="skill-file-actions" style="margin-top:10px;gap:8px;flex-wrap:wrap;${isEdit && d.file_key ? '' : 'display:none'}">
        <button type="button" class="btn btn-sm" id="skill-upload-again">重新上传</button>
        <button type="button" class="btn btn-sm" id="skill-file-clear">移除技能包</button>
      </div>
      <div id="skill-fields" style="${isEdit ? '' : 'display:none'}">
      <div class="form-grid" style="margin-top:18px">
        <div class="field"><label class="req">名称</label><input class="input" name="name" value="${esc(d.name)}" maxlength="100"></div>
        <div class="field"><label class="req">slug（URL 标识）</label><input class="input" name="slug" value="${esc(d.slug)}" placeholder="如 excel-helper"><span class="hint">小写字母 / 数字 / 连字符，2~61 位，创建后前台地址为 /skill/slug</span></div>
        <div class="field"><label>版本号</label><input class="input" name="version" value="${esc(d.version || '')}" placeholder="如 1.0.0"></div>
        <div class="field"><label>价格（效率豆）</label><input class="input" name="price_beans" type="number" min="0" value="${d.price_beans}"><span class="hint">0 = 免费技能包</span></div>
        <div class="field"><label>主题色</label><div class="row"><input type="color" name="color" value="${esc(d.color || '#DCEBFF')}" style="width:46px;height:36px;border:1px solid var(--line);border-radius:8px;padding:2px"><span class="muted small">上传后自动匹配浅色，可手动调整</span></div></div>
        <div class="field"><label>标签（逗号分隔）</label><input class="input" name="tags" value="${esc((d.tags || []).join(', '))}" placeholder="如 办公, Excel, 数据处理"></div>
        <div class="field full"><label>一句话简介（卡片展示，≤120 字）</label><input class="input" name="summary" value="${esc(d.summary || '')}" maxlength="120"></div>
        <div class="field"><label>图标（可选，建议 1:1）</label><div class="upload-line"><div class="thumb-sm" id="icon-prev" style="border-radius:10px">${d.icon ? `<img src="${esc(d.icon)}" alt="">` : '🔌'}</div><input type="file" accept="image/*" id="icon-file"><button class="btn btn-sm" type="button" id="icon-clear">清空</button></div><input type="hidden" name="icon" value="${esc(d.icon || '')}"></div>
        <div class="field"><label>来源链接（可选）</label><input class="input" name="source_url" value="${esc(d.source_url || '')}" placeholder="https://..."></div>
        <div class="field full"><label>技能内容（自动读取 SKILL.md 正文，可编辑）</label><textarea class="input" name="description_md" style="min-height:220px" placeholder="上传技能包后自动填充 SKILL.md 内容">${esc(d.description_md || '')}</textarea></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort}"></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['draft', 'published'].map((k) => opt(k, SKILL_STATUS[k][0], d.status)).join('')}</select></div>
        <div class="field"><label>精选</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="featured" ${d.featured ? 'checked' : ''}> 首页优先展示</label></div>
      </div>
      <div class="actions"><a class="btn" href="#/skills">取消</a><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建技能包'}</button></div>
      </div>`);
    const iconFile = m.querySelector('#icon-file');
    iconFile.onchange = async () => {
      const f = iconFile.files[0]; if (!f) return;
      try { const r = await upload('image', f); m.querySelector('[name="icon"]').value = r.url; m.querySelector('#icon-prev').innerHTML = `<img src="${esc(r.url)}" alt="">`; } catch (e) { SL.toast(e.message, 'err'); }
    };
    m.querySelector('#icon-clear').onclick = () => { m.querySelector('[name="icon"]').value = ''; m.querySelector('#icon-prev').innerHTML = '🔌'; };
    const sf = m.querySelector('#skill-file'), sfn = m.querySelector('#skill-file-name');
    const uploadBox = m.querySelector('#skill-upload-box');
    const fieldsBox = m.querySelector('#skill-fields');
    const fileActions = m.querySelector('#skill-file-actions');
    const setField = (name, val) => { const el = m.querySelector(`[name="${name}"]`); if (el) el.value = val == null ? '' : val; };
    const saveBtn = m.querySelector('[data-x="save"]');
    m.querySelector('#skill-upload-btn').onclick = () => sf.click();
    m.querySelector('#skill-upload-again').onclick = () => sf.click();
    uploadBox.ondragover = (e) => { e.preventDefault(); uploadBox.classList.add('drag'); };
    uploadBox.ondragleave = () => uploadBox.classList.remove('drag');
    uploadBox.ondrop = (e) => {
      e.preventDefault(); uploadBox.classList.remove('drag');
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) handleSkillFile(f);
    };
    async function handleSkillFile(f) {
      sfn.textContent = '上传并识别中…';
      if (saveBtn) saveBtn.disabled = true;
      try {
        const r = await upload('skill', f);
        setField('file_key', r.file_key); setField('file_name', r.file_name); setField('file_size', r.file_size); setField('file_ext', r.file_ext);
        sfn.textContent = `已上传：${r.file_name}（${SL.fmtSize(r.file_size)}）`;
        fileActions.style.display = '';
        fieldsBox.style.display = '';
        if (r.detected) {
          const det = r.detected;
          setField('name', det.name); setField('slug', det.slug); setField('version', det.version);
          setField('summary', det.summary); setField('description_md', det.content); setField('color', det.color || '#DCEBFF');
          SL.toast('已识别技能包并自动填充', 'ok');
        } else {
          SL.toast(r.detect_error || '未识别到 SKILL.md，请手动填写信息', 'err');
        }
      } catch (e) { SL.toast(e.message, 'err'); sfn.textContent = '上传失败'; }
      sf.value = '';
      if (saveBtn) saveBtn.disabled = false;
    }
    sf.onchange = () => { const f = sf.files[0]; if (f) handleSkillFile(f); };
    m.querySelector('#skill-file-clear').onclick = () => {
      setField('file_key', ''); setField('file_name', ''); setField('file_size', '0'); setField('file_ext', '');
      setField('name', ''); setField('slug', ''); setField('version', ''); setField('summary', ''); setField('description_md', ''); setField('color', '#DCEBFF');
      sf.value = ''; sfn.textContent = '支持 zip 格式，内含 SKILL.md';
      fileActions.style.display = 'none';
      if (!isEdit) fieldsBox.style.display = 'none';
    };
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const payload = {
        name: g('name').trim(), slug: g('slug').trim().toLowerCase(), version: g('version').trim(),
        price_beans: parseInt(g('price_beans') || '0', 10), color: g('color'), tags: g('tags'), summary: g('summary').trim(),
        icon: g('icon') || null, source_url: g('source_url').trim() || null, description_md: g('description_md'),
        file_key: g('file_key') || null, file_name: g('file_name') || null, file_size: parseInt(g('file_size') || '0', 10),
        file_ext: g('file_ext') || null, sort: parseInt(g('sort') || '0', 10), status: g('status'), featured: m.querySelector('[name="featured"]').checked,
      };
      if (!payload.name) return SL.toast('技能包名称不能为空', 'err');
      if (!/^[a-z0-9][a-z0-9-]{1,60}$/.test(payload.slug)) return SL.toast('slug 只能是小写字母、数字和连字符（2~61 位）', 'err');
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/skills/${s.id}`, { method: 'PATCH', body: payload });
        else await SL.api('/api/admin/skills', { method: 'POST', body: payload });
        SL.toast(isEdit ? '已保存' : '技能包已创建', 'ok'); location.hash = '#/skills';
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderSkills(view, parts = []) {
    if (parts[0] === 'new') return renderSkillForm(view, null);
    if (parts[0] && parts[1] === 'edit') return renderSkillForm(view, parts[0]);
    const data = await SL.api('/api/admin/skills');
    state.skills = data.items;
    const items = data.items;
    view.innerHTML = top('Agent 技能包', '向前台会员展示技能包：免费或效率豆解锁，上传技能包可自动识别字段', '<a class="btn btn-pink" href="#/skills/new">+ 新建技能包</a>') + `
      <div class="panel"><div class="panel-head"><h3>技能包列表</h3><span class="muted small">共 ${items.length} 个</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>技能包</th><th>slug</th><th>价格</th><th>标签</th><th>浏览</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${items.map((s) => `<tr>
        <td>${s.id}</td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm" style="background:${esc(s.color || '#DCEBFF')}">${s.icon ? `<img src="${esc(s.icon)}" alt="">` : '🔌'}</div><div><b>${esc(s.name)}</b>${s.featured ? ' <span class="tag tag-pink">精选</span>' : ''}${s.file_key ? ' <span class="tag tag-gray">有附件</span>' : ''}<div class="muted small">${esc(s.summary || '')}</div></div></div></td>
        <td class="mono small">${esc(s.slug)}</td>
        <td>${s.price_beans > 0 ? `<span class="price beans">${s.price_beans} 豆</span>` : '<span class="price free">免费</span>'}</td>
        <td class="small">${(s.tags || []).map((t) => `<span class="tag tag-gray">${esc(t)}</span>`).join(' ') || '<span class="muted">-</span>'}</td>
        <td>${s.view_count}</td>
        <td><span class="tag ${SKILL_STATUS[s.status][1]}">${SKILL_STATUS[s.status][0]}</span></td>
        <td><div class="actions-cell"><a class="btn btn-sm" href="#/skills/${s.id}/edit">编辑</a>
          ${s.status === 'published' ? `<button class="btn btn-sm" data-status="${s.id}" data-to="draft">下架</button>` : `<button class="btn btn-sm btn-primary" data-status="${s.id}" data-to="published">发布</button>`}
          <a class="btn btn-sm" href="/skill/${encodeURIComponent(s.slug)}" target="_blank">预览</a></div></td></tr>`).join('') || emptyRow(8, '还没有技能包，点击右上角「新建技能包」')}
      </tbody></table></div></div>`;
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/skills/${b.dataset.status}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'published' ? '已发布' : '已下架', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
  }

  /* ====================================================================== 博客文章 */
  async function renderPostForm(view, postId) {
    let p = null;
    if (postId) {
      const list = (await SL.api('/api/admin/posts')).items || [];
      p = list.find((x) => String(x.id) === String(postId));
      if (!p) { view.innerHTML = '<div class="empty card"><h3>文章不存在</h3><a class="btn" href="#/posts">返回文章列表</a></div>'; return; }
    }
    const isEdit = !!p;
    const d = p || { title: '', slug: '', summary: '', content_md: '', cover: '', emoji: '📝', tags: [], author: 'ShortcutLearning', status: 'draft', featured: false };
    const m = renderFormPage(view, isEdit ? '编辑文章' : '新建文章', '博客文章：前台 /blog 列表与 /blog/slug 详情；支持 Markdown 正文（标题 / 列表 / 代码块 / 引用 / 链接 / 图片）。', '#/posts', `
      <div class="form-grid">
        <div class="field full"><label class="req">文章标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="150"></div>
        <div class="field"><label class="req">slug（URL 标识）</label><input class="input" name="slug" value="${esc(d.slug)}" placeholder="如 why-hotkeys-matter"><span class="hint">小写字母 / 数字 / 连字符，2~61 位；详情页 /blog/slug</span></div>
        <div class="field"><label>作者</label><input class="input" name="author" value="${esc(d.author || 'ShortcutLearning')}" maxlength="60"></div>
        <div class="field"><label>标签（逗号分隔）</label><input class="input" name="tags" value="${esc((d.tags || []).join(', '))}" placeholder="如 效率, 快捷键"></div>
        <div class="field"><label>Emoji 封面（未上传封面图时显示）</label><input class="input" name="emoji" value="${esc(d.emoji || '📝')}" maxlength="8"></div>
        <div class="field full"><label>摘要（列表卡片展示，≤300 字）</label><textarea class="input" name="summary" style="min-height:64px" maxlength="300">${esc(d.summary || '')}</textarea></div>
        <div class="field full"><label>封面图（可选，建议 16:9）</label><div class="upload-line"><div class="thumb-sm" id="post-cover-prev" style="width:120px;height:68px;border-radius:10px">${d.cover ? `<img src="${esc(d.cover)}" alt="">` : '🖼'}</div><input type="file" accept="image/*" id="post-cover-file"><button class="btn btn-sm" type="button" id="post-cover-clear">清空</button></div><input type="hidden" name="cover" value="${esc(d.cover || '')}"></div>
        <div class="field full"><label class="req">正文（Markdown）</label><textarea class="input" name="content_md" style="min-height:240px;font-family:Consolas,Menlo,monospace;font-size:13px" placeholder="## 小标题&#10;正文段落…&#10;- 列表项&#10;（代码块用三个反引号包裹）">${esc(d.content_md || '')}</textarea></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['draft', 'published'].map((k) => opt(k, POST_STATUS[k][0], d.status)).join('')}</select><span class="hint">首次发布时自动记录发布时间</span></div>
        <div class="field"><label>精选</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="featured" ${d.featured ? 'checked' : ''}> 列表置顶并显示「精选」</label></div>
      </div>
      <div class="actions"><a class="btn" href="#/posts">取消</a><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建文章'}</button></div>`);
    const coverFile = m.querySelector('#post-cover-file');
    coverFile.onchange = async () => {
      const f = coverFile.files[0]; if (!f) return;
      try { const r = await upload('image', f); m.querySelector('[name="cover"]').value = r.url; m.querySelector('#post-cover-prev').innerHTML = `<img src="${esc(r.url)}" alt="">`; } catch (e) { SL.toast(e.message, 'err'); }
    };
    m.querySelector('#post-cover-clear').onclick = () => { m.querySelector('[name="cover"]').value = ''; m.querySelector('#post-cover-prev').innerHTML = '🖼'; };
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const payload = {
        title: g('title').trim(), slug: g('slug').trim().toLowerCase(), summary: g('summary').trim(), content_md: g('content_md'),
        cover: g('cover') || null, emoji: g('emoji').trim() || '📝', tags: g('tags'), author: g('author').trim() || 'ShortcutLearning',
        status: g('status'), featured: m.querySelector('[name="featured"]').checked,
      };
      if (!payload.title) return SL.toast('文章标题不能为空', 'err');
      if (!/^[a-z0-9][a-z0-9-]{1,60}$/.test(payload.slug)) return SL.toast('slug 只能是小写字母、数字和连字符（2~61 位）', 'err');
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/posts/${p.id}`, { method: 'PATCH', body: payload });
        else await SL.api('/api/admin/posts', { method: 'POST', body: payload });
        SL.toast(isEdit ? '已保存' : '文章已创建', 'ok'); location.hash = '#/posts';
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderPosts(view, parts = []) {
    if (parts[0] === 'new') return renderPostForm(view, null);
    if (parts[0] && parts[1] === 'edit') return renderPostForm(view, parts[0]);
    const data = await SL.api('/api/admin/posts');
    const items = data.items || [];
    view.innerHTML = top('博客文章', '前台 /blog 博客板块：Markdown 正文、封面、标签、精选；草稿仅后台可见', '<a class="btn btn-pink" href="#/posts/new">+ 新建文章</a>') + `
      <div class="panel"><div class="panel-head"><h3>文章列表</h3><span class="muted small">共 ${items.length} 篇 · 已发布 ${items.filter((x) => x.status === 'published').length} 篇</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>文章</th><th>slug</th><th>标签</th><th>发布</th><th>浏览</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${items.map((p) => `<tr>
        <td>${p.id}</td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm" style="width:64px;height:44px">${p.cover ? `<img src="${esc(p.cover)}" alt="">` : esc(p.emoji || '📝')}</div><div><b>${esc(p.title)}</b>${p.featured ? ' <span class="tag tag-pink">精选</span>' : ''}<div class="muted small">${esc((p.summary || '').slice(0, 48))}</div></div></div></td>
        <td class="mono small">${esc(p.slug)}</td>
        <td class="small">${(p.tags || []).map((t) => `<span class="tag tag-gray">${esc(t)}</span>`).join(' ') || '<span class="muted">-</span>'}</td>
        <td class="small">${p.published_at ? SL.dateOnly(p.published_at) : '<span class="muted">未发布</span>'}</td>
        <td>${p.view_count}</td>
        <td><span class="tag ${POST_STATUS[p.status][1]}">${POST_STATUS[p.status][0]}</span></td>
        <td><div class="actions-cell"><a class="btn btn-sm" href="#/posts/${p.id}/edit">编辑</a>
          ${p.status === 'published' ? `<button class="btn btn-sm" data-status="${p.id}" data-to="draft">撤回</button><a class="btn btn-sm" href="/blog/${encodeURIComponent(p.slug)}" target="_blank">查看</a>` : `<button class="btn btn-sm btn-primary" data-status="${p.id}" data-to="published">发布</button>`}
          <button class="btn btn-sm link-danger" data-del="${p.id}">删除</button></div></td></tr>`).join('') || emptyRow(8, '还没有文章，点击右上角「新建文章」')}
      </tbody></table></div></div>
      <div class="notice">前台入口：<a href="/blog" target="_blank" style="text-decoration:underline">/blog</a>　·　顶部导航「博客」　·　关于页底部也会展示最新 3 篇。</div>`;
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/posts/${b.dataset.status}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'published' ? '已发布' : '已撤回为草稿', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
    view.querySelectorAll('[data-del]').forEach((b) => b.onclick = async () => {
      const p = items.find((x) => String(x.id) === b.dataset.del);
      const ok = await SL.confirm('删除文章', `确定删除「${esc(p.title)}」？删除后前台博客将不再展示，此操作不可恢复。`, '删除');
      if (!ok) return;
      try { await SL.api(`/api/admin/posts/${p.id}`, { method: 'DELETE' }); SL.toast('已删除', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
  }

  /* ====================================================================== 项目生态 */
  async function renderProjectForm(view, projectId) {
    let p = null;
    if (projectId) {
      const list = (await SL.api('/api/admin/projects')).items || [];
      p = list.find((x) => String(x.id) === String(projectId));
      if (!p) { view.innerHTML = '<div class="empty card"><h3>项目不存在</h3><a class="btn" href="#/projects">返回项目列表</a></div>'; return; }
    }
    const isEdit = !!p;
    const d = p || { name: '', tagline: '', description: '', url: '', icon: '', emoji: '🚀', color: '#DCEBFF', category: '', tags: [], status: 'published', sort: 0 };
    const m = renderFormPage(view, isEdit ? '编辑项目' : '新建项目', 'ShortcutSSO 生态中已上线的项目：前台「项目」页以卡片展示，点击卡片直接打开项目链接。', '#/projects', `
      <div class="form-grid">
        <div class="field"><label class="req">项目名称</label><input class="input" name="name" value="${esc(d.name)}" maxlength="100" placeholder="如 ShortcutSSO"></div>
        <div class="field"><label class="req">项目链接</label><input class="input" name="url" value="${esc(d.url)}" maxlength="512" placeholder="https://..."></div>
        <div class="field full"><label>一句话标语（卡片展示，≤160 字）</label><input class="input" name="tagline" value="${esc(d.tagline || '')}" maxlength="160" placeholder="如：一次登录，接入生态内所有应用"></div>
        <div class="field"><label>分类（可选）</label><input class="input" name="category" value="${esc(d.category || '')}" maxlength="32" placeholder="如 账号与安全 / 知识付费"></div>
        <div class="field"><label>标签（逗号分隔）</label><input class="input" name="tags" value="${esc((d.tags || []).join(', '))}" placeholder="如 OIDC, 统一登录"></div>
        <div class="field"><label>Emoji 图标（未上传图片时显示）</label><input class="input" name="emoji" value="${esc(d.emoji || '🚀')}" maxlength="8" placeholder="🚀"></div>
        <div class="field"><label>主题色（图标底色）</label><div class="row"><input type="color" name="color" value="${esc(d.color || '#DCEBFF')}" style="width:46px;height:36px;border:1px solid var(--line);border-radius:8px;padding:2px"><span class="muted small">卡片图标背景</span></div></div>
        <div class="field full"><label>项目图标 / Logo（可选，建议 1:1）</label><div class="upload-line"><div class="thumb-sm" id="pj-icon-prev" style="border-radius:10px">${d.icon ? `<img src="${esc(d.icon)}" alt="">` : '🧭'}</div><input type="file" accept="image/*" id="pj-icon-file"><button class="btn btn-sm" type="button" id="pj-icon-clear">清空</button></div><input type="hidden" name="icon" value="${esc(d.icon || '')}"></div>
        <div class="field full"><label>项目简介（可选，仅后台记录 / 后续扩展展示）</label><textarea class="input" name="description" style="min-height:84px" placeholder="这个项目是什么、和 ShortcutSSO 的关系">${esc(d.description || '')}</textarea></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort}"></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['published', 'hidden'].map((k) => opt(k, PROJECT_STATUS[k][0], d.status)).join('')}</select></div>
      </div>
      <div class="actions"><a class="btn" href="#/projects">取消</a><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建项目'}</button></div>`);
    const iconFile = m.querySelector('#pj-icon-file');
    iconFile.onchange = async () => {
      const f = iconFile.files[0]; if (!f) return;
      try { const r = await upload('image', f); m.querySelector('[name="icon"]').value = r.url; m.querySelector('#pj-icon-prev').innerHTML = `<img src="${esc(r.url)}" alt="">`; } catch (e) { SL.toast(e.message, 'err'); }
    };
    m.querySelector('#pj-icon-clear').onclick = () => { m.querySelector('[name="icon"]').value = ''; m.querySelector('#pj-icon-prev').innerHTML = '🧭'; };
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const payload = {
        name: g('name').trim(), url: g('url').trim(), tagline: g('tagline').trim(), category: g('category').trim(),
        tags: g('tags'), emoji: g('emoji').trim() || '🚀', color: g('color'), icon: g('icon') || null,
        description: g('description'), sort: parseInt(g('sort') || '0', 10), status: g('status'),
      };
      if (!payload.name) return SL.toast('项目名称不能为空', 'err');
      if (!/^https?:\/\/\S+$/.test(payload.url)) return SL.toast('项目链接必须以 http:// 或 https:// 开头', 'err');
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/projects/${p.id}`, { method: 'PATCH', body: payload });
        else await SL.api('/api/admin/projects', { method: 'POST', body: payload });
        SL.toast(isEdit ? '已保存' : '项目已创建', 'ok'); location.hash = '#/projects';
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderProjects(view, parts = []) {
    if (parts[0] === 'new') return renderProjectForm(view, null);
    if (parts[0] && parts[1] === 'edit') return renderProjectForm(view, parts[0]);
    const data = await SL.api('/api/admin/projects');
    const items = data.items || [];
    view.innerHTML = top('项目生态', 'ShortcutSSO 生态中已上线的项目：前台「项目」页卡片展示，点击直达项目链接', '<a class="btn btn-pink" href="#/projects/new">+ 新建项目</a>') + `
      <div class="panel"><div class="panel-head"><h3>项目列表</h3><span class="muted small">共 ${items.length} 个 · 已上线 ${items.filter((x) => x.status === 'published').length} 个</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>项目</th><th>链接</th><th>分类 / 标签</th><th>排序</th><th>点击</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${items.map((p) => `<tr>
        <td>${p.id}</td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm" style="width:44px;background:${esc(p.color || '#DCEBFF')}">${p.icon ? `<img src="${esc(p.icon)}" alt="">` : esc(p.emoji || '🚀')}</div><div><b>${esc(p.name)}</b><div class="muted small">${esc(p.tagline || '')}</div></div></div></td>
        <td class="small"><a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:underline;word-break:break-all">${esc(p.url)}</a></td>
        <td class="small">${p.category ? `<span class="tag tag-blue">${esc(p.category)}</span> ` : ''}${(p.tags || []).map((t) => `<span class="tag tag-gray">${esc(t)}</span>`).join(' ') || '<span class="muted">-</span>'}</td>
        <td>${p.sort}</td>
        <td>${p.click_count}</td>
        <td><span class="tag ${PROJECT_STATUS[p.status][1]}">${PROJECT_STATUS[p.status][0]}</span></td>
        <td><div class="actions-cell"><a class="btn btn-sm" href="#/projects/${p.id}/edit">编辑</a>
          ${p.status === 'published' ? `<button class="btn btn-sm" data-status="${p.id}" data-to="hidden">下线</button>` : `<button class="btn btn-sm btn-primary" data-status="${p.id}" data-to="published">上线</button>`}
          <button class="btn btn-sm link-danger" data-del="${p.id}">删除</button></div></td></tr>`).join('') || emptyRow(8, '还没有项目，点击右上角「新建项目」')}
      </tbody></table></div></div>
      <div class="notice">前台入口：<a href="/projects" target="_blank" style="text-decoration:underline">/projects</a>　·　顶部导航「项目」　·　数据保存在 ShortcutLearning 本地 <code class="mono">projects</code> 表，不依赖 ShortcutSSO 登录态；后续 ShortcutSSO 开放公开应用列表接口时可一键同步。</div>`;
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/projects/${b.dataset.status}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'published' ? '已上线' : '已下线', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
    view.querySelectorAll('[data-del]').forEach((b) => b.onclick = async () => {
      const p = items.find((x) => String(x.id) === b.dataset.del);
      const ok = await SL.confirm('删除项目', `确定删除「${esc(p.name)}」？删除后前台「项目」页将不再展示，此操作不可恢复。`, '删除');
      if (!ok) return;
      try { await SL.api(`/api/admin/projects/${p.id}`, { method: 'DELETE' }); SL.toast('已删除', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
  }

  /* ====================================================================== 效率豆 */
  async function renderBeans(view) {
    const f = state.beansQ || (state.beansQ = { user_id: '', biz_type: '', offset: 0 });
    const [bs, ledger] = await Promise.all([
      SL.api('/api/admin/beans/settings'),
      SL.api(`/api/admin/beans/ledger?limit=${PAGE_SIZE}&offset=${f.offset}` + (f.user_id ? `&user_id=${encodeURIComponent(f.user_id)}` : '') + (f.biz_type ? `&biz_type=${encodeURIComponent(f.biz_type)}` : '')),
    ]);
    view.innerHTML = top('效率豆', '账本模式：每次变动写一条流水（幂等键 user_id + 业务类型 + 业务 ID），余额与流水可随时对账',
      '<button class="btn" id="beans-recon">对账检查</button>') + `
      <div class="grid grid-2" style="align-items:start">
        <div class="panel"><div class="panel-head"><h3>发放规则</h3></div>
          <div class="form-grid">
            <div class="field"><label>注册赠送（豆）</label><input class="input" id="bs-register" type="number" min="0" value="${bs.register_bonus_beans}"><span class="hint">新用户首次登录自动发放</span></div>
            <div class="field"><label>每日签到（豆）</label><input class="input" id="bs-checkin" type="number" min="0" value="${bs.checkin_bonus_beans}"><span class="hint">按北京时间自然日，一天一次</span></div>
            <div class="field full"><label>连续签到阶梯加成</label><label class="switch"><input type="checkbox" id="bs-streak" ${bs.checkin_streak_enabled ? 'checked' : ''}> 开启连签加成</label>
              <span class="hint">阶梯配置（服务端环境变量 SL_CHECKIN_STREAK_STEPS）：${esc(JSON.stringify(bs.checkin_steps))}</span></div>
          </div>
          <div class="row" style="margin-top:14px"><button class="btn btn-pink" id="bs-save">保存规则</button></div>
          <div class="muted small" style="margin-top:10px">效率豆仅通过注册 / 签到 / 管理员调账发放，不可充值、提现、转赠，不抵扣课程价格。</div>
        </div>
        <div class="panel"><div class="panel-head"><h3>手动调账</h3></div>
          <div class="form-grid">
            <div class="field"><label class="req">用户 ID</label><input class="input" id="adj-uid" type="number" min="1" placeholder="在「用户管理」可查 ID"></div>
            <div class="field"><label class="req">变动数量</label><input class="input" id="adj-delta" type="number" placeholder="正数=加豆，负数=扣豆"></div>
            <div class="field full"><label class="req">备注（必填，写入流水）</label><input class="input" id="adj-remark" maxlength="200" placeholder="如：活动奖励 / 客诉补偿"></div>
          </div>
          <div class="row" style="margin-top:14px"><button class="btn btn-pink" id="adj-save">提交调账</button></div>
        </div>
      </div>
      <div class="panel"><div class="panel-head"><h3>效率豆流水</h3>
        <div class="row"><input class="input" id="lg-uid" type="number" min="1" placeholder="用户 ID" value="${esc(f.user_id)}" style="max-width:120px;padding:7px 10px">
          <select class="input" id="lg-type" style="max-width:140px;padding:7px 10px"><option value="">全部类型</option>${Object.keys(BIZ).map((k) => opt(k, BIZ[k], f.biz_type)).join('')}</select>
          <button class="btn btn-sm" id="lg-search">查询</button></div></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>时间</th><th>用户</th><th>类型</th><th>变动</th><th>变动后余额</th><th>业务 ID</th><th>备注</th></tr></thead><tbody>
        ${ledger.items.map((x) => `<tr><td class="small">${SL.fmtTime(x.created_at)}</td><td>${esc(x.user)} <span class="muted small">#${x.user_id}</span></td>
          <td>${BIZ[x.biz_type] || esc(x.biz_type)}</td><td class="${x.delta >= 0 ? 'beans-plus' : 'beans-minus'}"><b>${x.delta >= 0 ? '+' : ''}${x.delta}</b></td><td>${x.balance_after}</td>
          <td class="mono small">${esc(x.biz_id || '-')}</td><td class="muted small">${esc(x.remark || '')}</td></tr>`).join('') || emptyRow(7, '暂无流水')}
        </tbody></table></div>
        <div class="pager"><span>共 ${ledger.total} 条 · 第 ${Math.floor(f.offset / PAGE_SIZE) + 1} 页</span>
          <button class="btn btn-sm" id="lg-prev" ${f.offset <= 0 ? 'disabled' : ''}>上一页</button><button class="btn btn-sm" id="lg-next" ${f.offset + PAGE_SIZE >= ledger.total ? 'disabled' : ''}>下一页</button></div>
      </div>`;
    document.getElementById('bs-save').onclick = async (e) => {
      e.target.disabled = true;
      try {
        await SL.api('/api/admin/beans/settings', { method: 'PUT', body: { register_bonus_beans: parseInt(document.getElementById('bs-register').value || '0', 10), checkin_bonus_beans: parseInt(document.getElementById('bs-checkin').value || '0', 10), checkin_streak_enabled: document.getElementById('bs-streak').checked } });
        SL.toast('规则已保存', 'ok');
      } catch (err) { SL.toast(err.message, 'err'); }
      e.target.disabled = false;
    };
    document.getElementById('adj-save').onclick = async (e) => {
      const uid = document.getElementById('adj-uid').value, delta = document.getElementById('adj-delta').value, remark = document.getElementById('adj-remark').value.trim();
      if (!uid || !delta) return SL.toast('请填写用户 ID 与变动数量', 'err');
      if (!remark) return SL.toast('手动调账必须填写备注', 'err');
      if (!(await SL.confirm('确认调账', `给用户 #${esc(uid)} ${Number(delta) >= 0 ? '增加' : '扣减'} <b>${Math.abs(Number(delta))}</b> 效率豆？`, '确认调账'))) return;
      e.target.disabled = true;
      try { const r = await SL.api('/api/admin/beans/adjust', { method: 'POST', body: { user_id: Number(uid), delta: Number(delta), remark } }); SL.toast(`调账成功，该用户余额 ${r.balance} 豆`, 'ok'); route(); }
      catch (err) { SL.toast(err.message, 'err'); e.target.disabled = false; }
    };
    document.getElementById('beans-recon').onclick = async () => {
      try { const r = await SL.api('/api/admin/beans/reconcile'); SL.toast(r.ok ? '对账通过：所有用户余额与流水一致' : `发现 ${r.mismatches.length} 条不一致`, r.ok ? 'ok' : 'err'); if (!r.ok) SL.modal(`<h3>不一致明细</h3><pre class="mono small" style="white-space:pre-wrap">${esc(JSON.stringify(r.mismatches, null, 2))}</pre><div class="actions"><button class="btn" onclick="this.closest('.modal-mask').remove()">关闭</button></div>`); } catch (err) { SL.toast(err.message, 'err'); }
    };
    document.getElementById('lg-search').onclick = () => { state.beansQ = { user_id: document.getElementById('lg-uid').value.trim(), biz_type: document.getElementById('lg-type').value, offset: 0 }; route(); };
    document.getElementById('lg-prev').onclick = () => { f.offset = Math.max(0, f.offset - PAGE_SIZE); route(); };
    document.getElementById('lg-next').onclick = () => { f.offset += PAGE_SIZE; route(); };
  }

  /* ====================================================================== 订单 */
  function voucherUrl(key) {
    if (!key) return '';
    if (key.startsWith('public/images/')) return '/api/media/image/' + key.slice('public/images/'.length);
    return '';
  }
  function periodText(pt) { return PERIOD_LABEL[pt] || pt || ''; }

  async function renderManualGrant(view, preset = {}) {
    const [usersRes, coursesRes, levelsRes] = await Promise.all([
      SL.api('/api/admin/users?limit=200&offset=0'),
      SL.api('/api/admin/courses?q='),
      SL.api('/api/admin/member/levels'),
    ]);
    const users = usersRes.items || [], courses = coursesRes.items || [];
    const levels = (levelsRes.items || []).filter((l) => l.status === 'on');
    const userSelHtml = users.map((u) => `<option value="${u.id}" ${Number(preset.user_id) === u.id ? 'selected' : ''}>#${u.id} ${esc(u.nickname || '-')} ${esc(u.phone || '')}</option>`).join('');
    const back = preset.lock_user ? `#/users/${preset.user_id}` : '#/orders';
    const m = renderFormPage(view, '人工开通（线下转账）', '写入一条来源为「线下人工」的已支付订单并立即开通权限；会员按等级规则开通/顺延，课程按课程有效期开通。不会调用微信支付接口。', back, `
      <div class="form-grid">
        <div class="field full"><label class="req">学员</label>
          <select class="input" name="user_id" ${preset.lock_user ? 'disabled' : ''}><option value="">选择学员</option>${userSelHtml}</select>
          ${preset.lock_user ? `<input type="hidden" name="user_id_manual" value="${preset.user_id}"><div class="hint">已指定用户 #${preset.user_id}</div>` : '<input class="input" name="user_id_manual" placeholder="或直接填写用户 ID（如不在列表中）" style="margin-top:6px">'}</div>
        <div class="field"><label class="req">开通类型</label><select class="input" name="order_type" ${preset.lock_user ? 'disabled' : ''}>${opt('course', '课程', preset.order_type || 'course')}${opt('member', '会员', preset.order_type || 'course')}</select></div>
        <div class="field" data-for="course"><label>课程</label><select class="input" name="course_id"><option value="">选择课程</option>${courses.map((c) => `<option value="${c.id}">${esc(c.title)}（${SL.money(c.price_cents)}）</option>`).join('')}</select></div>
        <div class="field hidden" data-for="member"><label>会员等级</label><select class="input" name="level_id"><option value="">选择等级</option>${levels.map((l) => `<option value="${l.id}">${esc(l.name)}（${SL.money(l.price_cents)} · ${periodText(l.period_type)}）</option>`).join('')}</select></div>
        <div class="field"><label>实收金额（元）</label><input class="input" name="amount_yuan" type="number" min="0" step="0.01" placeholder="留空按标价"><span class="hint">填 0 表示赠送/免费开通</span></div>
        <div class="field"><label>支付时间（可选）</label><input class="input" name="paid_at" type="datetime-local"><span class="hint">留空按当前时间</span></div>
        <div class="field full"><label class="req">备注 / 凭证说明</label><input class="input" name="remark" placeholder="如：微信转账 · 尾号 1234" maxlength="200"></div>
        <div class="field full"><label>转账凭证截图（可选）</label>
          <div class="upload-line"><input type="file" accept="image/png,image/jpeg,image/webp,image/gif" id="mg-voucher"><span class="file-name" id="mg-voucher-name">未上传</span></div></div>
      </div>
      <div class="actions"><a class="btn" href="${back}">取消</a><button class="btn btn-pink" data-x="save">确认开通</button></div>`);
    const typeSel = m.querySelector('[name="order_type"]');
    const syncType = () => m.querySelectorAll('[data-for]').forEach((el) => el.classList.toggle('hidden', el.dataset.for !== typeSel.value));
    typeSel.onchange = syncType; syncType();
    const hiddenUid = m.querySelector('input[name="user_id_manual"]');
    if (hiddenUid) hiddenUid.value = preset.user_id || '';
    let voucherKey = null;
    m.querySelector('#mg-voucher').onchange = async (ev) => {
      const file = ev.target.files[0]; if (!file) return;
      const nameEl = m.querySelector('#mg-voucher-name'); nameEl.textContent = '上传中…';
      try { const r = await upload('image', file); voucherKey = r.key; nameEl.textContent = `已上传（${SL.fmtSize(r.size)}）`; }
      catch (e) { SL.toast(e.message, 'err'); nameEl.textContent = '上传失败'; }
    };
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const uid = preset.lock_user ? preset.user_id : (g('user_id') || g('user_id_manual'));
      if (!uid) return SL.toast('请选择或填写学员 ID', 'err');
      const orderType = preset.lock_user ? (preset.order_type || 'member') : typeSel.value;
      const remark = g('remark').trim();
      if (!remark) return SL.toast('请填写备注 / 凭证说明', 'err');
      const body = { user_id: Number(uid), order_type: orderType, remark, voucher_key: voucherKey || undefined };
      if (orderType === 'course') {
        if (!g('course_id')) return SL.toast('请选择课程', 'err');
        body.course_id = Number(g('course_id'));
      } else {
        if (!g('level_id')) return SL.toast('请选择会员等级', 'err');
        body.level_id = Number(g('level_id'));
      }
      const amt = g('amount_yuan');
      if (amt !== '') {
        const y = parseFloat(amt);
        if (isNaN(y) || y < 0) return SL.toast('金额不合法', 'err');
        body.amount_cents = Math.round(y * 100);
      }
      if (g('paid_at')) body.paid_at = new Date(g('paid_at')).toISOString();
      ev.target.disabled = true;
      try {
        await SL.api('/api/admin/orders/manual', { method: 'POST', body });
        SL.toast('人工开通成功', 'ok'); location.hash = back;
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderOrders(view, parts = []) {
    if (parts[0] === 'manual') return renderManualGrant(view, parts[1] ? { user_id: parts[1], order_type: 'member', lock_user: true } : {});
    const f = state.ordersQ || (state.ordersQ = { status: '', source: '', order_type: '', q: '', offset: 0 });
    const params = new URLSearchParams({ limit: PAGE_SIZE, offset: f.offset });
    if (f.status !== '') params.set('status', f.status);
    if (f.source) params.set('source', f.source);
    if (f.order_type) params.set('order_type', f.order_type);
    if (f.q) params.set('q', f.q);
    const data = await SL.api('/api/admin/orders?' + params);
    view.innerHTML = top('订单管理', '已支付订单不可删除，只能退款标记；会员订单退款会同时撤销该订单对应的会员记录', '<a class="btn btn-pink" href="#/orders/manual">+ 人工开通（线下）</a>') + `
      <div class="panel"><div class="panel-head">
        <div class="row" style="flex-wrap:wrap"><select class="input" id="od-status" style="max-width:130px;padding:7px 10px"><option value="">全部状态</option>${Object.keys(ORDER_STATUS).map((k) => opt(k, ORDER_STATUS[k][0], f.status)).join('')}</select>
          <select class="input" id="od-type" style="max-width:120px;padding:7px 10px"><option value="">全部类型</option>${Object.keys(ORDER_TYPE).map((k) => opt(k, ORDER_TYPE[k][0], f.order_type)).join('')}</select>
          <select class="input" id="od-source" style="max-width:130px;padding:7px 10px"><option value="">全部来源</option>${Object.keys(ORDER_SOURCE).map((k) => opt(k, ORDER_SOURCE[k][0], f.source)).join('')}</select>
          <input class="input" id="od-q" placeholder="订单号 / 昵称 / 手机" value="${esc(f.q)}" style="max-width:200px;padding:7px 10px"><button class="btn btn-sm" id="od-search">查询</button></div>
        <span class="muted small">共 ${data.total} 笔</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>订单号</th><th>用户</th><th>类型</th><th>商品</th><th>金额</th><th>来源</th><th>状态</th><th>下单时间</th><th>支付时间</th><th>操作</th></tr></thead><tbody>
        ${data.items.map((o) => {
          const st = ORDER_STATUS[o.status] || ['未知', 'tag-gray'];
          const tp = ORDER_TYPE[o.order_type || 'course'] || ['未知', 'tag-gray'];
          const src = ORDER_SOURCE[o.source || 'online'] || [o.source || '-', 'tag-gray'];
          const isMember = o.order_type === 'member';
          const isCamp = o.order_type === 'camp';
          const item = isMember ? esc(o.level || ('等级#' + o.level_id)) : isCamp ? esc(o.camp || ('行动营#' + o.camp_id)) : esc(o.course || ('#' + o.course_id));
          const vurl = voucherUrl(o.voucher_key);
          let ops = '<span class="muted small">-</span>';
          if (o.status === 0) ops = `<button class="btn btn-sm" data-close="${esc(o.order_no)}">手动关闭</button>`;
          else if (o.status === 1) ops = `<button class="btn btn-sm link-danger" data-refund="${esc(o.order_no)}" data-member="${isMember ? '1' : ''}">退款标记</button>`;
          const extra = (o.operator || o.remark || o.voucher_key)
            ? `<div class="muted small" style="margin-top:4px">${o.operator ? '操作人：' + esc(o.operator) + ' ' : ''}${o.remark ? esc(o.remark) : ''}${vurl ? ` <a href="${vurl}" target="_blank" rel="noopener">查看凭证 ↗</a>` : ''}</div>` : '';
          return `<tr><td class="mono small">${esc(o.order_no)}</td><td>${esc(o.user || ('#' + o.user_id))}<div class="muted small">${esc(o.phone || '')}</div></td>
            <td><span class="tag ${tp[1]}">${tp[0]}</span></td><td>${item}${isMember ? `<div class="muted small">${periodText(o.period_type)}</div>` : ''}${extra}</td>
            <td><b>${SL.money(o.amount_cents)}</b></td><td><span class="tag ${src[1]}">${src[0]}</span></td><td><span class="tag ${st[1]}">${st[0]}</span></td>
            <td class="small">${SL.fmtTime(o.created_at)}</td><td class="small">${o.paid_at ? SL.fmtTime(o.paid_at) : '-'}</td><td>${ops}</td></tr>`; }).join('') || emptyRow(10, '没有符合条件的订单')}
        </tbody></table></div>
        <div class="pager"><span>第 ${Math.floor(f.offset / PAGE_SIZE) + 1} 页</span><button class="btn btn-sm" id="od-prev" ${f.offset <= 0 ? 'disabled' : ''}>上一页</button><button class="btn btn-sm" id="od-next" ${f.offset + PAGE_SIZE >= data.total ? 'disabled' : ''}>下一页</button></div>
      </div>`;
    const readFilters = (offset = 0) => ({
      status: document.getElementById('od-status').value, source: document.getElementById('od-source').value,
      order_type: document.getElementById('od-type').value, q: document.getElementById('od-q').value.trim(), offset,
    });
    document.getElementById('od-search').onclick = () => { state.ordersQ = readFilters(0); route(); };
    document.getElementById('od-q').onkeydown = (e) => { if (e.key === 'Enter') { state.ordersQ = readFilters(0); route(); } };
    document.getElementById('od-prev').onclick = () => { state.ordersQ = readFilters(Math.max(0, f.offset - PAGE_SIZE)); route(); };
    document.getElementById('od-next').onclick = () => { state.ordersQ = readFilters(f.offset + PAGE_SIZE); route(); };
    view.querySelectorAll('[data-close]').forEach((b) => b.onclick = async () => {
      if (!(await SL.confirm('关闭订单', `确认关闭待支付订单 ${esc(b.dataset.close)}？`, '关闭'))) return;
      try { await SL.api(`/api/admin/orders/${b.dataset.close}/close`, { method: 'POST' }); SL.toast('订单已关闭', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
    view.querySelectorAll('[data-refund]').forEach((b) => b.onclick = async () => {
      const isMember = b.dataset.member === '1';
      const tip = isMember
        ? `将订单 ${esc(b.dataset.refund)} 标记为已退款后，会同时撤销该订单对应的会员记录（权限立即收回）。<br>当前版本只做退款标记，不会自动调用微信退款接口，请在线下完成退款。`
        : `将订单 ${esc(b.dataset.refund)} 标记为已退款后，学员的课程学习权限会被收回（行动营订单仅做退款标记，如需移出请到行动营学员名单取消报名）。<br>当前版本只做退款标记，不会自动调用微信退款接口，请在线下完成退款。`;
      if (!(await SL.confirm('退款标记', tip, '确认标记退款'))) return;
      try { const r = await SL.api(`/api/admin/orders/${b.dataset.refund}/refund`, { method: 'POST' }); SL.toast(r.revoked_memberships ? `已标记退款，撤销 ${r.revoked_memberships} 条会员记录` : '已标记退款', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
  }

  /* ====================================================================== 学员 */
  async function renderUserDetail(view, userId) {
    let d;
    try { d = await SL.api(`/api/admin/users/${userId}`); } catch (e) {
      view.innerHTML = `<div class="empty card"><h3>加载用户失败</h3><p class="muted">${esc(e.message)}</p><a class="btn" href="#/users">返回用户管理</a></div>`;
      return;
    }
    const u = d.user;
    const cur = d.membership || { rank: 0 };
    const mships = d.memberships || [];
    const sess = d.sessions || [];
    const m = view;
    const isSelfAdmin = u.id === state.me.id && u.role === 'admin';
    const roleBtn = `<button class="btn ${u.role === 'admin' ? 'link-danger' : ''}" id="ud-role" ${isSelfAdmin ? 'disabled title="不能取消自己的管理员身份"' : ''}>${u.role === 'admin' ? '取消管理员' : '设为管理员'}</button>`;
    view.innerHTML = top(`用户详情 · ${esc(u.nickname)}`, `#${u.id} · ${ROLE[u.role] || esc(u.role)} · ${u.status === 'active' ? '正常' : '已禁用'}`, `${roleBtn}<a class="btn" href="#/users">← 返回用户管理</a>`) + `<div class="panel">
      <div class="kv"><span class="k">手机</span><span>${esc(u.phone || '-')}</span></div>
      <div class="kv"><span class="k">邮箱</span><span>${esc(u.email || '-')}</span></div>
      <div class="kv"><span class="k">状态</span><span>${u.status === 'active' ? '正常' : '已禁用'}</span></div>
      <div class="kv"><span class="k">效率豆余额</span><span><b class="beans-text">${u.beans}</b> 豆</span></div>
      <div class="kv"><span class="k">SSO 主体</span><span class="mono small">${esc(u.sso_sub)}</span></div>
      <div class="kv"><span class="k">注册时间</span><span>${SL.fmtTime(u.created_at)}</span></div>
      <div class="kv"><span class="k">最近登录</span><span>${u.last_login_at ? SL.fmtTime(u.last_login_at) : '-'}</span></div>
      <hr class="sep"><div class="row between" style="margin-bottom:6px"><h4 style="margin:0">会员</h4><a class="btn btn-sm btn-pink" href="#/users/${u.id}/grant">人工开通会员</a></div>
      <div class="kv"><span class="k">当前会员</span><span>${cur.rank > 0 ? `<span class="tag tag-green">${esc(cur.level_name)}</span> ${cur.is_lifetime ? '终身有效' : '至 ' + SL.fmtTime(cur.expire_at)}${cur.remark ? ' · ' + esc(cur.remark) : ''}` : '<span class="muted">普通用户</span>'}</span></div>
      ${mships.length ? `<table class="tbl"><thead><tr><th>等级</th><th>周期</th><th>开始</th><th>到期</th><th>来源</th><th>备注</th><th>状态</th><th>操作</th></tr></thead><tbody>
        ${mships.map((x) => { const st = x.revoked_at ? ['已撤销', 'tag-gray'] : (x.expire_at && new Date(x.expire_at).getTime() <= Date.now() ? ['已过期', 'tag-orange'] : (x.start_at && new Date(x.start_at).getTime() > Date.now() ? ['未开始', 'tag-yellow'] : ['生效中', 'tag-green']));
          return `<tr><td>${esc(x.level_name || '-')}</td><td>${periodText(x.period_type)}</td><td class="small">${SL.fmtTime(x.start_at)}</td><td class="small">${x.is_lifetime ? '永久' : SL.fmtTime(x.expire_at)}</td><td class="small">${esc((ORDER_SOURCE[x.source] || [x.source || '-'])[0])}</td><td class="small muted">${esc(x.remark || '-')}</td><td><span class="tag ${st[1]}">${st[0]}</span></td>
            <td>${!x.revoked_at && st[0] === '生效中' ? `<button class="btn btn-sm link-danger" data-mrevoke="${x.id}">撤销</button>` : '-'}</td></tr>`; }).join('')}
        </tbody></table>` : '<div class="muted small">暂无会员记录</div>'}
      <hr class="sep"><div class="row between" style="margin-bottom:6px"><h4 style="margin:0">在线终端（${sess.length}）</h4>${sess.length ? '<button class="btn btn-sm link-danger" id="ud-kick-all">全部下线</button>' : ''}</div>
      ${sess.length ? `<table class="tbl"><thead><tr><th>设备</th><th>IP</th><th>最近活跃</th><th>操作</th></tr></thead><tbody>
        ${sess.map((s) => `<tr><td class="small">${esc(s.device_label || '未知设备')}</td><td class="small mono">${esc(s.ip || '-')}</td><td class="small">${SL.fmtTime(s.last_active_at)}</td><td><button class="btn btn-sm" data-skick="${s.id}">下线</button></td></tr>`).join('')}
        </tbody></table>` : '<div class="muted small">暂无在线终端</div>'}
      <hr class="sep"><h4 style="margin:0 0 6px">快捷调账</h4>
      <div class="row"><input class="input" id="ud-delta" type="number" placeholder="正加负扣" style="max-width:120px;padding:7px 10px"><input class="input" id="ud-remark" placeholder="备注（必填）" style="flex:1;min-width:140px;padding:7px 10px"><button class="btn btn-sm btn-pink" id="ud-adj">调账</button></div>
      <hr class="sep"><h4 style="margin:0 0 6px">订单（最近 ${d.orders.length} 笔）</h4>
      ${d.orders.length ? `<table class="tbl"><thead><tr><th>订单号</th><th>类型</th><th>商品</th><th>金额</th><th>状态</th><th>时间</th></tr></thead><tbody>${d.orders.map((o) => `<tr><td class="mono small">${esc(o.order_no)}</td><td>${(ORDER_TYPE[o.order_type || 'course'] || ['课程'])[0]}</td><td>${esc(o.course || (o.order_type === 'member' ? '会员' : o.order_type === 'camp' ? (o.camp || '行动营') : '-'))}</td><td>${SL.money(o.amount_cents)}</td><td><span class="tag ${(ORDER_STATUS[o.status] || ['', 'tag-gray'])[1]}">${(ORDER_STATUS[o.status] || ['未知'])[0]}</span></td><td class="small">${SL.fmtTime(o.created_at)}</td></tr>`).join('')}</tbody></table>` : '<div class="muted small">暂无订单</div>'}
      <hr class="sep"><h4 style="margin:0 0 6px">效率豆流水（最近 ${d.ledger.length} 条）</h4>
      ${d.ledger.length ? `<table class="tbl"><thead><tr><th>时间</th><th>类型</th><th>变动</th><th>余额</th><th>备注</th></tr></thead><tbody>${d.ledger.map((x) => `<tr><td class="small">${SL.fmtTime(x.created_at)}</td><td>${BIZ[x.biz_type] || esc(x.biz_type)}</td><td class="${x.delta >= 0 ? 'beans-plus' : 'beans-minus'}">${x.delta >= 0 ? '+' : ''}${x.delta}</td><td>${x.balance_after}</td><td class="muted small">${esc(x.remark || '')}</td></tr>`).join('')}</tbody></table>` : '<div class="muted small">暂无流水</div>'}
      <div class="row" style="margin-top:10px;gap:16px"><span class="small">解锁技能包：${d.skill_unlocks.length ? d.skill_unlocks.map((x) => `${esc(x.title)}（${x.beans_cost} 豆）`).join('、') : '无'}</span></div>
      <div class="row" style="margin-top:4px"><span class="small">解锁资源：${d.resource_unlocks.length ? d.resource_unlocks.map((x) => `${esc(x.title)}（${esc(x.beans_cost)} 豆）`).join('、') : '无'}</span></div>
      <div class="actions"><a class="btn" href="#/users">返回用户管理</a></div></div>`;
    const roleBtnEl = m.querySelector('#ud-role');
    if (roleBtnEl) roleBtnEl.onclick = async () => {
      const to = u.role === 'admin' ? 'user' : 'admin';
      const tip = to === 'admin' ? '设为管理员后，该用户可进入后台管理站点全部内容。' : '取消后该用户降为普通用户，将无法进入后台。';
      if (!(await SL.confirm(to === 'admin' ? '设为管理员' : '取消管理员', tip + '<br>提示：用户下次通过 ShortcutSSO 登录时，会以 SSO 下发的角色为准重新同步。', to === 'admin' ? '确认设为管理员' : '确认取消管理员'))) return;
      roleBtnEl.disabled = true;
      try { await SL.api(`/api/admin/users/${u.id}/role`, { method: 'PATCH', body: { role: to } }); SL.toast(to === 'admin' ? '已设为管理员' : '已取消管理员', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); roleBtnEl.disabled = false; }
    };
    m.querySelectorAll('[data-mrevoke]').forEach((b) => b.onclick = async () => {
      if (!(await SL.confirm('撤销会员记录', '撤销后该会员记录立即失效，确认继续？', '确认撤销'))) return;
      try { await SL.api(`/api/admin/memberships/${b.dataset.mrevoke}/revoke`, { method: 'POST' }); SL.toast('已撤销', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
    m.querySelectorAll('[data-skick]').forEach((b) => b.onclick = async () => {
      try { await SL.api(`/api/admin/sessions/${b.dataset.skick}/kick`, { method: 'POST' }); SL.toast('该终端已下线', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
    const ka = m.querySelector('#ud-kick-all');
    if (ka) ka.onclick = async () => {
      if (!(await SL.confirm('全部下线', `确认强制下线 ${esc(u.nickname)} 的全部在线终端？`, '全部下线'))) return;
      try { const r = await SL.api('/api/admin/sessions/kick-user', { method: 'POST', body: { user_id: u.id } }); SL.toast(`已下线 ${r.revoked} 个终端`, 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    };
    m.querySelector('#ud-adj').onclick = async () => {
      const delta = Number(m.querySelector('#ud-delta').value), remark = m.querySelector('#ud-remark').value.trim();
      if (!delta) return SL.toast('变动数量不能为 0', 'err');
      if (!remark) return SL.toast('请填写备注', 'err');
      try { const r = await SL.api('/api/admin/beans/adjust', { method: 'POST', body: { user_id: u.id, delta, remark } }); SL.toast(`调账成功，余额 ${r.balance} 豆`, 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    };
  }

  async function renderUsers(view, parts = []) {
    if (parts[0] === 'sessions') return renderSessions(view);
    if (parts[0] && parts[1] === 'grant') return renderManualGrant(view, { user_id: parts[0], order_type: 'member', lock_user: true });
    if (parts[0]) return renderUserDetail(view, parts[0]);
    const f = state.usersQ || (state.usersQ = { q: '', offset: 0 });
    const data = await SL.api(`/api/admin/users?limit=${PAGE_SIZE}&offset=${f.offset}` + (f.q ? `&q=${encodeURIComponent(f.q)}` : ''));
    view.innerHTML = top('用户管理', '用户通过 ShortcutSSO 登录自动创建；ShortcutSSO 系统管理员（sso_role=admin）登录即自动成为本站管理员；禁用后将无法购买 / 解锁 / 学习', '<a class="btn btn-sm" href="#/users/sessions">💻 在线终端</a>') + `
      <div class="panel"><div class="panel-head">
        <div class="row"><input class="input" id="us-q" placeholder="昵称 / 手机 / 邮箱 / SSO 主体" value="${esc(f.q)}" style="max-width:260px;padding:7px 10px"><button class="btn btn-sm" id="us-search">搜索</button></div>
        <span class="muted small">共 ${data.total} 人</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>昵称</th><th>手机</th><th>角色</th><th>会员级别</th><th>效率豆</th><th>已付订单</th><th>状态</th><th>注册时间</th><th>最近登录</th><th>操作</th></tr></thead><tbody>
        ${data.items.map((u) => `<tr data-href="#/users/${u.id}" style="cursor:pointer">
          <td>${u.id}</td><td><b>${esc(u.nickname || '-')}</b></td><td class="small">${esc(u.phone || '-')}</td>
          <td><span class="tag ${u.role === 'admin' ? 'tag-purple' : 'tag-gray'}">${ROLE[u.role] || esc(u.role)}</span></td>
          <td>${u.member_rank > 0 ? `<span class="tag tag-green">${esc(u.member_level || '会员')}</span>${u.member_is_lifetime ? '<div class="muted small">终身有效</div>' : (u.member_expire_at ? `<div class="muted small">至 ${SL.dateOnly(u.member_expire_at)}</div>` : '')}` : '<span class="tag tag-gray">普通用户</span>'}</td>
          <td class="beans-text"><b>${u.beans}</b></td><td>${u.paid_orders}</td>
          <td><span class="tag ${u.status === 'active' ? 'tag-green' : 'tag-orange'}">${u.status === 'active' ? '正常' : '已禁用'}</span></td>
          <td class="small">${SL.fmtTime(u.created_at)}</td><td class="small">${u.last_login_at ? SL.fmtTime(u.last_login_at) : '-'}</td>
          <td><div class="actions-cell"><a class="btn btn-sm" href="#/users/${u.id}">详情</a>
            ${u.status === 'active' ? `<button class="btn btn-sm link-danger" data-status="${u.id}" data-to="disabled" ${u.id === state.me.id ? 'disabled' : ''}>禁用</button>` : `<button class="btn btn-sm btn-primary" data-status="${u.id}" data-to="active">启用</button>`}</div></td></tr>`).join('') || emptyRow(11, '没有找到学员')}
        </tbody></table></div>
        <div class="pager"><span>第 ${Math.floor(f.offset / PAGE_SIZE) + 1} 页</span><button class="btn btn-sm" id="us-prev" ${f.offset <= 0 ? 'disabled' : ''}>上一页</button><button class="btn btn-sm" id="us-next" ${f.offset + PAGE_SIZE >= data.total ? 'disabled' : ''}>下一页</button></div>
      </div>`;
    document.getElementById('us-search').onclick = () => { state.usersQ = { q: document.getElementById('us-q').value.trim(), offset: 0 }; route(); };
    document.getElementById('us-q').onkeydown = (e) => { if (e.key === 'Enter') { state.usersQ = { q: e.target.value.trim(), offset: 0 }; route(); } };
    document.getElementById('us-prev').onclick = () => { f.offset = Math.max(0, f.offset - PAGE_SIZE); route(); };
    document.getElementById('us-next').onclick = () => { f.offset += PAGE_SIZE; route(); };
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      const to = b.dataset.to;
      if (!(await SL.confirm(to === 'disabled' ? '禁用学员' : '启用学员', to === 'disabled' ? '禁用后该学员无法购买、解锁和学习，确认继续？' : '启用后该学员恢复正常使用。', to === 'disabled' ? '确认禁用' : '确认启用'))) return;
      try { await SL.api(`/api/admin/users/${b.dataset.status}/status`, { method: 'PATCH', body: { status: to } }); SL.toast(to === 'disabled' ? '已禁用' : '已启用', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
    view.querySelectorAll('tr[data-href]').forEach((tr) => tr.onclick = (e) => {
      if (e.target.closest('a,button,input,select')) return;
      location.hash = tr.dataset.href;
    });
  }

  /* ====================================================================== 会员等级 */
async function renderLevelForm(view, levelId) {
  if (!state.memberLevels) state.memberLevels = (await SL.api('/api/admin/member/levels')).items;
  let level = null;
  if (levelId) {
    level = state.memberLevels.find((x) => String(x.id) === String(levelId));
    if (!level) { view.innerHTML = '<div class="empty card"><h3>会员等级不存在</h3><a class="btn" href="#/members/levels">返回会员等级</a></div>'; return; }
  }
  const isEdit = !!level;
  const d = level || { name: '', rank: (Math.max(0, ...state.memberLevels.map((x) => x.rank)) + 1), subtitle: '', description: '', price_cents: 0, period_type: 'yearly', sort: 0, status: 'on' };
  const m = renderFormPage(view, isEdit ? '编辑会员等级' : '新建会员等级', isEdit ? `等级 #${level.id} · ${esc(level.name)}` : '配置会员等级名称、rank、周期与售价', '#/members/levels', `
    <div class="form-grid">
      <div class="field full"><label class="req">等级名称</label><input class="input" name="name" value="${esc(d.name)}" maxlength="60"></div>
      <div class="field"><label class="req">等级值 rank</label><input class="input" name="rank" type="number" min="1" max="99" value="${d.rank}"><span class="hint">越大越高（如 VIP=1，共创者=2）；0 为普通用户基线</span></div>
      <div class="field"><label class="req">周期类型</label><select class="input" name="period_type">${opt('yearly', '年卡（到期可续费顺延）', d.period_type)}${opt('lifetime', '终身卡（一次购买永久有效）', d.period_type)}</select></div>
      <div class="field"><label>售价（元）</label><input class="input" name="price_yuan" type="number" min="0" step="0.01" value="${d.price_cents ? (d.price_cents / 100).toFixed(2) : '0'}"><span class="hint">填 0 表示免费等级</span></div>
      <div class="field"><label>状态</label><select class="input" name="status">${opt('on', '上架', d.status)}${opt('off', '下架', d.status)}</select></div>
      <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort || 0}"></div>
      <div class="field full"><label>副标题</label><input class="input" name="subtitle" value="${esc(d.subtitle || '')}" maxlength="120"></div>
      <div class="field full"><label>说明</label><textarea class="input" name="description" style="min-height:90px" maxlength="255">${esc(d.description || '')}</textarea></div>
    </div>
    <div class="actions"><a class="btn" href="#/members/levels">取消</a><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建等级'}</button></div>`);
  m.querySelector('[data-x="save"]').onclick = async (ev) => {
    const g = (n) => m.querySelector(`[name="${n}"]`).value;
    const priceYuan = parseFloat(g('price_yuan') || '0');
    if (!g('name').trim()) return SL.toast('等级名称不能为空', 'err');
    const rank = parseInt(g('rank') || '0', 10);
    if (!(rank >= 1 && rank <= 99)) return SL.toast('rank 需在 1–99 之间', 'err');
    if (isNaN(priceYuan) || priceYuan < 0) return SL.toast('售价不合法', 'err');
    const payload = { name: g('name').trim(), rank, period_type: g('period_type'), price_cents: Math.round(priceYuan * 100), status: g('status'), sort: parseInt(g('sort') || '0', 10), subtitle: g('subtitle').trim(), description: g('description').trim() };
    ev.target.disabled = true;
    try {
      if (isEdit) await SL.api(`/api/admin/member/levels/${level.id}`, { method: 'PATCH', body: payload });
      else await SL.api('/api/admin/member/levels', { method: 'POST', body: payload });
      state.memberLevels = null;
      SL.toast(isEdit ? '已保存' : '等级已创建', 'ok'); location.hash = '#/members/levels';
    } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
  };
}

async function renderMemberLevels(view, parts = []) {
  if (parts[0] === 'new') return renderLevelForm(view, null);
  if (parts[0] && parts[1] === 'edit') return renderLevelForm(view, parts[0]);
  const data = await SL.api('/api/admin/member/levels');
  state.memberLevels = data.items;
  view.innerHTML = top('会员等级', '前台「会员中心」展示的等级卡与价格；rank 越大等级越高，高等级自动继承低等级权益', '<a class="btn btn-pink" href="#/members/levels/new">+ 新建等级</a>') + `
    <div class="panel"><div class="panel-head"><h3>等级卡（${data.items.length} 个）</h3><a class="btn btn-sm" href="#/members/entitlements">配置权益矩阵 →</a></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>名称</th><th>rank</th><th>副标题</th><th>价格</th><th>周期</th><th>排序</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${data.items.map((l) => `<tr><td>${l.id}</td><td><b>${esc(l.name)}</b><div class="muted small">${esc(l.description || '')}</div></td><td>${l.rank}</td>
        <td class="small">${esc(l.subtitle || '-')}</td><td><b>${SL.money(l.price_cents)}</b></td><td>${periodText(l.period_type)}</td><td>${l.sort}</td>
        <td><span class="tag ${(LEVEL_STATUS[l.status] || ['未知', 'tag-gray'])[1]}">${(LEVEL_STATUS[l.status] || ['未知'])[0]}</span></td>
        <td><div class="actions-cell"><a class="btn btn-sm" href="#/members/levels/${l.id}/edit">编辑</a><a class="btn btn-sm" href="/vip" target="_blank">前台预览</a></div></td></tr>`).join('') || emptyRow(9, '还没有会员等级，点击右上角新建')}
      </tbody></table></div></div>`;
}

/* ====================================================================== 权益配置 */
async function renderMemberEntitlements(view) {
  const data = await SL.api('/api/admin/member/level-entitlements');
  const dict = data.entitlements || [];
  const levels = data.levels || [];
  const ranks = data.ranks || [0];
  state.memberLevels = levels;
  let cfgRows = (data.items || []).map((x) => ({ rank: x.rank, code: x.code, text_only: !!x.text_only, custom_text: x.custom_text || '' }));
  const rankLabel = (r) => r === 0 ? '0 · 普通用户' : `${r} · ${(levels.find((l) => l.rank === r) || {}).name || ('等级 ' + r)}`;
  const codeLabel = (c) => { const e = dict.find((x) => x.code === c); return e ? `${e.name}（${c}）` : c; };

  function cfgTableHtml() {
    return `<table class="tbl"><thead><tr><th>生效起始等级（该等级及以上享有）</th><th>权益</th><th>仅文案展示</th><th>自定义文案（留空用权益名称）</th><th>操作</th></tr></thead><tbody>
      ${cfgRows.map((r, i) => `<tr data-i="${i}">
        <td><select class="input cfg-rank" style="padding:6px 8px">${ranks.map((rk) => `<option value="${rk}" ${Number(r.rank) === Number(rk) ? 'selected' : ''}>${esc(rankLabel(rk))}</option>`).join('')}</select></td>
        <td><select class="input cfg-code" style="padding:6px 8px">${dict.map((e) => `<option value="${esc(e.code)}" ${r.code === e.code ? 'selected' : ''}>${esc(codeLabel(e.code))}</option>`).join('')}</select></td>
        <td class="center"><input type="checkbox" class="cfg-textonly" ${r.text_only ? 'checked' : ''} title="勾选后只在前台展示文案，不做真实鉴权"></td>
        <td><input class="input cfg-text" value="${esc(r.custom_text || '')}" maxlength="120" style="padding:6px 8px" placeholder="如：行动营 5 折"></td>
        <td><button class="btn btn-sm link-danger" data-del="${i}">删除</button></td></tr>`).join('') || emptyRow(5, '暂无配置，点击下方「+ 添加配置」')}
    </tbody></table>`;
  }
  function readCfgDom() {
    view.querySelectorAll('#cfg-body tr[data-i]').forEach((tr) => {
      const i = Number(tr.dataset.i), r = cfgRows[i]; if (!r) return;
      r.rank = Number(tr.querySelector('.cfg-rank').value);
      r.code = tr.querySelector('.cfg-code').value;
      r.text_only = tr.querySelector('.cfg-textonly').checked;
      r.custom_text = tr.querySelector('.cfg-text').value.trim();
    });
  }

  const cols = data.columns || [];
  const mrows = (data.matrix && data.matrix.rows) || [];
  view.innerHTML = top('权益配置', '权益字典开关 + 等级权益矩阵；仅「启用 且 未勾选仅文案展示」的权益会进入真实鉴权；矩阵保存为全量替换', '<a class="btn btn-sm" href="#/members/levels">← 会员等级</a>') + `
    <div class="panel"><div class="panel-head"><h3>权益字典（${dict.length} 项）</h3><span class="muted small">新增 code 需要代码支持</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th style="width:160px">code</th><th style="width:200px">名称</th><th>说明</th><th style="width:70px" class="center">启用</th><th style="width:80px">排序</th></tr></thead><tbody>
      ${dict.map((e) => `<tr data-code="${esc(e.code)}"><td class="mono small">${esc(e.code)}</td>
        <td><input class="input dict-name" value="${esc(e.name)}" maxlength="60" style="padding:6px 8px"></td>
        <td><input class="input dict-desc" value="${esc(e.description || '')}" maxlength="255" style="padding:6px 8px"></td>
        <td class="center"><input type="checkbox" class="dict-enabled" ${e.enabled ? 'checked' : ''}></td>
        <td><input class="input dict-sort" type="number" value="${e.sort || 0}" style="padding:6px 8px;max-width:80px"></td></tr>`).join('')}
      </tbody></table></div>
      <div class="row" style="margin-top:12px"><button class="btn btn-pink" id="dict-save">保存权益字典</button><span class="muted small">关闭总开关后，对应权益立即停止鉴权并从前台「已生效权益」中隐藏</span></div>
    </div>
    <div class="panel"><div class="panel-head"><h3>等级权益矩阵</h3><span class="muted small">配置行 = 某等级起提供某权益（自动向上继承）</span></div>
      <div id="cfg-body" style="overflow-x:auto">${cfgTableHtml()}</div>
      <div class="row" style="margin-top:12px"><button class="btn" id="cfg-add">+ 添加配置</button><button class="btn btn-pink" id="cfg-save">保存权益矩阵</button></div>
      <hr class="sep"><h4 style="margin:0 0 8px">前台展示预览（按当前已保存配置）</h4>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>权益</th>${cols.map((c) => `<th class="center">${esc(c.name)}</th>`).join('')}</tr></thead><tbody>
        ${mrows.map((r) => `<tr><td><b>${esc(r.name)}</b><div class="muted small">${esc(r.description || '')}</div></td>${cols.map((c) => { const cell = r.cells[String(c.rank)];
          if (!cell) return '<td class="center muted">—</td>';
          return `<td class="center">${cell.state === 'active' ? '<span class="tag tag-green">✓ 已享有</span>' : '<span class="tag tag-gray">敬请期待</span>'}<div class="muted small">${esc(cell.text || '')}</div></td>`; }).join('')}</tr>`).join('')}
      </tbody></table></div>
    </div>`;
  const rebindCfg = () => {
    const box = view.querySelector('#cfg-body');
    box.innerHTML = cfgTableHtml();
    box.querySelectorAll('[data-del]').forEach((b) => b.onclick = () => { readCfgDom(); cfgRows.splice(Number(b.dataset.del), 1); rebindCfg(); });
  };
  rebindCfg();
  view.querySelector('#cfg-add').onclick = () => {
    readCfgDom();
    const used = new Set(cfgRows.map((x) => `${x.rank}:${x.code}`));
    let pick = null;
    for (const rk of ranks) for (const e of dict) { if (!used.has(`${rk}:${e.code}`)) { pick = { rank: rk, code: e.code, text_only: true, custom_text: '' }; break; } if (pick) break; }
    if (!pick) return SL.toast('所有「等级 × 权益」组合均已配置', 'err');
    cfgRows.push(pick); rebindCfg();
  };
  view.querySelector('#cfg-save').onclick = async (ev) => {
    readCfgDom();
    const seen = new Set();
    for (const r of cfgRows) {
      const k = `${Number(r.rank)}:${r.code}`;
      if (seen.has(k)) return SL.toast(`重复配置：rank=${r.rank} · ${codeLabel(r.code)}`, 'err');
      seen.add(k);
    }
    ev.target.disabled = true;
    try {
      await SL.api('/api/admin/member/level-entitlements', { method: 'PUT', body: { items: cfgRows.map((r) => ({ rank: Number(r.rank), code: r.code, text_only: !!r.text_only, custom_text: r.custom_text || '' })) } });
      SL.toast('权益矩阵已保存', 'ok'); route();
    } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
  };
  view.querySelector('#dict-save').onclick = async (ev) => {
    const items = Array.from(view.querySelectorAll('tbody tr[data-code]')).map((tr) => ({
      code: tr.dataset.code, name: tr.querySelector('.dict-name').value.trim(), description: tr.querySelector('.dict-desc').value.trim(),
      enabled: tr.querySelector('.dict-enabled').checked, sort: parseInt(tr.querySelector('.dict-sort').value || '0', 10),
    }));
    if (items.some((x) => !x.name)) return SL.toast('权益名称不能为空', 'err');
    ev.target.disabled = true;
    try { await SL.api('/api/admin/member/entitlements', { method: 'PUT', body: { items } }); SL.toast('权益字典已保存', 'ok'); route(); }
    catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
  };
}

/* ====================================================================== 会员记录 */
async function renderMemberships(view) {
  const f = state.membershipsQ || (state.membershipsQ = { status: '', user_id: '' });
  const params = new URLSearchParams();
  if (f.status) params.set('status', f.status);
  if (f.user_id) params.set('user_id', f.user_id);
  const data = await SL.api('/api/admin/memberships?' + params);
  view.innerHTML = top('会员记录', '所有会员开通记录（线上支付 / 线下人工）；退款标记会撤销对应记录，也可在此手动撤销', '<button class="btn btn-sm" id="ms-refresh">↻ 刷新</button>') + `
    <div class="panel"><div class="panel-head">
      <div class="row" style="flex-wrap:wrap"><select class="input" id="ms-status" style="max-width:130px;padding:7px 10px"><option value="">全部状态</option>${Object.keys(MEMBERSHIP_STATUS).map((k) => opt(k, MEMBERSHIP_STATUS[k][0], f.status)).join('')}</select>
        <input class="input" id="ms-uid" type="number" placeholder="用户 ID" value="${esc(f.user_id)}" style="max-width:130px;padding:7px 10px"><button class="btn btn-sm" id="ms-search">查询</button></div>
      <span class="muted small">共 ${data.total} 条</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>用户</th><th>等级</th><th>周期</th><th>开始时间</th><th>到期时间</th><th>来源</th><th>备注</th><th>状态</th><th>记录时间</th><th>操作</th></tr></thead><tbody>
      ${data.items.map((m) => { const st = MEMBERSHIP_STATUS[m.status] || ['未知', 'tag-gray'];
        return `<tr><td>${m.id}</td><td>${m.user ? `#${m.user.id} ${esc(m.user.nickname || '-')}<div class="muted small">${esc(m.user.phone || '')}</div>` : '#' + m.user_id}</td>
          <td><b>${esc(m.level_name || '-')}</b></td><td>${m.period_label || periodText(m.period_type)}</td>
          <td class="small">${SL.fmtTime(m.start_at)}</td><td class="small">${m.is_lifetime ? '永久有效' : SL.fmtTime(m.expire_at)}</td>
          <td><span class="tag ${m.source === 'offline' ? 'tag-orange' : 'tag-green'}">${esc((ORDER_SOURCE[m.source] || [m.source || '-'])[0])}</span></td>
          <td class="small muted">${esc(m.remark || '-')}</td><td><span class="tag ${st[1]}">${st[0]}</span></td><td class="small">${SL.fmtTime(m.created_at)}</td>
          <td>${m.status === 'active' ? `<button class="btn btn-sm link-danger" data-revoke="${m.id}">撤销</button>` : '<span class="muted small">-</span>'}</td></tr>`; }).join('') || emptyRow(11, '没有符合条件的会员记录')}
      </tbody></table></div></div>`;
  document.getElementById('ms-refresh').onclick = () => route();
  document.getElementById('ms-search').onclick = () => { state.membershipsQ = { status: document.getElementById('ms-status').value, user_id: document.getElementById('ms-uid').value.trim() }; route(); };
  view.querySelectorAll('[data-revoke]').forEach((b) => b.onclick = async () => {
    if (!(await SL.confirm('撤销会员记录', `确认撤销会员记录 #${b.dataset.revoke}？撤销后会员权益立即失效。`, '确认撤销'))) return;
    try { await SL.api(`/api/admin/memberships/${b.dataset.revoke}/revoke`, { method: 'POST' }); SL.toast('已撤销', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
  });
}

/* ====================================================================== 在线终端 */
async function renderSessions(view) {
  const f = state.sessionsQ || (state.sessionsQ = { user_id: '' });
  const data = await SL.api('/api/admin/sessions' + (f.user_id ? `?user_id=${encodeURIComponent(f.user_id)}` : ''));
  view.innerHTML = top('在线终端', '活跃登录会话（每个账号默认最多 3 个终端）；可强制下线单个终端或某用户全部终端', '<a class="btn btn-sm" href="#/users">← 返回用户管理</a><button class="btn btn-sm" id="ss-refresh">↻ 刷新</button>') + `
    <div class="panel"><div class="panel-head">
      <div class="row"><input class="input" id="ss-uid" type="number" placeholder="按用户 ID 筛选" value="${esc(f.user_id)}" style="max-width:170px;padding:7px 10px"><button class="btn btn-sm" id="ss-search">查询</button></div>
      <span class="muted small">当前活跃 ${data.total} 个</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>会话 ID</th><th>用户</th><th>设备</th><th>IP</th><th>登录时间</th><th>最近活跃</th><th>到期时间</th><th>操作</th></tr></thead><tbody>
      ${data.items.map((s) => `<tr><td>${s.id}</td><td>${s.user ? `#${s.user.id} ${esc(s.user.nickname || '-')}<div class="muted small">${esc(s.user.phone || '')}</div>` : '#' + s.user_id}</td>
        <td class="small">${esc(s.device_label || '未知设备')}${s.user_agent ? `<div class="muted small" style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(s.user_agent)}">${esc(s.user_agent)}</div>` : ''}</td>
        <td class="mono small">${esc(s.ip || '-')}</td><td class="small">${SL.fmtTime(s.created_at)}</td><td class="small">${SL.fmtTime(s.last_active_at)}</td><td class="small">${SL.fmtTime(s.expire_at)}</td>
        <td><div class="actions-cell"><button class="btn btn-sm link-danger" data-kick="${s.id}">下线</button><button class="btn btn-sm" data-kickuser="${s.user_id}">该用户全部下线</button></div></td></tr>`).join('') || emptyRow(8, '当前没有在线终端')}
      </tbody></table></div></div>`;
  document.getElementById('ss-refresh').onclick = () => route();
  document.getElementById('ss-search').onclick = () => { state.sessionsQ = { user_id: document.getElementById('ss-uid').value.trim() }; route(); };
  view.querySelectorAll('[data-kick]').forEach((b) => b.onclick = async () => {
    if (!(await SL.confirm('强制下线', `确认强制下线会话 #${b.dataset.kick}？`, '下线'))) return;
    try { await SL.api(`/api/admin/sessions/${b.dataset.kick}/kick`, { method: 'POST' }); SL.toast('已下线', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
  });
  view.querySelectorAll('[data-kickuser]').forEach((b) => b.onclick = async () => {
    if (!(await SL.confirm('全部下线', `确认强制下线用户 #${b.dataset.kickuser} 的全部在线终端？`, '全部下线'))) return;
    try { const r = await SL.api('/api/admin/sessions/kick-user', { method: 'POST', body: { user_id: Number(b.dataset.kickuser) } }); SL.toast(`已下线 ${r.revoked} 个终端`, 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
  });
}

/* ====================================================================== 站点设置 */
  async function renderSettings(view, parts = []) {
    const tab = parts[0] === 'nav' ? 'nav' : (parts[0] === 'system' ? 'system' : 'base');
    const tabs = [['base', '基础设置'], ['nav', '自定义导航'], ['system', '运行环境与审计']];
    const [s, audit] = await Promise.all([SL.api('/api/admin/settings'), tab === 'system' ? SL.api('/api/admin/audit?limit=30') : Promise.resolve(null)]);
    let bodyHtml = '';
    if (tab === 'base') {
      bodyHtml = `<div class="panel"><div class="panel-head"><h3>基础设置</h3></div>
        <div class="form-grid">
          <div class="field"><label class="req">站点名称</label><input class="input" id="st-name" value="${esc(s.site_name)}" maxlength="64"></div>
          <div class="field"><label>副标题 / 标语</label><input class="input" id="st-tag" value="${esc(s.site_tagline || '')}" maxlength="120"></div>
          <div class="field"><label>默认试看秒数</label><input class="input" id="st-trial" type="number" min="0" max="36000" value="${s.trial_seconds_default}"><span class="hint">新建视频课程时的默认试看时长，默认 180 秒</span></div>
          <div class="field"><label>订单待支付有效期（小时）</label><input class="input" id="st-expire" type="number" min="1" max="720" value="${s.order_expire_hours}"><span class="hint">超过后自动关闭，默认 48 小时</span></div>
          <div class="field"><label>前台 UI 模板</label><select class="input" id="st-template">
            <option value="classic" ${s.ui_template === 'classic' ? 'selected' : ''}>经典奶油模板（原版）</option>
            <option value="timedao" ${s.ui_template === 'timedao' ? 'selected' : ''}>TimeDao 新粗野模板（Neo-brutalism × 贴纸漫画风）</option>
          </select><span class="hint">仅影响前台页面，管理后台始终使用经典样式；前台地址加 ?ui=classic 或 ?ui=timedao 可临时预览</span></div>
          <div class="field"><label>注册赠送 / 签到奖励（豆）</label><div class="muted" style="padding:10px 0">${s.register_bonus_beans} / ${s.checkin_bonus_beans}　<a href="#/beans" style="text-decoration:underline">去效率豆修改 →</a></div></div>
        </div>
        <div class="row" style="margin-top:14px"><button class="btn btn-pink" id="st-save">保存设置</button></div>
      </div>`;
    } else if (tab === 'nav') {
      const items = s.nav_items || [];
      bodyHtml = `<div class="panel"><div class="panel-head"><h3>自定义导航</h3><span class="muted small">设置前台顶部导航的展示与隐藏</span></div>
        <div class="muted small" style="padding:12px 16px 4px">勾选要在前台顶部导航展示的项目，取消勾选即隐藏。隐藏仅从顶部导航移除，不影响页面本身访问；保存后前台刷新即可生效。</div>
        <div style="padding:8px 16px 12px;display:flex;flex-direction:column;gap:8px">
          ${items.map((item) => `<label style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 14px;border:1px solid var(--line);border-radius:10px;cursor:pointer;background:#fff">
            <span style="display:flex;align-items:center;gap:10px;min-width:0"><input type="checkbox" data-nav-key="${esc(item.key)}" ${item.visible ? 'checked' : ''}> <b>${esc(item.label)}</b> <span class="muted small mono">${esc(item.href)}</span></span>
            <span class="tag ${item.visible ? 'tag-green' : 'tag-gray'}" data-nav-tag="${esc(item.key)}">${item.visible ? '展示' : '隐藏'}</span>
          </label>`).join('') || '<div class="muted">暂无导航项</div>'}
        </div>
        <div class="row" style="padding:0 16px 16px;gap:10px;flex-wrap:wrap"><button class="btn btn-pink" id="nav-save">保存导航设置</button><button class="btn" type="button" id="nav-all">全部展示</button><button class="btn" type="button" id="nav-none">全部隐藏</button></div>
      </div>`;
    } else {
      bodyHtml = `<div class="panel"><div class="panel-head"><h3>运行环境（只读）</h3></div>
        <div class="kv"><span class="k">支付模式</span><span>${s.pay_mock ? '<span class="tag tag-orange">模拟支付（SL_PAY_MOCK=true）</span> 适合开发联调；上线前配置微信支付商户参数并关闭' : '<span class="tag tag-green">微信支付 v3 Native</span> 已启用真实下单，回调地址需公网可达：/api/pay/wechat/notify'}</span></div>
        <div class="kv"><span class="k">ShortcutSSO Issuer</span><span class="mono small">${esc(s.sso_issuer || '-')}</span></div>
        <div class="kv"><span class="k">ShortcutSSO Client ID</span><span class="mono small">${esc(s.sso_client_id || '-')}</span></div>
        <div class="kv"><span class="k">同账号最大终端数</span><span>${s.max_user_sessions} 台（环境变量 SL_MAX_USER_SESSIONS）</span></div>
        <div class="kv"><span class="k">超限处理策略</span><span>${s.session_limit_policy === 'reject_new' ? '拒绝新终端登录（reject_new）' : '自动下线最早活跃终端（kick_oldest）'}</span></div>
        <div class="muted small" style="margin-top:8px">登录方式（用户名密码 / 手机验证码 / 邮箱验证码 / Google / 微信扫码）由 ShortcutSSO 的应用配置决定，本系统只负责跳转 SSO 与接收 OIDC 回调；在线终端可在「用户管理」页右上角进入查看与强制下线。</div>
      </div>
      <div class="panel"><div class="panel-head"><h3>最近操作审计（${audit.items.length} 条）</h3></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>对象</th><th>详情</th></tr></thead><tbody>
        ${audit.items.map((a) => `<tr><td class="small">${SL.fmtTime(a.created_at)}</td><td>#${a.actor_user_id ?? '-'}</td><td><span class="tag tag-gray">${esc(a.action)}</span></td><td class="mono small">${esc(a.target || '-')}</td><td class="small muted" style="max-width:360px;word-break:break-all">${esc((typeof a.detail === 'string' ? a.detail : JSON.stringify(a.detail || '')).slice(0, 200))}</td></tr>`).join('') || emptyRow(5, '暂无审计记录')}
        </tbody></table></div>
      </div>`;
    }
    view.innerHTML = top('站点设置', '站点信息与全局参数；支付密钥只存服务端环境变量，绝不进前端') + `
      <div class="tabs">${tabs.map(([k, label]) => `<button type="button" class="tab ${tab === k ? 'active' : ''}" data-st-tab="${k}">${label}</button>`).join('')}</div>
      ${bodyHtml}`;
    view.querySelectorAll('[data-st-tab]').forEach((b) => b.onclick = () => {
      const k = b.dataset.stTab;
      location.hash = k === 'base' ? '#/settings' : `#/settings/${k}`;
    });
    if (tab === 'base') {
      document.getElementById('st-save').onclick = async (e) => {
        e.target.disabled = true;
        try {
          await SL.api('/api/admin/settings', { method: 'PUT', body: { site_name: document.getElementById('st-name').value.trim(), site_tagline: document.getElementById('st-tag').value.trim(), trial_seconds_default: parseInt(document.getElementById('st-trial').value || '180', 10), order_expire_hours: parseInt(document.getElementById('st-expire').value || '48', 10), ui_template: document.getElementById('st-template').value } }).then((r) => {
            // 保存后立即刷新后台侧栏名称与浏览器标题，无需刷新页面即可看到新站点名
            SL.site = Object.assign({}, SL.site || {}, { name: r.site_name, tagline: r.site_tagline, ui_template: r.ui_template, nav: r.nav_items || [] });
            SL.applySite();
            try { localStorage.setItem('sl_ui_template', r.ui_template || 'classic'); } catch (e) {}
          });
          SL.toast('设置已保存', 'ok'); route();
        } catch (err) { SL.toast(err.message, 'err'); e.target.disabled = false; }
      };
    } else if (tab === 'nav') {
      const syncTags = () => {
        view.querySelectorAll('[data-nav-key]').forEach((cb) => {
          const tag = view.querySelector(`[data-nav-tag="${cb.dataset.navKey}"]`);
          if (tag) { tag.textContent = cb.checked ? '展示' : '隐藏'; tag.className = `tag ${cb.checked ? 'tag-green' : 'tag-gray'}`; }
        });
      };
      view.querySelectorAll('[data-nav-key]').forEach((cb) => cb.onchange = syncTags);
      document.getElementById('nav-all').onclick = () => { view.querySelectorAll('[data-nav-key]').forEach((cb) => cb.checked = true); syncTags(); };
      document.getElementById('nav-none').onclick = () => { view.querySelectorAll('[data-nav-key]').forEach((cb) => cb.checked = false); syncTags(); };
      document.getElementById('nav-save').onclick = async (e) => {
        e.target.disabled = true;
        const nav_items = Array.from(view.querySelectorAll('[data-nav-key]')).map((cb) => ({ key: cb.dataset.navKey, visible: cb.checked }));
        try {
          const r = await SL.api('/api/admin/settings', { method: 'PUT', body: { nav_items } });
          SL.site = Object.assign({}, SL.site || {}, { nav: r.nav_items || [] });
          SL.toast('导航设置已保存', 'ok'); route();
        } catch (err) { SL.toast(err.message, 'err'); e.target.disabled = false; }
      };
    }
  }

  /* ====================================================================== 会员管理（3 个 Tab） */
  async function renderMembers(view, parts = []) {
    const tab = ['levels', 'entitlements'].includes(parts[0]) ? parts[0] : 'records';
    const tabs = [['records', '🎟 会员记录'], ['levels', '💎 会员等级'], ['entitlements', '🎫 权益配置']];
    view.innerHTML = `<div class="tabs">${tabs.map(([k, label]) => `<button type="button" data-mem-tab="${k}" class="${tab === k ? 'active' : ''}">${label}</button>`).join('')}</div>
      <div id="member-tab-body"><div class="skeleton" style="height:120px"></div><div class="skeleton" style="height:280px;margin-top:16px"></div></div>`;
    view.querySelectorAll('[data-mem-tab]').forEach((b) => {
      b.onclick = () => { location.hash = b.dataset.memTab === 'records' ? '#/members' : `#/members/${b.dataset.memTab}`; };
    });
    const body = view.querySelector('#member-tab-body');
    if (tab === 'levels') await renderMemberLevels(body, parts.slice(1));
    else if (tab === 'entitlements') await renderMemberEntitlements(body);
    else await renderMemberships(body);
  }

  /* ====================================================================== 行动营 */
  const CAMP_STATUS = { draft: ['草稿', 'tag-gray'], published: ['已发布', 'tag-green'] };
  const CAMP_PHASE = { upcoming: '即将报名', enrolling: '报名中', starting: '即将开营', ongoing: '进行中', ended: '已结束' };
  const ENROLL_SOURCE = { free: '免费报名', paid: '付费报名', member: '会员免费', admin: '后台添加' };
  const ENROLL_STATUS = { active: ['进行中', 'tag-blue'], completed: ['已结业', 'tag-green'], cancelled: ['已取消', 'tag-gray'] };

  function toLocalInput(iso) {
    if (!iso) return '';
    const d = new Date(iso); const p = (x) => String(x).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  function fromLocalInput(v) { return v ? new Date(v).toISOString() : null; }
  function openAdminModal(html, mount) {
    const wrap = document.createElement('div');
    wrap.className = 'camp-modal-mask'; wrap.style.zIndex = '200';
    wrap.innerHTML = `<div class="camp-modal" style="background:#fff;border:1px solid #E5E7EB;border-radius:14px;box-shadow:0 18px 50px rgba(0,0,0,.28);color:#111318">${html}</div>`;
    document.body.appendChild(wrap);
    const close = () => wrap.remove();
    wrap.addEventListener('click', (e) => { if (e.target === wrap) close(); });
    const box = wrap.querySelector('.camp-modal');
    box.querySelectorAll('[data-close]').forEach((b) => b.onclick = close);
    if (mount) mount(box, close);
    return { wrap, close };
  }

  async function renderCampForm(view, campId) {
    if (!state.memberLevels || !state.memberLevels.length) state.memberLevels = (await SL.api('/api/admin/member/levels')).items;
    let c = null;
    if (campId) {
      try { c = await SL.api(`/api/admin/camps/${campId}`); }
      catch (e) { view.innerHTML = `<div class="empty card"><h3>行动营不存在</h3><a class="btn" href="#/camps">返回行动营列表</a></div>`; return; }
    }
    const isEdit = !!c;
    const now = new Date();
    const defIso = (days) => new Date(now.getTime() + days * 86400000).toISOString();
    const d = c || {
      title: '', slug: '', cover: null, color: '#DCEBFF', summary: '', description_md: '',
      enroll_start_at: defIso(0), enroll_end_at: defIso(3), start_at: defIso(5), end_at: defIso(12),
      capacity: 30, price_cents: 0, member_free: false, member_free_level: 1, status: 'draft', featured: false, sort: 0,
    };
    const m = renderFormPage(view, isEdit ? '编辑行动营' : '新建行动营', isEdit ? `行动营 #${c.id} · ${esc(c.title)}` : '固定报名 / 开营 / 结营时间；支持免费营、付费报名与会员免费三种加入方式', '#/camps', `
      <div class="form-grid">
        <div class="field full"><label class="req">行动营标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="120"></div>
        <div class="field"><label class="req">Slug（前台地址）</label><input class="input" name="slug" value="${esc(d.slug)}" placeholder="如 ai-camp-01"><span class="hint">2-61 位小写字母 / 数字 / 短横线</span></div>
        <div class="field"><label>主题色</label><input class="input" name="color" type="color" value="${esc(d.color || '#DCEBFF')}" style="height:42px;padding:4px"></div>
        <div class="field full"><label>一句话简介</label><input class="input" name="summary" value="${esc(d.summary || '')}" maxlength="200"></div>
        <div class="field"><label class="req">报名开始时间</label><input class="input" name="enroll_start_at" type="datetime-local" value="${toLocalInput(d.enroll_start_at)}"></div>
        <div class="field"><label class="req">报名结束时间</label><input class="input" name="enroll_end_at" type="datetime-local" value="${toLocalInput(d.enroll_end_at)}"></div>
        <div class="field"><label class="req">开营时间</label><input class="input" name="start_at" type="datetime-local" value="${toLocalInput(d.start_at)}"></div>
        <div class="field"><label class="req">结营时间</label><input class="input" name="end_at" type="datetime-local" value="${toLocalInput(d.end_at)}"></div>
        <div class="field"><label>名额</label><input class="input" name="capacity" type="number" min="0" value="${d.capacity}"><span class="hint">0 = 不限名额；含待支付订单占位</span></div>
        <div class="field"><label>售价（元）</label><input class="input" name="price_yuan" type="number" min="0" step="0.01" value="${d.price_cents ? (d.price_cents / 100).toFixed(2) : '0'}"><span class="hint">0 = 免费营，直接加入</span></div>
        <div class="field"><label>会员免费加入</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="member_free" ${d.member_free ? 'checked' : ''}> 达到指定会员等级可免费加入</label></div>
        <div class="field"><label>最低会员等级</label><select class="input" name="member_free_level">${levelOptionsHtml(d.member_free_level || 1)}</select></div>
        <div class="field"><label>状态</label><select class="input" name="status">${opt('draft', '草稿（前台不可见）', d.status)}${opt('published', '已发布（前台可见）', d.status)}</select></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort}"></div>
        <div class="field"><label>推荐班期</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="featured" ${d.featured ? 'checked' : ''}> 在一级排序中优先展示</label></div>
        <div class="field full"><label>封面图</label>
          <div class="upload-line"><div class="thumb-sm" id="camp-cover-prev">${d.cover ? `<img src="${esc(d.cover)}" alt="">` : '🖼'}</div>
            <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" id="camp-cover-file"><span class="file-name" id="camp-cover-name">${d.cover ? '已设置' : '选填，建议 16:10'}</span>
            <button class="btn btn-sm" type="button" id="camp-cover-clear">清空</button></div>
          <input type="hidden" name="cover" value="${esc(d.cover || '')}"></div>
        <div class="field full"><label>行动营介绍（支持 Markdown）</label><textarea class="input" name="description_md" style="min-height:170px">${esc(d.description_md || '')}</textarea></div>
      </div>
      <div class="actions"><a class="btn" href="#/camps">取消</a><button class="btn btn-pink" id="camp-save">${isEdit ? '保存修改' : '创建行动营'}</button></div>`);
    bindImageUpload(m, { fileSel: '#camp-cover-file', hiddenName: 'cover', previewSel: '#camp-cover-prev', nameSel: '#camp-cover-name' });
    m.querySelector('#camp-cover-clear').onclick = () => { m.querySelector('[name="cover"]').value = ''; m.querySelector('#camp-cover-prev').innerHTML = '🖼'; m.querySelector('#camp-cover-name').textContent = '已清空'; };
    m.querySelector('#camp-save').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const priceYuan = parseFloat(g('price_yuan') || '0');
      if (!g('title').trim()) return SL.toast('标题不能为空', 'err');
      if (!g('slug').trim()) return SL.toast('slug 不能为空', 'err');
      if (isNaN(priceYuan) || priceYuan < 0) return SL.toast('售价不合法', 'err');
      if (!g('enroll_start_at') || !g('enroll_end_at') || !g('start_at') || !g('end_at')) return SL.toast('请填写完整时间', 'err');
      const payload = {
        title: g('title').trim(), slug: g('slug').trim(), cover: g('cover') || null, color: g('color') || '#DCEBFF',
        summary: g('summary').trim(), description_md: g('description_md'),
        enroll_start_at: fromLocalInput(g('enroll_start_at')), enroll_end_at: fromLocalInput(g('enroll_end_at')),
        start_at: fromLocalInput(g('start_at')), end_at: fromLocalInput(g('end_at')),
        capacity: parseInt(g('capacity') || '0', 10), price_cents: Math.round(priceYuan * 100),
        member_free: !!m.querySelector('[name="member_free"]').checked,
        member_free_level: parseInt(g('member_free_level') || '1', 10),
        status: g('status'), featured: !!m.querySelector('[name="featured"]').checked,
        sort: parseInt(g('sort') || '0', 10),
      };
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/camps/${c.id}`, { method: 'PATCH', body: payload });
        else { const created = await SL.api('/api/admin/camps', { method: 'POST', body: payload }); SL.toast('行动营已创建', 'ok'); location.hash = `#/camps/${created.id}/lessons`; return; }
        SL.toast('已保存', 'ok'); location.hash = `#/camps/${c.id}/lessons`;
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderCamps(view, parts = []) {
    if (parts[0] === 'new') return renderCampForm(view, null);
    if (parts[0] && parts[1] === 'edit') return renderCampForm(view, parts[0]);
    if (parts[0]) return renderCampDetail(view, parts[0], parts[1] || 'lessons');
    const data = await SL.api('/api/admin/camps');
    view.innerHTML = top('行动营', '固定开班期：课次 → 作业 → 学员提交 → 助教点评 → 结营结算', '<a class="btn btn-pink" href="#/camps/new">+ 新建行动营</a>') + `
      <div class="panel"><div class="panel-head"><h3>全部行动营</h3><span class="muted small">共 ${data.items.length} 个</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>行动营</th><th>状态</th><th>当前阶段</th><th>报名 / 开结营</th><th>报名人数</th><th>内容</th><th>价格</th><th>操作</th></tr></thead><tbody>
        ${data.items.map((c) => `<tr>
          <td>${c.id}</td>
          <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm" style="background:${esc(c.color || '#DCEBFF')}">${c.cover ? `<img src="${esc(c.cover)}" alt="">` : '🏕️'}</div><div><b>${esc(c.title)}</b><div class="muted small">${esc(c.slug)}</div></div></div></td>
          <td><span class="tag ${CAMP_STATUS[c.status][1]}">${CAMP_STATUS[c.status][0]}</span></td>
          <td><span class="tag tag-blue">${CAMP_PHASE[c.phase] || c.phase}</span></td>
          <td class="small">报名 ${SL.fmtTime(c.enroll_start_at)} ~ ${SL.fmtTime(c.enroll_end_at)}<br>开营 ${SL.fmtTime(c.start_at)} ~ 结营 ${SL.fmtTime(c.end_at)}</td>
          <td>${c.enrolled_count}${c.capacity ? ' / ' + c.capacity : ' / 不限'}</td>
          <td class="small">${c.lesson_count} 课次 · ${c.assignment_count} 作业</td>
          <td>${SL.money(c.price_cents)}${c.member_free ? '<div class="small"><span class="tag tag-yellow">会员免费</span></div>' : ''}</td>
          <td><div class="actions-cell">
            <a class="btn btn-sm btn-primary" href="#/camps/${c.id}/lessons">管理</a>
            <a class="btn btn-sm" href="#/camps/${c.id}/edit">编辑</a>
            <a class="btn btn-sm" href="/camp/${encodeURIComponent(c.slug)}" target="_blank">预览</a>
          </div></td></tr>`).join('') || emptyRow(9, '还没有行动营，点击右上角「新建行动营」')}
        </tbody></table></div></div>`;
  }

  async function renderCampDetail(view, campId, sub) {
    let c;
    try { c = await SL.api(`/api/admin/camps/${campId}`); }
    catch (e) { view.innerHTML = `<div class="empty card"><h3>行动营不存在</h3><a class="btn" href="#/camps">返回行动营列表</a></div>`; return; }
    const tabs = [['lessons', '📚 课次与作业'], ['students', '👥 学员'], ['submissions', '🌱 作业点评'], ['announcements', '📢 公告']];
    view.innerHTML = top(`${esc(c.title)}`, `#${c.id} · /camp/${esc(c.slug)} · 状态 ${CAMP_STATUS[c.status][0]} · ${CAMP_PHASE[c.phase] || c.phase} · ${c.enrolled_count}${c.capacity ? '/' + c.capacity : ''} 人`,
      `<button class="btn btn-sm" id="camp-settle">结算本营</button><a class="btn btn-sm" href="#/camps/${c.id}/edit">编辑信息</a><a class="btn btn-sm" href="#/camps">← 返回列表</a>`) + `
      <div class="tabs" style="margin-bottom:16px">${tabs.map(([k, label]) => `<a class="tab ${sub === k ? 'active' : ''}" href="#/camps/${c.id}/${k}" style="${sub === k ? '' : 'text-decoration:none'}">${label}</a>`).join('')}</div>
      <div id="camp-tab-body"><div class="skeleton" style="height:220px"></div></div>`;
    view.querySelector('#camp-settle').onclick = async (ev) => {
      if (!(await SL.confirm('结算本营', '将把已完成全部必做作业的有效学员标记为「已结业」，未完成必做作业的保持原状态；操作幂等，可重复执行。'))) return;
      ev.target.disabled = true;
      try {
        const r = await SL.api(`/api/admin/camps/${c.id}/settle`, { method: 'POST', body: {} });
        SL.toast(`结算完成：${r.completed} 人结业，${r.remaining} 人未结业`, 'ok'); route();
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
    const body = view.querySelector('#camp-tab-body');
    if (sub === 'students') return renderCampStudents(body, c);
    if (sub === 'submissions') return renderCampSubmissions(body, c);
    if (sub === 'announcements') return renderCampAnnouncements(body, c);
    return renderCampLessons(body, c);
  }

  async function renderCampLessons(body, camp) {
    const [ldata, courseData] = await Promise.all([
      SL.api(`/api/admin/camps/${camp.id}/lessons`),
      SL.api('/api/admin/courses?q='),
    ]);
    const lessons = ldata.items || [];
    const courses = courseData.items || [];
    state.courses = courses;

    function openLessonModal(lesson) {
      const isEdit = !!lesson;
      const d = lesson || { title: '', summary: '', content_md: '', start_at: null, course_id: null, chapter_id: null, link_url: '', link_label: '' };
      openAdminModal(`
        <div class="panel-head" style="border-bottom:1px solid #eee"><h3>${isEdit ? '编辑课次' : '新增课次'}</h3><button type="button" class="btn btn-sm" data-close>✕</button></div>
        <div style="padding:16px 18px;max-height:72vh;overflow:auto"><div class="form-grid">
          <div class="field full"><label class="req">课次标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="150"></div>
          <div class="field full"><label>一句话摘要</label><input class="input" name="summary" value="${esc(d.summary || '')}" maxlength="300"></div>
          <div class="field"><label>开始时间（选填）</label><input class="input" name="start_at" type="datetime-local" value="${toLocalInput(d.start_at)}"></div>
          <div class="field"><label>关联站内课程（选填）</label><select class="input" name="course_id"><option value="">不关联</option>${courses.map((x) => `<option value="${x.id}" ${String(d.course_id || '') === String(x.id) ? 'selected' : ''}>${esc(x.title)}</option>`).join('')}</select></div>
          <div class="field"><label>关联章节（选填）</label><select class="input" name="chapter_id"><option value="">不指定章节</option></select></div>
          <div class="field"><label>外部链接（选填）</label><input class="input" name="link_url" value="${esc(d.link_url || '')}" placeholder="https://..."></div>
          <div class="field"><label>链接文字</label><input class="input" name="link_label" value="${esc(d.link_label || '')}" placeholder="如：打开资料"></div>
          <div class="field full"><label>课次内容（支持 Markdown）</label><textarea class="input" name="content_md" style="min-height:150px">${esc(d.content_md || '')}</textarea></div>
        </div></div>
        <div style="display:flex;justify-content:flex-end;gap:10px;padding:12px 18px;border-top:1px solid #eee"><button type="button" class="btn" data-close>取消</button><button type="button" class="btn btn-pink" id="m-save">${isEdit ? '保存修改' : '创建课次'}</button></div>`, (m, close) => {
        const courseSel = m.querySelector('[name="course_id"]');
        const chapterSel = m.querySelector('[name="chapter_id"]');
        let chapters = [];
        async function loadChapters() {
          chapterSel.innerHTML = '<option value="">不指定章节</option>';
          chapters = [];
          if (!courseSel.value) return;
          try { chapters = (await SL.api(`/api/admin/courses/${courseSel.value}/chapters`)).items || []; } catch (e) {}
          const cur = (d.chapter_id != null && String(d.course_id) === String(courseSel.value)) ? String(d.chapter_id) : '';
          chapterSel.innerHTML = '<option value="">不指定章节</option>' + chapters.map((ch) => `<option value="${ch.id}" ${String(cur) === String(ch.id) ? 'selected' : ''}>${esc(ch.title)}</option>`).join('');
        }
        courseSel.onchange = () => { d.chapter_id = null; loadChapters(); };
        loadChapters();
        m.querySelector('#m-save').onclick = async (ev) => {
          const g = (n) => m.querySelector(`[name="${n}"]`).value;
          if (!g('title').trim()) return SL.toast('课次标题不能为空', 'err');
          const payload = {
            title: g('title').trim(), summary: g('summary').trim(), content_md: g('content_md'),
            start_at: g('start_at') ? fromLocalInput(g('start_at')) : null,
            course_id: g('course_id') || null, chapter_id: g('chapter_id') || null,
            link_url: g('link_url').trim() || null, link_label: g('link_label').trim() || null,
          };
          ev.target.disabled = true;
          try {
            if (isEdit) await SL.api(`/api/admin/lessons/${lesson.id}`, { method: 'PATCH', body: payload });
            else await SL.api(`/api/admin/camps/${camp.id}/lessons`, { method: 'POST', body: payload });
            close(); SL.toast(isEdit ? '已保存' : '课次已创建', 'ok'); renderCampLessons(body, camp);
          } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
        };
      });
    }

    function openAssignmentModal(assignment, defaultLessonId) {
      const isEdit = !!assignment;
      const d = assignment || { title: '', description_md: '', deliverable_hint: '', due_at: null, required: true, lesson_id: defaultLessonId };
      openAdminModal(`
        <div class="panel-head" style="border-bottom:1px solid #eee"><h3>${isEdit ? '编辑作业' : '新增作业'}</h3><button type="button" class="btn btn-sm" data-close>✕</button></div>
        <div style="padding:16px 18px;max-height:72vh;overflow:auto"><div class="form-grid">
          <div class="field full"><label class="req">所属课次</label><select class="input" name="lesson_id">${lessons.map((l) => `<option value="${l.id}" ${String(d.lesson_id) === String(l.id) ? 'selected' : ''}>${esc(l.title)}</option>`).join('')}</select></div>
          <div class="field full"><label class="req">作业标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="150"></div>
          <div class="field"><label>是否必做</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="required" ${d.required ? 'checked' : ''}> 必做作业（完成全部必做方可结业）</label></div>
          <div class="field"><label>截止时间（选填）</label><input class="input" name="due_at" type="datetime-local" value="${toLocalInput(d.due_at)}"></div>
          <div class="field full"><label>作业说明（支持 Markdown）</label><textarea class="input" name="description_md" style="min-height:140px" placeholder="作业要求、步骤、参考思路…">${esc(d.description_md || '')}</textarea></div>
          <div class="field full"><label>提交要求提示</label><input class="input" name="deliverable_hint" value="${esc(d.deliverable_hint || '')}" maxlength="500" placeholder="如：文字说明 + 截图，或附上作品链接"></div>
        </div></div>
        <div style="display:flex;justify-content:flex-end;gap:10px;padding:12px 18px;border-top:1px solid #eee"><button type="button" class="btn" data-close>取消</button><button type="button" class="btn btn-pink" id="m-save">${isEdit ? '保存修改' : '创建作业'}</button></div>`, (m, close) => {
        m.querySelector('#m-save').onclick = async (ev) => {
          const g = (n) => m.querySelector(`[name="${n}"]`).value;
          if (!g('title').trim()) return SL.toast('作业标题不能为空', 'err');
          const payload = {
            lesson_id: parseInt(g('lesson_id'), 10), title: g('title').trim(), description_md: g('description_md'),
            deliverable_hint: g('deliverable_hint').trim(), due_at: g('due_at') ? fromLocalInput(g('due_at')) : null,
            required: !!m.querySelector('[name="required"]').checked,
          };
          ev.target.disabled = true;
          try {
            if (isEdit) await SL.api(`/api/admin/assignments/${assignment.id}`, { method: 'PATCH', body: payload });
            else await SL.api(`/api/admin/camps/${camp.id}/assignments`, { method: 'POST', body: payload });
            close(); SL.toast(isEdit ? '已保存' : '作业已创建', 'ok'); renderCampLessons(body, camp);
          } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
        };
      });
    }

    function paint() {
      const flatIds = lessons.flatMap((l) => (l.assignments || []).map((a) => a.id));
      body.innerHTML = `<div class="panel"><div class="panel-head"><h3>课次与作业</h3><div class="row"><button class="btn btn-sm btn-pink" id="add-lesson">+ 新增课次</button></div></div>
        <div style="padding:12px 16px;display:flex;flex-direction:column;gap:12px">
        ${lessons.length ? lessons.map((l, idx) => `
          <div style="border:1px solid #E5E7EB;border-radius:10px;padding:12px 14px;background:#fff">
            <div class="row between" style="align-items:flex-start;gap:10px;flex-wrap:wrap">
              <div><b>${String(idx + 1).padStart(2, '0')} · ${esc(l.title)}</b>
                <div class="muted small">${l.start_at ? SL.fmtTime(l.start_at) : '不限定时间'}${l.course ? ` · 课程：${esc(l.course.title)}` : ''}${l.link_url ? ` · 链接：${esc(l.link_label || l.link_url)}` : ''}</div>
              </div>
              <div class="actions-cell">
                <button class="btn btn-sm" data-move-lesson="${l.id}" data-dir="-1" ${idx === 0 ? 'disabled' : ''}>↑</button>
                <button class="btn btn-sm" data-move-lesson="${l.id}" data-dir="1" ${idx === lessons.length - 1 ? 'disabled' : ''}>↓</button>
                <button class="btn btn-sm" data-edit-lesson="${l.id}">编辑</button>
                <button class="btn btn-sm btn-primary" data-add-assign="${l.id}">+ 作业</button>
                <button class="btn btn-sm link-danger" data-del-lesson="${l.id}">删除</button>
              </div>
            </div>
            ${(l.assignments || []).length ? `<div style="margin-top:10px;display:flex;flex-direction:column;gap:6px">${l.assignments.map((a, ai) => {
              return `<div class="row between" style="gap:8px;flex-wrap:wrap;padding:7px 10px;border-radius:8px;background:#F8F9FB">
                <div><span class="tag ${a.required ? 'tag-yellow' : 'tag-gray'}">${a.required ? '必做' : '选做'}</span> <b>${esc(a.title)}</b>
                  <span class="muted small">${a.due_at ? `截止 ${SL.fmtTime(a.due_at)}` : '不限截止时间'}</span></div>
                <div class="actions-cell">
                  <button class="btn btn-sm" data-move-assign="${a.id}" data-lesson="${l.id}" data-dir="-1" ${ai === 0 ? 'disabled' : ''}>↑</button>
                  <button class="btn btn-sm" data-move-assign="${a.id}" data-lesson="${l.id}" data-dir="1" ${ai === l.assignments.length - 1 ? 'disabled' : ''}>↓</button>
                  <button class="btn btn-sm" data-edit-assign="${a.id}">编辑</button>
                  <button class="btn btn-sm link-danger" data-del-assign="${a.id}">删除</button>
                </div></div>`;
            }).join('')}</div>` : '<div class="muted small" style="margin-top:8px">暂无作业</div>'}
          </div>`).join('') : '<div class="empty"><h3>还没有课次</h3><p class="muted">先新增课次，再为课次配置作业。</p></div>'}
        </div></div>`;
      body.querySelector('#add-lesson').onclick = () => openLessonModal(null);
      body.querySelectorAll('[data-edit-lesson]').forEach((b) => b.onclick = () => openLessonModal(lessons.find((x) => String(x.id) === b.dataset.editLesson)));
      body.querySelectorAll('[data-del-lesson]').forEach((b) => b.onclick = async () => {
        if (!(await SL.confirm('删除课次', '课次下有作业时不能删除，请先删除作业。确定删除该课次？'))) return;
        try { await SL.api(`/api/admin/lessons/${b.dataset.delLesson}`, { method: 'DELETE' }); SL.toast('已删除', 'ok'); renderCampLessons(body, camp); }
        catch (e) { SL.toast(e.message, 'err'); }
      });
      body.querySelectorAll('[data-add-assign]').forEach((b) => b.onclick = () => openAssignmentModal(null, Number(b.dataset.addAssign)));
      body.querySelectorAll('[data-edit-assign]').forEach((b) => b.onclick = () => {
        let target = null; lessons.forEach((l) => (l.assignments || []).forEach((a) => { if (String(a.id) === b.dataset.editAssign) target = a; }));
        if (target) openAssignmentModal(target, target.lesson_id);
      });
      body.querySelectorAll('[data-del-assign]').forEach((b) => b.onclick = async () => {
        if (!(await SL.confirm('删除作业', '该作业已有学员提交时不能删除。确定删除？'))) return;
        try { await SL.api(`/api/admin/assignments/${b.dataset.delAssign}`, { method: 'DELETE' }); SL.toast('已删除', 'ok'); renderCampLessons(body, camp); }
        catch (e) { SL.toast(e.message, 'err'); }
      });
      body.querySelectorAll('[data-move-lesson]').forEach((b) => b.onclick = async () => {
        const i = lessons.findIndex((x) => String(x.id) === b.dataset.moveLesson);
        const j = i + Number(b.dataset.dir);
        if (i < 0 || j < 0 || j >= lessons.length) return;
        const ids = lessons.map((x) => x.id);
        [ids[i], ids[j]] = [ids[j], ids[i]];
        try { await SL.api(`/api/admin/camps/${camp.id}/lessons/reorder`, { method: 'POST', body: { ids } }); renderCampLessons(body, camp); }
        catch (e) { SL.toast(e.message, 'err'); }
      });
      body.querySelectorAll('[data-move-assign]').forEach((b) => b.onclick = async () => {
        const le = lessons.find((x) => String(x.id) === b.dataset.lesson);
        if (!le) return;
        const arr = (le.assignments || []).slice();
        const i = arr.findIndex((x) => String(x.id) === b.dataset.moveAssign);
        const j = i + Number(b.dataset.dir);
        if (i < 0 || j < 0 || j >= arr.length) return;
        [arr[i], arr[j]] = [arr[j], arr[i]];
        le.assignments = arr;
        const ids = lessons.flatMap((l) => (l.assignments || []).map((a) => a.id));
        try { await SL.api(`/api/admin/camps/${camp.id}/assignments/reorder`, { method: 'POST', body: { ids } }); renderCampLessons(body, camp); }
        catch (e) { SL.toast(e.message, 'err'); }
      });
    }
    body._campPaint = paint;
    paint();
  }

  async function renderCampStudents(body, camp) {
    let data;
    try { data = await SL.api(`/api/admin/camps/${camp.id}/enrollments`); }
    catch (e) { body.innerHTML = `<div class="empty card">${esc(e.message)}</div>`; return; }
    const list = data.items || [];
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>学员名单（${data.enrolled_count}${camp.capacity ? ' / ' + camp.capacity : ''}）</h3><div class="row"><button class="btn btn-sm btn-pink" id="add-stu">+ 添加学员</button></div></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>学员</th><th>手机号</th><th>来源</th><th>状态</th><th>加入时间</th><th>必修进度</th><th>备注</th><th>操作</th></tr></thead><tbody>
      ${list.length ? list.map((e) => `<tr>
        <td><b>${esc(e.user ? e.user.nickname : '#' + e.user_id)}</b> <span class="muted small">#${e.user_id}</span></td>
        <td class="small">${esc((e.user && e.user.phone) || '-')}</td>
        <td><span class="tag tag-blue">${ENROLL_SOURCE[e.source] || esc(e.source)}</span></td>
        <td><span class="tag ${(ENROLL_STATUS[e.status] || ['未知', 'tag-gray'])[1]}">${(ENROLL_STATUS[e.status] || ['未知', 'tag-gray'])[0]}</span></td>
        <td class="small">${SL.fmtTime(e.joined_at)}${e.completed_at ? `<br>结业 ${SL.fmtTime(e.completed_at)}` : ''}</td>
        <td>${e.done_required} / ${e.total_required}</td>
        <td class="small">${esc(e.remark || '-')}</td>
        <td><div class="actions-cell">${e.status !== 'cancelled' ? `<button class="btn btn-sm link-danger" data-cancel-enr="${e.id}">取消报名</button>` : '<span class="muted small">-</span>'}</div></td>
      </tr>`).join('') : emptyRow(8, '还没有学员报名')}
      </tbody></table></div></div>`;
    body.querySelector('#add-stu').onclick = () => {
      openAdminModal(`
        <div class="panel-head" style="border-bottom:1px solid #eee"><h3>添加学员（后台手动开通）</h3><button type="button" class="btn btn-sm" data-close>✕</button></div>
        <div style="padding:16px 18px">
          <div class="row" style="gap:8px"><input class="input" id="stu-q" placeholder="输入昵称 / 手机号 / 邮箱搜索用户" style="flex:1"><button class="btn btn-primary" id="stu-search" type="button">搜索</button></div>
          <div id="stu-results" style="margin-top:12px;display:flex;flex-direction:column;gap:6px"><div class="muted small">输入关键字后点击搜索</div></div>
        </div>`, (m, close) => {
        async function search() {
          const q = m.querySelector('#stu-q').value.trim();
          const res = m.querySelector('#stu-results');
          if (!q) { res.innerHTML = '<div class="muted small">请输入搜索关键字</div>'; return; }
          res.innerHTML = '<div class="muted small">搜索中…</div>';
          try {
            const r = await SL.api('/api/admin/users?q=' + encodeURIComponent(q) + '&limit=20');
            const us = r.items || [];
            res.innerHTML = us.length ? us.map((u) => `<div class="row between" style="padding:8px 10px;border:1px solid #eee;border-radius:8px;gap:8px">
              <div><b>${esc(u.nickname)}</b> <span class="muted small">#${u.id} · ${esc(u.phone || '')}</span></div>
              <button class="btn btn-sm btn-pink" data-add-uid="${u.id}" type="button">添加到本营</button></div>`).join('') : '<div class="muted small">没有找到匹配用户</div>';
            res.querySelectorAll('[data-add-uid]').forEach((b) => b.onclick = async () => {
              b.disabled = true;
              try {
                await SL.api(`/api/admin/camps/${camp.id}/enrollments`, { method: 'POST', body: { user_id: Number(b.dataset.addUid) } });
                close(); SL.toast('已添加学员', 'ok'); route();
              } catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
            });
          } catch (e) { res.innerHTML = `<div class="muted small">${esc(e.message)}</div>`; }
        }
        m.querySelector('#stu-search').onclick = search;
        m.querySelector('#stu-q').onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); search(); } };
      });
    };
    body.querySelectorAll('[data-cancel-enr]').forEach((b) => b.onclick = async () => {
      if (!(await SL.confirm('取消报名', '取消后该学员将无法进入营内；不会自动退款。确定取消该学员报名？'))) return;
      try { await SL.api(`/api/admin/enrollments/${b.dataset.cancelEnr}`, { method: 'DELETE' }); SL.toast('已取消报名', 'ok'); route(); }
      catch (e) { SL.toast(e.message, 'err'); }
    });
  }

  async function renderCampSubmissions(body, camp) {
    let data;
    try { data = await SL.api(`/api/admin/camps/${camp.id}/submissions`); }
    catch (e) { body.innerHTML = `<div class="empty card">${esc(e.message)}</div>`; return; }
    const list = data.items || [];
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>作业提交（${list.length}）</h3><span class="muted small">点评后会展示在作业广场；精选会出现在「精选」筛选</span></div>
      <div style="padding:12px 16px;display:flex;flex-direction:column;gap:10px">
      ${list.length ? list.map((s) => `<div style="border:1px solid #E5E7EB;border-radius:10px;padding:12px 14px">
        <div class="row between" style="gap:8px;flex-wrap:wrap">
          <div><b>${esc(s.user)}</b> <span class="muted small">#${s.user_id} · ${esc(s.lesson_title)} / ${esc(s.assignment_title)} · ${SL.fmtTime(s.updated_at || s.created_at)}</span>
            ${s.is_late ? ' <span class="tag tag-orange">迟交</span>' : ''}${s.is_featured ? ' <span class="tag tag-yellow">精选</span>' : ''}</div>
          <button class="btn btn-sm btn-primary" data-review="${s.id}">点评 / 精选</button>
        </div>
        <div style="margin-top:8px;white-space:pre-wrap;font-size:13.5px">${esc(s.content)}</div>
        ${(s.images || []).length ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">${s.images.map((u) => `<a href="${esc(u)}" target="_blank" rel="noopener"><img src="${esc(u)}" style="width:64px;height:64px;object-fit:cover;border-radius:8px;border:1px solid #eee"></a>`).join('')}</div>` : ''}
        ${s.link_url ? `<div style="margin-top:6px"><a class="small" href="${esc(s.link_url)}" target="_blank" rel="noopener" style="color:#2E7CF6;text-decoration:underline">${esc(s.link_url)}</a></div>` : ''}
        ${s.mentor_comment ? `<div style="margin-top:8px;padding:8px 10px;border-radius:8px;background:#FFF6C9;font-size:13px"><b>助教点评：</b>${esc(s.mentor_comment)}</div>` : ''}
      </div>`).join('') : '<div class="empty"><h3>还没有学员提交作业</h3></div>'}
      </div></div>`;
    body.querySelectorAll('[data-review]').forEach((b) => b.onclick = () => {
      const s = list.find((x) => String(x.id) === b.dataset.review);
      if (!s) return;
      openAdminModal(`
        <div class="panel-head" style="border-bottom:1px solid #eee"><h3>点评作业 · ${esc(s.user)} · ${esc(s.assignment_title)}</h3><button type="button" class="btn btn-sm" data-close>✕</button></div>
        <div style="padding:16px 18px">
          <div style="padding:10px 12px;background:#F8F9FB;border-radius:8px;white-space:pre-wrap;font-size:13.5px;max-height:180px;overflow:auto">${esc(s.content)}</div>
          <div class="field" style="margin-top:12px"><label>助教点评</label><textarea class="input" id="rv-comment" style="min-height:120px" placeholder="写一段点评，学员和作业广场都能看到…">${esc(s.mentor_comment || '')}</textarea></div>
          <label class="switch" style="padding-top:8px"><input type="checkbox" id="rv-featured" ${s.is_featured ? 'checked' : ''}> 设为精选作业（展示在作业广场「精选」）</label>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:10px;padding:12px 18px;border-top:1px solid #eee"><button type="button" class="btn" data-close>取消</button><button type="button" class="btn btn-pink" id="rv-save">保存点评</button></div>`, (m, close) => {
        m.querySelector('#rv-save').onclick = async (ev) => {
          ev.target.disabled = true;
          try {
            await SL.api(`/api/admin/submissions/${s.id}`, { method: 'PATCH', body: {
              mentor_comment: m.querySelector('#rv-comment').value.trim(), is_featured: m.querySelector('#rv-featured').checked,
            } });
            close(); SL.toast('点评已保存', 'ok'); route();
          } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
        };
      });
    });
  }

  async function renderCampAnnouncements(body, camp) {
    let data;
    try { data = await SL.api(`/api/admin/camps/${camp.id}/announcements`); }
    catch (e) { body.innerHTML = `<div class="empty card">${esc(e.message)}</div>`; return; }
    const list = data.items || [];
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>营内公告</h3><div class="row"><button class="btn btn-sm btn-pink" id="add-ann">+ 发布公告</button></div></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>标题</th><th>状态</th><th>置顶</th><th>发布时间</th><th>操作</th></tr></thead><tbody>
      ${list.length ? list.map((a) => `<tr>
        <td><b>${esc(a.title)}</b><div class="muted small" style="max-width:520px;white-space:pre-wrap">${esc((a.content_md || '').slice(0, 120))}</div></td>
        <td><span class="tag ${a.status === 'published' ? 'tag-green' : 'tag-gray'}">${a.status === 'published' ? '已发布' : '草稿'}</span></td>
        <td>${a.pinned ? '<span class="tag tag-yellow">置顶</span>' : '-'}</td>
        <td class="small">${a.published_at ? SL.fmtTime(a.published_at) : '-'}</td>
        <td><div class="actions-cell"><button class="btn btn-sm" data-edit-ann="${a.id}">编辑</button><button class="btn btn-sm link-danger" data-del-ann="${a.id}">删除</button></div></td>
      </tr>`).join('') : emptyRow(5, '还没有公告')}
      </tbody></table></div></div>`;
    function openAnnModal(a) {
      const isEdit = !!a;
      const d = a || { title: '', content_md: '', pinned: false, status: 'published' };
      openAdminModal(`
        <div class="panel-head" style="border-bottom:1px solid #eee"><h3>${isEdit ? '编辑公告' : '发布公告'}</h3><button type="button" class="btn btn-sm" data-close>✕</button></div>
        <div style="padding:16px 18px"><div class="form-grid">
          <div class="field full"><label class="req">公告标题</label><input class="input" id="ann-title" value="${esc(d.title)}" maxlength="150"></div>
          <div class="field full"><label>公告内容（支持 Markdown）</label><textarea class="input" id="ann-content" style="min-height:160px">${esc(d.content_md || '')}</textarea></div>
          <div class="field"><label>状态</label><select class="input" id="ann-status">${opt('published', '立即发布', d.status)}${opt('draft', '草稿', d.status)}</select></div>
          <div class="field"><label>置顶</label><label class="switch" style="padding-top:6px"><input type="checkbox" id="ann-pinned" ${d.pinned ? 'checked' : ''}> 在营内公告区置顶</label></div>
        </div></div>
        <div style="display:flex;justify-content:flex-end;gap:10px;padding:12px 18px;border-top:1px solid #eee"><button type="button" class="btn" data-close>取消</button><button type="button" class="btn btn-pink" id="ann-save">${isEdit ? '保存修改' : '发布'}</button></div>`, (m, close) => {
        m.querySelector('#ann-save').onclick = async (ev) => {
          const title = m.querySelector('#ann-title').value.trim();
          if (!title) return SL.toast('标题不能为空', 'err');
          const payload = { title, content_md: m.querySelector('#ann-content').value, status: m.querySelector('#ann-status').value, pinned: m.querySelector('#ann-pinned').checked };
          ev.target.disabled = true;
          try {
            if (isEdit) await SL.api(`/api/admin/announcements/${a.id}`, { method: 'PATCH', body: payload });
            else await SL.api(`/api/admin/camps/${camp.id}/announcements`, { method: 'POST', body: payload });
            close(); SL.toast('已保存', 'ok'); route();
          } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
        };
      });
    }
    body.querySelector('#add-ann').onclick = () => openAnnModal(null);
    body.querySelectorAll('[data-edit-ann]').forEach((b) => b.onclick = () => openAnnModal(list.find((x) => String(x.id) === b.dataset.editAnn)));
    body.querySelectorAll('[data-del-ann]').forEach((b) => b.onclick = async () => {
      if (!(await SL.confirm('删除公告', '确定删除这条公告？'))) return;
      try { await SL.api(`/api/admin/announcements/${b.dataset.delAnn}`, { method: 'DELETE' }); SL.toast('已删除', 'ok'); route(); }
      catch (e) { SL.toast(e.message, 'err'); }
    });
  }

  /* ====================================================================== 路由 */
  const PAGES = {
    overview: { nav: 'overview', render: renderOverview },
    courses: { nav: 'courses', render: renderCourses },
    camps: { nav: 'camps', render: renderCamps },
    resources: { nav: 'resources', render: renderResources },
    skills: { nav: 'skills', render: renderSkills },
    projects: { nav: 'projects', render: renderProjects },
    posts: { nav: 'posts', render: renderPosts },
    beans: { nav: 'beans', render: renderBeans },
    orders: { nav: 'orders', render: renderOrders },
    members: { nav: 'members', render: renderMembers },
    users: { nav: 'users', render: renderUsers },
    settings: { nav: 'settings', render: renderSettings },
  };

  async function route() {
    if (!state.me) return;
    const raw = location.hash.replace(/^#\/?/, '') || 'overview';
    // 兼容旧菜单 hash 链接：会员等级/权益配置/会员记录 → 会员管理对应 Tab；在线终端 → 用户管理内入口
    const ALIAS = { 'member-levels': 'members/levels', 'member-entitlements': 'members/entitlements', memberships: 'members', sessions: 'users/sessions' };
    const first = raw.split('/')[0];
    if (ALIAS[first]) { location.replace('#/' + ALIAS[first]); return; }
    const parts = raw.split('/');
    const key = PAGES[parts[0]] ? parts[0] : 'overview';
    const def = PAGES[key];
    shell._contentOpen = undefined;
    const view = shell(def.nav);
    view.innerHTML = '<div class="skeleton" style="height:120px"></div><div class="skeleton" style="height:280px;margin-top:16px"></div>';
    try { await def.render(view, parts.slice(1)); }
    catch (e) {
      if (e.status === 401 || e.status === 403) view.innerHTML = `<div class="empty card"><h3>没有管理权限</h3><p class="muted">${esc(e.message)}</p><a class="btn btn-primary" href="/">返回前台</a></div>`;
      else view.innerHTML = `<div class="empty card"><h3>加载失败</h3><p class="muted">${esc(e.message)}</p><button class="btn" onclick="location.reload()">重试</button></div>`;
    }
  }

  document.addEventListener('DOMContentLoaded', async () => {
    let me = null;
    try { const d = await SL.api('/api/auth/me'); me = d.user; SL.site = d.site || null; SL.setTitle('管理后台'); } catch (e) { me = null; }
    if (!me) {
      root.innerHTML = `<div class="container" style="padding-top:90px;text-align:center"><div class="card pad" style="max-width:460px;margin:0 auto"><div style="font-size:40px">🔐</div><h2 style="margin:8px 0">请先登录管理员账号</h2><p class="muted">管理后台使用 ShortcutSSO 登录。</p><a class="btn btn-pink" href="/login?next=${encodeURIComponent('/admin')}">去登录</a></div></div>`;
      return;
    }
    if (me.role !== 'admin') {
      root.innerHTML = `<div class="container" style="padding-top:90px;text-align:center"><div class="card pad" style="max-width:460px;margin:0 auto"><div style="font-size:40px">🚫</div><h2 style="margin:8px 0">当前账号不是管理员</h2><p class="muted">${esc(me.nickname)} · 系统首个登录的账号自动成为管理员，其他账号为学员。</p><a class="btn" href="/">返回前台</a></div></div>`;
      return;
    }
    state.me = me;
    window.addEventListener('hashchange', route);
    route();
  });
})();