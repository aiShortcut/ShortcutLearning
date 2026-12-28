/* ShortcutLearning 管理后台（hash 路由，无依赖） */
(function () {
  const root = document.getElementById('admin-root');
  const esc = SL.esc;
  const PAGE_SIZE = 20;
  const state = { me: null, courses: [], skills: [] };

  const COURSE_STATUS = { draft: ['草稿', 'tag-gray'], on: ['已上架', 'tag-green'], off: ['已下架', 'tag-orange'] };
  const RES_STATUS = { draft: ['草稿', 'tag-gray'], on: ['已上架', 'tag-green'], off: ['已下架', 'tag-orange'] };
  const SKILL_STATUS = { draft: ['未发布', 'tag-gray'], published: ['已发布', 'tag-green'] };
  const PROJECT_STATUS = { published: ['已上线', 'tag-green'], hidden: ['已下线', 'tag-gray'] };
  const POST_STATUS = { draft: ['草稿', 'tag-gray'], published: ['已发布', 'tag-green'] };
  const ORDER_STATUS = { 0: ['待支付', 'tag-yellow'], 1: ['已支付', 'tag-green'], 2: ['已退款', 'tag-gray'], 3: ['已关闭', 'tag-gray'] };
  const BIZ = { register: '注册赠送', checkin: '每日签到', resource_unlock: '解锁资源', skill_unlock: '解锁技能包', admin_adjust: '管理员调整' };
  const ROLE = { admin: '管理员', user: '学员' };

  /* 左侧导航：平铺一级菜单（不分组） */
  const NAV = [
    ['overview', '📊 概览'], ['courses', '📚 课程管理'], ['resources', '📦 资源管理'],
    ['skills', '🔌 技能包'], ['posts', '📝 博客文章'], ['projects', '🧭 项目生态'],
    ['orders', '🧾 订单管理'], ['users', '👥 用户管理'], ['beans', '🫘 效率豆'],
    ['settings', '⚙️ 站点设置'],
  ];

  function shell(active) {
    root.innerHTML = `<div class="admin-shell">
      <aside class="admin-side">
        <a class="brand" href="/" title="返回前台"><span class="logo"><img src="/assets/img/ai-logo.png" alt="AI快捷键"></span>ShortcutLearning</a>
        ${NAV.map(([k, label]) => `<a class="nav-item ${active === k ? 'active' : ''}" href="#/${k}">${label}</a>`).join('')}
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
    return document.getElementById('admin-view');
  }
  function top(title, sub, actions) {
    return `<div class="admin-top"><div><h1>${title}</h1>${sub ? `<div class="sub">${sub}</div>` : ''}</div><div class="row">${actions || ''}</div></div>`;
  }
  const opt = (v, label, cur) => `<option value="${esc(v)}" ${String(cur) === String(v) ? 'selected' : ''}>${esc(label)}</option>`;
  const emptyRow = (cols, text) => `<tr><td colspan="${cols}" class="muted center" style="padding:30px">${text}</td></tr>`;
  const boolTag = (ok, yes = '是', no = '否') => (ok ? `<span class="tag tag-green">${yes}</span>` : `<span class="tag tag-gray">${no}</span>`);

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
  function courseModal(c) {
    const isEdit = !!c;
    const d = c || { title: '', type: 'video', price_cents: 0, valid_days: 0, trial_seconds: 180, trial_chapters: 1, skill_id: null, sort: 0, cover: '', intro: '', status: 'draft' };
    const m = SL.modal(`<h3>${isEdit ? '编辑课程' : '新建课程'}</h3>
      <div class="form-grid">
        <div class="field full"><label class="req">课程标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="150"></div>
        <div class="field"><label class="req">课程类型</label><select class="input" name="type" ${isEdit ? 'disabled' : ''}>${opt('video', '视频课程', d.type)}${opt('article', '图文课程', d.type)}</select><span class="hint">${isEdit ? '创建后不可修改类型' : '创建后不可修改'}</span></div>
        <div class="field"><label>售价（元）</label><input class="input" name="price_yuan" type="number" min="0" step="0.01" value="${d.price_cents ? (d.price_cents / 100).toFixed(2) : '0'}"><span class="hint">填 0 为免费课程，领取时直接开通</span></div>
        <div class="field"><label>有效期（天）</label><input class="input" name="valid_days" type="number" min="0" value="${d.valid_days}"><span class="hint">0 = 永久有效</span></div>
        <div class="field"><label>试看秒数（视频课）</label><input class="input" name="trial_seconds" type="number" min="0" value="${d.trial_seconds}"><span class="hint">按章节顺序累计，默认 180 秒（3 分钟）</span></div>
        <div class="field"><label>试读章数（图文课）</label><input class="input" name="trial_chapters" type="number" min="0" value="${d.trial_chapters}"><span class="hint">未购可免费读前 N 章</span></div>
        <div class="field"><label>关联技能包</label><select class="input" name="skill_id"><option value="">不关联</option>${state.skills.map((s) => opt(s.id, s.name + (s.status === 'published' ? '' : '（未发布）'), d.skill_id == null ? '' : d.skill_id)).join('')}</select></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort}"></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['draft', 'on', 'off'].map((k) => opt(k, COURSE_STATUS[k][0], d.status)).join('')}</select></div>
        <div class="field full"><label>封面图</label>
          <div class="upload-line"><div class="thumb-sm" id="cover-prev">${d.cover ? `<img src="${esc(d.cover)}" alt="">` : '🖼'}</div>
            <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" id="cover-file"><span class="file-name" id="cover-name">${d.cover ? '已设置' : '支持 png / jpg / webp / gif，建议 16:10'}</span>
            <button class="btn btn-sm" type="button" id="cover-clear">清空</button></div>
          <input type="hidden" name="cover" value="${esc(d.cover || '')}"></div>
        <div class="field full"><label>课程介绍（支持 Markdown）</label><textarea class="input" name="intro" style="min-height:130px">${esc(d.intro || '')}</textarea></div>
      </div>
      <div class="actions"><button class="btn" data-x="cancel">取消</button><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建课程'}</button></div>`);
    bindImageUpload(m, { fileSel: '#cover-file', hiddenName: 'cover', previewSel: '#cover-prev', nameSel: '#cover-name' });
    m.querySelector('#cover-clear').onclick = () => { m.querySelector('[name="cover"]').value = ''; m.querySelector('#cover-prev').innerHTML = '🖼'; m.querySelector('#cover-name').textContent = '已清空'; };
    m.querySelector('[data-x="cancel"]').onclick = () => m.remove();
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const priceYuan = parseFloat(g('price_yuan') || '0');
      if (!g('title').trim()) return SL.toast('课程标题不能为空', 'err');
      if (isNaN(priceYuan) || priceYuan < 0) return SL.toast('售价不合法', 'err');
      const payload = {
        title: g('title').trim(), price_cents: Math.round(priceYuan * 100),
        valid_days: parseInt(g('valid_days') || '0', 10), trial_seconds: parseInt(g('trial_seconds') || '0', 10),
        trial_chapters: parseInt(g('trial_chapters') || '0', 10), skill_id: g('skill_id') || null,
        sort: parseInt(g('sort') || '0', 10), status: g('status'), cover: g('cover') || null, intro: g('intro'),
      };
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/courses/${c.id}`, { method: 'PATCH', body: payload });
        else { payload.type = g('type'); await SL.api('/api/admin/courses', { method: 'POST', body: payload }); }
        m.remove(); SL.toast(isEdit ? '已保存' : '课程已创建', 'ok'); route();
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderCourses(view, parts) {
    if (parts[0] && parts[1] === 'chapters') return renderChapters(view, parts[0]);
    state.skills = (await SL.api('/api/admin/skills')).items;
    const q = state.courseQ || '';
    const data = await SL.api('/api/admin/courses?q=' + encodeURIComponent(q));
    state.courses = data.items;
    view.innerHTML = top('课程管理', '课程 ID 永不复用；编辑只改字段，已购用户的订单快照不受影响', '<button class="btn btn-pink" id="new-course">+ 新建课程</button>') + `
      <div class="panel"><div class="panel-head">
        <div class="row"><input class="input" id="course-q" placeholder="搜索课程标题" value="${esc(q)}" style="max-width:240px;padding:8px 12px"><button class="btn btn-sm" id="course-search">搜索</button></div>
        <span class="muted small">共 ${data.items.length} 门</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>课程</th><th>类型</th><th>价格</th><th>有效期</th><th>试看</th><th>章节</th><th>关联技能包</th><th>状态</th><th>排序</th><th>操作</th></tr></thead><tbody>
        ${data.items.map((c) => `<tr>
          <td>${c.id}</td>
          <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm">${c.cover ? `<img src="${esc(c.cover)}" alt="">` : (c.type === 'article' ? '📖' : '🎬')}</div><b>${esc(c.title)}</b></div></td>
          <td><span class="tag ${c.type === 'article' ? 'tag-purple' : 'tag-blue'}">${c.type === 'article' ? '图文' : '视频'}</span></td>
          <td>${SL.money(c.price_cents)}</td>
          <td>${c.valid_days > 0 ? c.valid_days + ' 天' : '永久'}</td>
          <td class="small">${c.type === 'article' ? '前 ' + c.trial_chapters + ' 章' : c.trial_seconds + ' 秒'}</td>
          <td>${c.chapters}</td>
          <td class="small">${c.skill ? esc(c.skill.name) : '<span class="muted">-</span>'}</td>
          <td><span class="tag ${COURSE_STATUS[c.status][1]}">${COURSE_STATUS[c.status][0]}</span></td>
          <td>${c.sort}</td>
          <td><div class="actions-cell">
            <button class="btn btn-sm" data-edit="${c.id}">编辑</button>
            <a class="btn btn-sm" href="#/courses/${c.id}/chapters">章节</a>
            ${c.status === 'on' ? `<button class="btn btn-sm" data-status="${c.id}" data-to="off">下架</button>` : `<button class="btn btn-sm btn-primary" data-status="${c.id}" data-to="on">上架</button>`}
            <a class="btn btn-sm" href="/course/${c.id}" target="_blank">预览</a></div></td></tr>`).join('') || emptyRow(11, '还没有课程，点击右上角「新建课程」')}
        </tbody></table></div></div>`;
    document.getElementById('new-course').onclick = () => courseModal(null);
    document.getElementById('course-search').onclick = () => { state.courseQ = document.getElementById('course-q').value.trim(); route(); };
    document.getElementById('course-q').onkeydown = (e) => { if (e.key === 'Enter') { state.courseQ = e.target.value.trim(); route(); } };
    view.querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => courseModal(state.courses.find((c) => String(c.id) === b.dataset.edit)));
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/courses/${b.dataset.status}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'on' ? '已上架' : '已下架', 'ok'); route(); }
      catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
  }

  /* ====================================================================== 章节 */
  function chapterModal(course, ch) {
    const isEdit = !!ch;
    const d = ch || { title: '', is_trial: false, content_md: '', video_key: '', duration_sec: 0, sort: 0 };
    const isVideo = course.type === 'video';
    const m = SL.modal(`<h3>${isEdit ? '编辑章节' : '新增章节'} <span class="muted small" style="font-weight:400">· ${esc(course.title)}</span></h3>
      <div class="form-grid">
        <div class="field full"><label class="req">章节标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="200"></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort || 0}"></div>
        <div class="field"><label>试看</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="is_trial" ${d.is_trial ? 'checked' : ''}> 整章对未购用户开放</label></div>
        ${isVideo
          ? `<div class="field full"><label class="${isEdit ? '' : 'req'}">视频文件（仅 MP4）</label>
              <div class="upload-line"><input type="file" accept=".mp4,video/mp4" id="video-file"><span class="file-name" id="video-name">${d.video_key ? '已上传' + (d.duration_sec ? ' · ' + SL.fmtDur(d.duration_sec) : '') : '请选择 MP4（保存时自动解析时长）'}</span></div>
              <input type="hidden" name="video_key" value="${esc(d.video_key || '')}"></div>`
          : `<div class="field full"><label>章节正文（Markdown）</label><textarea class="input" name="content_md" style="min-height:280px">${esc(d.content_md || '')}</textarea></div>`}
      </div>
      <div class="actions"><button class="btn" data-x="cancel">取消</button><button class="btn btn-pink" data-x="save">${isEdit ? '保存' : '创建章节'}</button></div>`);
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
    m.querySelector('[data-x="cancel"]').onclick = () => m.remove();
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`);
      const title = g('title').value.trim();
      if (!title) return SL.toast('章节标题不能为空', 'err');
      const payload = { title, sort: parseInt(g('sort').value || '0', 10), is_trial: g('is_trial').checked };
      const videoKey = isVideo ? g('video_key').value : '';
      if (isVideo) { if (!videoKey) return SL.toast('请先上传视频文件', 'err'); payload.video_key = videoKey; }
      else payload.content_md = g('content_md').value;
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/chapters/${ch.id}`, { method: 'PATCH', body: payload });
        else await SL.api(`/api/admin/courses/${course.id}/chapters`, { method: 'POST', body: payload });
        m.remove(); SL.toast(isEdit ? '章节已保存' : '章节已创建', 'ok'); route();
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
      `<a class="btn" href="#/courses">← 返回课程列表</a><button class="btn btn-pink" id="new-ch">+ 新增章节</button>`) + `
      <div class="panel"><div class="panel-head"><h3>章节列表</h3><span class="muted small">↑ ↓ 调序后立即生效；删除为软删除（不影响已购用户的历史学习进度）</span></div>
        ${items.map((ch, i) => `<div class="chapter-row">
          <span class="muted mono" style="width:26px">${String(i + 1).padStart(2, '0')}</span>
          <span class="tag ${ch.type === 'video' ? 'tag-blue' : 'tag-purple'}">${ch.type === 'video' ? '视频' : '图文'}</span>
          <span class="t">${esc(ch.title)}</span>
          ${ch.is_trial ? '<span class="tag tag-green">整章试看</span>' : ''}
          <span class="muted small">${ch.type === 'video' ? (ch.duration_sec ? SL.fmtDur(ch.duration_sec) : '未上传视频') : ((ch.content_md || '').length + ' 字')}</span>
          <button class="btn btn-sm" data-up="${ch.id}" ${i === 0 ? 'disabled' : ''}>↑</button>
          <button class="btn btn-sm" data-down="${ch.id}" ${i === items.length - 1 ? 'disabled' : ''}>↓</button>
          <button class="btn btn-sm" data-edit="${ch.id}">编辑</button>
          <button class="btn btn-sm link-danger" data-del="${ch.id}">删除</button>
        </div>`).join('') || '<div class="empty">还没有章节，点击右上角「新增章节」</div>'}
      </div>`;
    document.getElementById('new-ch').onclick = () => chapterModal(course, null);
    view.querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => chapterModal(course, items.find((x) => String(x.id) === b.dataset.edit)));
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
  function resourceModal(r, skills, courses) {
    const isEdit = !!r;
    const d = r || { title: '', description: '', cover: '', price_beans: 0, course_id: null, skill_id: null, status: 'draft', sort: 0, file_key: '', file_name: '', file_size: 0, file_ext: '' };
    const m = SL.modal(`<h3>${isEdit ? '编辑资源' : '新建资源'}</h3>
      <div class="form-grid">
        <div class="field full"><label class="req">资源标题</label><input class="input" name="title" value="${esc(d.title)}" maxlength="150"></div>
        <div class="field"><label>价格（效率豆）</label><input class="input" name="price_beans" type="number" min="0" value="${d.price_beans}"><span class="hint">0 = 免费资源</span></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['draft', 'on', 'off'].map((k) => opt(k, RES_STATUS[k][0], d.status)).join('')}</select></div>
        <div class="field"><label>关联课程（已购可免费下载）</label><select class="input" name="course_id"><option value="">不关联</option>${courses.map((c) => opt(c.id, c.title, d.course_id == null ? '' : d.course_id)).join('')}</select></div>
        <div class="field"><label>关联技能包</label><select class="input" name="skill_id"><option value="">不关联</option>${skills.map((s) => opt(s.id, s.name, d.skill_id == null ? '' : d.skill_id)).join('')}</select></div>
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
      <div class="actions"><button class="btn" data-x="cancel">取消</button><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建资源'}</button></div>`);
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
    m.querySelector('[data-x="cancel"]').onclick = () => m.remove();
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      if (!g('title').trim()) return SL.toast('资源标题不能为空', 'err');
      const payload = {
        title: g('title').trim(), description: g('description'), cover: g('cover') || null,
        price_beans: parseInt(g('price_beans') || '0', 10), course_id: g('course_id') || null, skill_id: g('skill_id') || null,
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
        m.remove(); SL.toast(isEdit ? '已保存' : '资源已创建', 'ok'); route();
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderResources(view) {
    const [data, skills, courses] = await Promise.all([SL.api('/api/admin/resources'), SL.api('/api/admin/skills'), SL.api('/api/admin/courses')]);
    state.skills = skills.items; state.courses = courses.items;
    const items = data.items;
    view.innerHTML = top('资源管理', '资源用效率豆买断解锁；关联课程的资源，已购该课程的用户可免费下载', '<button class="btn btn-pink" id="new-res">+ 新建资源</button>') + `
      <div class="panel"><div class="panel-head"><h3>资源列表</h3><span class="muted small">共 ${items.length} 份</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>资源</th><th>文件</th><th>价格</th><th>关联</th><th>下载</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${items.map((r) => `<tr>
        <td>${r.id}</td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm">${r.cover ? `<img src="${esc(r.cover)}" alt="">` : '📦'}</div><b>${esc(r.title)}</b></div></td>
        <td class="small"><span class="tag tag-orange">${esc((r.file_ext || 'FILE').toUpperCase())}</span> ${SL.fmtSize(r.file_size)}<div class="muted small">${esc(r.file_name || '')}</div></td>
        <td class="price ${r.price_beans > 0 ? 'beans' : 'free'}">${r.price_beans > 0 ? r.price_beans + ' 豆' : '免费'}</td>
        <td class="small">${r.course ? '🎬 ' + esc(r.course.title) : ''}${r.course && r.skill ? '<br>' : ''}${r.skill ? '🔌 ' + esc(r.skill.name) : ''}${!r.course && !r.skill ? '<span class="muted">-</span>' : ''}</td>
        <td>${r.download_count}</td>
        <td><span class="tag ${RES_STATUS[r.status][1]}">${RES_STATUS[r.status][0]}</span></td>
        <td><div class="actions-cell"><button class="btn btn-sm" data-edit="${r.id}">编辑</button>
          ${r.status === 'on' ? `<button class="btn btn-sm" data-toggle="${r.id}" data-to="off">下架</button>` : `<button class="btn btn-sm btn-primary" data-toggle="${r.id}" data-to="on">上架</button>`}
          <a class="btn btn-sm" href="/resource/${r.id}" target="_blank">预览</a></div></td></tr>`).join('') || emptyRow(8, '还没有资源，点击右上角「新建资源」')}
      </tbody></table></div></div>`;
    document.getElementById('new-res').onclick = () => resourceModal(null, state.skills, state.courses);
    view.querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => resourceModal(items.find((x) => String(x.id) === b.dataset.edit), state.skills, state.courses));
    view.querySelectorAll('[data-toggle]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/resources/${b.dataset.toggle}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'on' ? '已上架' : '已下架', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
  }

  /* ====================================================================== 技能包 */
  function skillModal(s) {
    const isEdit = !!s;
    const d = s || { name: '', slug: '', icon: '', cover: '', color: '#DCEBFF', summary: '', description_md: '', use_cases: '', install_guide: '', tags: [], version: '', source_url: '', price_beans: 0, file_key: '', file_name: '', file_size: 0, file_ext: '', featured: false, sort: 0, status: 'draft' };
    const m = SL.modal(`<h3 style="margin-bottom:4px">${isEdit ? '编辑技能包' : '新建技能包'}</h3>
      <div class="muted small" style="margin-bottom:12px">Agent 技能包：前台展示介绍；免费 = 登录即可看全部并下载；付费 = 用效率豆一次解锁后看安装指南 + 下载附件。</div>
      <div class="form-grid">
        <div class="field"><label class="req">名称</label><input class="input" name="name" value="${esc(d.name)}" maxlength="100"></div>
        <div class="field"><label class="req">slug（URL 标识）</label><input class="input" name="slug" value="${esc(d.slug)}" placeholder="如 excel-helper"><span class="hint">小写字母 / 数字 / 连字符，2~61 位，创建后前台地址为 /skill/slug</span></div>
        <div class="field"><label>版本号</label><input class="input" name="version" value="${esc(d.version || '')}" placeholder="如 1.0.0"></div>
        <div class="field"><label>价格（效率豆）</label><input class="input" name="price_beans" type="number" min="0" value="${d.price_beans}"><span class="hint">0 = 免费技能包</span></div>
        <div class="field"><label>主题色</label><div class="row"><input type="color" name="color" value="${esc(d.color || '#DCEBFF')}" style="width:46px;height:36px;border:1px solid var(--line);border-radius:8px;padding:2px"><span class="muted small">用于图标底色与详情页渐变</span></div></div>
        <div class="field"><label>标签（逗号分隔）</label><input class="input" name="tags" value="${esc((d.tags || []).join(', '))}" placeholder="如 办公, Excel, 数据处理"></div>
        <div class="field full"><label>一句话简介（卡片展示，≤120 字）</label><input class="input" name="summary" value="${esc(d.summary || '')}" maxlength="120"></div>
        <div class="field"><label>图标（可选，建议 1:1）</label><div class="upload-line"><div class="thumb-sm" id="icon-prev" style="border-radius:10px">${d.icon ? `<img src="${esc(d.icon)}" alt="">` : '🔌'}</div><input type="file" accept="image/*" id="icon-file"><button class="btn btn-sm" type="button" id="icon-clear">清空</button></div><input type="hidden" name="icon" value="${esc(d.icon || '')}"></div>
        <div class="field"><label>来源链接（可选）</label><input class="input" name="source_url" value="${esc(d.source_url || '')}" placeholder="https://..."></div>
        <div class="field full"><label>技能包介绍（Markdown，登录后可见）</label><textarea class="input" name="description_md" style="min-height:150px" placeholder="## 这个技能包能做什么&#10;- ...&#10;## 输出示例&#10;...">${esc(d.description_md || '')}</textarea></div>
        <div class="field full"><label>适用场景（每行一条）</label><textarea class="input" name="use_cases" style="min-height:84px" placeholder="整理表格并生成汇总&#10;批量重命名文件">${esc(d.use_cases || '')}</textarea></div>
        <div class="field full"><label>安装与使用方式（Markdown，解锁后可见）</label><textarea class="input" name="install_guide" style="min-height:150px" placeholder="## 安装步骤&#10;1. 下载附件并解压到 Agent 的 skills 目录&#10;2. 对 Agent 说：...">${esc(d.install_guide || '')}</textarea></div>
        <div class="field full"><label>技能包附件（可选，解锁后可下载）</label>
          <div class="upload-line"><input type="file" id="skill-file"><span class="file-name" id="skill-file-name">${d.file_key ? '已上传：' + esc(d.file_name || '') + '（' + SL.fmtSize(d.file_size) + '）' : '支持 zip / md / txt / pdf / json 等'}</span><button class="btn btn-sm" type="button" id="skill-file-clear">移除附件</button></div>
          <input type="hidden" name="file_key" value="${esc(d.file_key || '')}"><input type="hidden" name="file_name" value="${esc(d.file_name || '')}"><input type="hidden" name="file_size" value="${d.file_size || 0}"><input type="hidden" name="file_ext" value="${esc(d.file_ext || '')}"></div>
        <div class="field"><label>排序（小的在前）</label><input class="input" name="sort" type="number" value="${d.sort}"></div>
        <div class="field"><label>状态</label><select class="input" name="status">${['draft', 'published'].map((k) => opt(k, SKILL_STATUS[k][0], d.status)).join('')}</select></div>
        <div class="field"><label>精选</label><label class="switch" style="padding-top:6px"><input type="checkbox" name="featured" ${d.featured ? 'checked' : ''}> 首页优先展示</label></div>
      </div>
      <div class="actions"><button class="btn" data-x="cancel">取消</button><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建技能包'}</button></div>`);
    const iconFile = m.querySelector('#icon-file');
    iconFile.onchange = async () => {
      const f = iconFile.files[0]; if (!f) return;
      try { const r = await upload('image', f); m.querySelector('[name="icon"]').value = r.url; m.querySelector('#icon-prev').innerHTML = `<img src="${esc(r.url)}" alt="">`; } catch (e) { SL.toast(e.message, 'err'); }
    };
    m.querySelector('#icon-clear').onclick = () => { m.querySelector('[name="icon"]').value = ''; m.querySelector('#icon-prev').innerHTML = '🔌'; };
    const sf = m.querySelector('#skill-file'), sfn = m.querySelector('#skill-file-name');
    sf.onchange = async () => {
      const f = sf.files[0]; if (!f) return;
      sfn.textContent = '上传中…';
      try {
        const r = await upload('skill', f);
        m.querySelector('[name="file_key"]').value = r.file_key; m.querySelector('[name="file_name"]').value = r.file_name;
        m.querySelector('[name="file_size"]').value = r.file_size; m.querySelector('[name="file_ext"]').value = r.file_ext;
        sfn.textContent = `已上传：${r.file_name}（${SL.fmtSize(r.file_size)}）`;
      } catch (e) { SL.toast(e.message, 'err'); sfn.textContent = '上传失败'; }
    };
    m.querySelector('#skill-file-clear').onclick = () => {
      m.querySelector('[name="file_key"]').value = ''; m.querySelector('[name="file_name"]').value = ''; m.querySelector('[name="file_size"]').value = '0'; m.querySelector('[name="file_ext"]').value = '';
      sfn.textContent = '已移除附件（保存后生效）';
    };
    m.querySelector('[data-x="cancel"]').onclick = () => m.remove();
    m.querySelector('[data-x="save"]').onclick = async (ev) => {
      const g = (n) => m.querySelector(`[name="${n}"]`).value;
      const payload = {
        name: g('name').trim(), slug: g('slug').trim().toLowerCase(), version: g('version').trim(),
        price_beans: parseInt(g('price_beans') || '0', 10), color: g('color'), tags: g('tags'), summary: g('summary').trim(),
        icon: g('icon') || null, source_url: g('source_url').trim() || null, description_md: g('description_md'), use_cases: g('use_cases'),
        install_guide: g('install_guide'), file_key: g('file_key') || null, file_name: g('file_name') || null, file_size: parseInt(g('file_size') || '0', 10),
        file_ext: g('file_ext') || null, sort: parseInt(g('sort') || '0', 10), status: g('status'), featured: m.querySelector('[name="featured"]').checked,
      };
      if (!payload.name) return SL.toast('技能包名称不能为空', 'err');
      if (!/^[a-z0-9][a-z0-9-]{1,60}$/.test(payload.slug)) return SL.toast('slug 只能是小写字母、数字和连字符（2~61 位）', 'err');
      ev.target.disabled = true;
      try {
        if (isEdit) await SL.api(`/api/admin/skills/${s.id}`, { method: 'PATCH', body: payload });
        else await SL.api('/api/admin/skills', { method: 'POST', body: payload });
        m.remove(); SL.toast(isEdit ? '已保存' : '技能包已创建', 'ok'); route();
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderSkills(view) {
    const data = await SL.api('/api/admin/skills');
    state.skills = data.items;
    const items = data.items;
    view.innerHTML = top('Agent 技能包', '向前台会员展示技能包：免费或效率豆解锁；可关联配套课程与资源', '<button class="btn btn-pink" id="new-skill">+ 新建技能包</button>') + `
      <div class="panel"><div class="panel-head"><h3>技能包列表</h3><span class="muted small">共 ${items.length} 个</span></div>
      <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>技能包</th><th>slug</th><th>价格</th><th>标签</th><th>配套</th><th>浏览</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${items.map((s) => `<tr>
        <td>${s.id}</td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="thumb-sm" style="background:${esc(s.color || '#DCEBFF')}">${s.icon ? `<img src="${esc(s.icon)}" alt="">` : '🔌'}</div><div><b>${esc(s.name)}</b>${s.featured ? ' <span class="tag tag-pink">精选</span>' : ''}${s.file_key ? ' <span class="tag tag-gray">有附件</span>' : ''}<div class="muted small">${esc(s.summary || '')}</div></div></div></td>
        <td class="mono small">${esc(s.slug)}</td>
        <td>${s.price_beans > 0 ? `<span class="price beans">${s.price_beans} 豆</span>` : '<span class="price free">免费</span>'}</td>
        <td class="small">${(s.tags || []).map((t) => `<span class="tag tag-gray">${esc(t)}</span>`).join(' ') || '<span class="muted">-</span>'}</td>
        <td class="small">课程 ${s.course_count} · 资源 ${s.resource_count}</td>
        <td>${s.view_count}</td>
        <td><span class="tag ${SKILL_STATUS[s.status][1]}">${SKILL_STATUS[s.status][0]}</span></td>
        <td><div class="actions-cell"><button class="btn btn-sm" data-edit="${s.id}">编辑</button>
          ${s.status === 'published' ? `<button class="btn btn-sm" data-status="${s.id}" data-to="draft">下架</button>` : `<button class="btn btn-sm btn-primary" data-status="${s.id}" data-to="published">发布</button>`}
          <a class="btn btn-sm" href="/skill/${encodeURIComponent(s.slug)}" target="_blank">预览</a></div></td></tr>`).join('') || emptyRow(9, '还没有技能包，点击右上角「新建技能包」')}
      </tbody></table></div></div>`;
    document.getElementById('new-skill').onclick = () => skillModal(null);
    view.querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => skillModal(items.find((x) => String(x.id) === b.dataset.edit)));
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { await SL.api(`/api/admin/skills/${b.dataset.status}`, { method: 'PATCH', body: { status: b.dataset.to } }); SL.toast(b.dataset.to === 'published' ? '已发布' : '已下架', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); b.disabled = false; }
    });
  }

  /* ====================================================================== 博客文章 */
  function postModal(p) {
    const isEdit = !!p;
    const d = p || { title: '', slug: '', summary: '', content_md: '', cover: '', emoji: '📝', tags: [], author: 'ShortcutLearning', status: 'draft', featured: false };
    const m = SL.modal(`<h3 style="margin-bottom:4px">${isEdit ? '编辑文章' : '新建文章'}</h3>
      <div class="muted small" style="margin-bottom:12px">博客文章：前台 /blog 列表与 /blog/slug 详情；支持 Markdown 正文（标题 / 列表 / 代码块 / 引用 / 链接 / 图片）。</div>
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
      <div class="actions"><button class="btn" data-x="cancel">取消</button><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建文章'}</button></div>`);
    const coverFile = m.querySelector('#post-cover-file');
    coverFile.onchange = async () => {
      const f = coverFile.files[0]; if (!f) return;
      try { const r = await upload('image', f); m.querySelector('[name="cover"]').value = r.url; m.querySelector('#post-cover-prev').innerHTML = `<img src="${esc(r.url)}" alt="">`; } catch (e) { SL.toast(e.message, 'err'); }
    };
    m.querySelector('#post-cover-clear').onclick = () => { m.querySelector('[name="cover"]').value = ''; m.querySelector('#post-cover-prev').innerHTML = '🖼'; };
    m.querySelector('[data-x="cancel"]').onclick = () => m.remove();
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
        m.remove(); SL.toast(isEdit ? '已保存' : '文章已创建', 'ok'); route();
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderPosts(view) {
    const data = await SL.api('/api/admin/posts');
    const items = data.items || [];
    view.innerHTML = top('博客文章', '前台 /blog 博客板块：Markdown 正文、封面、标签、精选；草稿仅后台可见', '<button class="btn btn-pink" id="new-post">+ 新建文章</button>') + `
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
        <td><div class="actions-cell"><button class="btn btn-sm" data-edit="${p.id}">编辑</button>
          ${p.status === 'published' ? `<button class="btn btn-sm" data-status="${p.id}" data-to="draft">撤回</button><a class="btn btn-sm" href="/blog/${encodeURIComponent(p.slug)}" target="_blank">查看</a>` : `<button class="btn btn-sm btn-primary" data-status="${p.id}" data-to="published">发布</button>`}
          <button class="btn btn-sm link-danger" data-del="${p.id}">删除</button></div></td></tr>`).join('') || emptyRow(8, '还没有文章，点击右上角「新建文章」')}
      </tbody></table></div></div>
      <div class="notice">前台入口：<a href="/blog" target="_blank" style="text-decoration:underline">/blog</a>　·　顶部导航「博客」　·　关于页底部也会展示最新 3 篇。</div>`;
    document.getElementById('new-post').onclick = () => postModal(null);
    view.querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => postModal(items.find((x) => String(x.id) === b.dataset.edit)));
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
  function projectModal(p) {
    const isEdit = !!p;
    const d = p || { name: '', tagline: '', description: '', url: '', icon: '', emoji: '🚀', color: '#DCEBFF', category: '', tags: [], status: 'published', sort: 0 };
    const m = SL.modal(`<h3 style="margin-bottom:4px">${isEdit ? '编辑项目' : '新建项目'}</h3>
      <div class="muted small" style="margin-bottom:12px">ShortcutSSO 生态中已上线的项目：前台「项目」页以卡片展示，点击卡片直接打开项目链接。</div>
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
      <div class="actions"><button class="btn" data-x="cancel">取消</button><button class="btn btn-pink" data-x="save">${isEdit ? '保存修改' : '创建项目'}</button></div>`);
    const iconFile = m.querySelector('#pj-icon-file');
    iconFile.onchange = async () => {
      const f = iconFile.files[0]; if (!f) return;
      try { const r = await upload('image', f); m.querySelector('[name="icon"]').value = r.url; m.querySelector('#pj-icon-prev').innerHTML = `<img src="${esc(r.url)}" alt="">`; } catch (e) { SL.toast(e.message, 'err'); }
    };
    m.querySelector('#pj-icon-clear').onclick = () => { m.querySelector('[name="icon"]').value = ''; m.querySelector('#pj-icon-prev').innerHTML = '🧭'; };
    m.querySelector('[data-x="cancel"]').onclick = () => m.remove();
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
        m.remove(); SL.toast(isEdit ? '已保存' : '项目已创建', 'ok'); route();
      } catch (e) { SL.toast(e.message, 'err'); ev.target.disabled = false; }
    };
  }

  async function renderProjects(view) {
    const data = await SL.api('/api/admin/projects');
    const items = data.items || [];
    view.innerHTML = top('项目生态', 'ShortcutSSO 生态中已上线的项目：前台「项目」页卡片展示，点击直达项目链接', '<button class="btn btn-pink" id="new-project">+ 新建项目</button>') + `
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
        <td><div class="actions-cell"><button class="btn btn-sm" data-edit="${p.id}">编辑</button>
          ${p.status === 'published' ? `<button class="btn btn-sm" data-status="${p.id}" data-to="hidden">下线</button>` : `<button class="btn btn-sm btn-primary" data-status="${p.id}" data-to="published">上线</button>`}
          <button class="btn btn-sm link-danger" data-del="${p.id}">删除</button></div></td></tr>`).join('') || emptyRow(8, '还没有项目，点击右上角「新建项目」')}
      </tbody></table></div></div>
      <div class="notice">前台入口：<a href="/projects" target="_blank" style="text-decoration:underline">/projects</a>　·　顶部导航「项目」　·　数据保存在 ShortcutLearning 本地 <code class="mono">projects</code> 表，不依赖 ShortcutSSO 登录态；后续 ShortcutSSO 开放公开应用列表接口时可一键同步。</div>`;
    document.getElementById('new-project').onclick = () => projectModal(null);
    view.querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => projectModal(items.find((x) => String(x.id) === b.dataset.edit)));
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
  async function renderOrders(view) {
    const f = state.ordersQ || (state.ordersQ = { status: '', q: '', offset: 0 });
    const params = new URLSearchParams({ limit: PAGE_SIZE, offset: f.offset });
    if (f.status !== '') params.set('status', f.status);
    if (f.q) params.set('q', f.q);
    const data = await SL.api('/api/admin/orders?' + params);
    view.innerHTML = top('订单管理', '已支付订单不可删除，只能退款标记；待支付超过有效期自动关闭') + `
      <div class="panel"><div class="panel-head">
        <div class="row"><select class="input" id="od-status" style="max-width:140px;padding:7px 10px"><option value="">全部状态</option>${Object.keys(ORDER_STATUS).map((k) => opt(k, ORDER_STATUS[k][0], f.status)).join('')}</select>
          <input class="input" id="od-q" placeholder="订单号" value="${esc(f.q)}" style="max-width:220px;padding:7px 10px"><button class="btn btn-sm" id="od-search">查询</button></div>
        <span class="muted small">共 ${data.total} 笔</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>订单号</th><th>用户</th><th>课程</th><th>金额</th><th>状态</th><th>下单时间</th><th>支付时间</th><th>操作</th></tr></thead><tbody>
        ${data.items.map((o) => { const st = ORDER_STATUS[o.status] || ['未知', 'tag-gray'];
          let ops = '<span class="muted small">-</span>';
          if (o.status === 0) ops = `<button class="btn btn-sm" data-close="${esc(o.order_no)}">手动关闭</button>`;
          else if (o.status === 1) ops = `<button class="btn btn-sm link-danger" data-refund="${esc(o.order_no)}">退款标记</button>`;
          return `<tr><td class="mono small">${esc(o.order_no)}</td><td>${esc(o.user || ('#' + o.user_id))}<div class="muted small">${esc(o.phone || '')}</div></td>
            <td>${esc(o.course || ('#' + o.course_id))}</td><td><b>${SL.money(o.amount_cents)}</b></td><td><span class="tag ${st[1]}">${st[0]}</span></td>
            <td class="small">${SL.fmtTime(o.created_at)}</td><td class="small">${o.paid_at ? SL.fmtTime(o.paid_at) : '-'}</td><td>${ops}</td></tr>`; }).join('') || emptyRow(8, '没有符合条件的订单')}
        </tbody></table></div>
        <div class="pager"><span>第 ${Math.floor(f.offset / PAGE_SIZE) + 1} 页</span><button class="btn btn-sm" id="od-prev" ${f.offset <= 0 ? 'disabled' : ''}>上一页</button><button class="btn btn-sm" id="od-next" ${f.offset + PAGE_SIZE >= data.total ? 'disabled' : ''}>下一页</button></div>
      </div>`;
    document.getElementById('od-search').onclick = () => { state.ordersQ = { status: document.getElementById('od-status').value, q: document.getElementById('od-q').value.trim(), offset: 0 }; route(); };
    document.getElementById('od-prev').onclick = () => { f.offset = Math.max(0, f.offset - PAGE_SIZE); route(); };
    document.getElementById('od-next').onclick = () => { f.offset += PAGE_SIZE; route(); };
    view.querySelectorAll('[data-close]').forEach((b) => b.onclick = async () => {
      if (!(await SL.confirm('关闭订单', `确认关闭待支付订单 ${esc(b.dataset.close)}？`, '关闭'))) return;
      try { await SL.api(`/api/admin/orders/${b.dataset.close}/close`, { method: 'POST' }); SL.toast('订单已关闭', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
    view.querySelectorAll('[data-refund]').forEach((b) => b.onclick = async () => {
      if (!(await SL.confirm('退款标记', `将订单 ${esc(b.dataset.refund)} 标记为已退款后，学员的学习权限会被收回。<br>当前版本只做退款标记，不会自动调用微信退款接口，请在线下完成退款。`, '确认标记退款'))) return;
      try { await SL.api(`/api/admin/orders/${b.dataset.refund}/refund`, { method: 'POST' }); SL.toast('已标记退款', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
  }

  /* ====================================================================== 学员 */
  async function userDetailModal(userId) {
    let d;
    try { d = await SL.api(`/api/admin/users/${userId}`); } catch (e) { return SL.toast(e.message, 'err'); }
    const u = d.user;
    const m = SL.modal(`<h3>${esc(u.nickname)} <span class="muted small" style="font-weight:400">#${u.id} · ${ROLE[u.role] || esc(u.role)}</span></h3>
      <div class="kv"><span class="k">手机</span><span>${esc(u.phone || '-')}</span></div>
      <div class="kv"><span class="k">邮箱</span><span>${esc(u.email || '-')}</span></div>
      <div class="kv"><span class="k">状态</span><span>${u.status === 'active' ? '正常' : '已禁用'}</span></div>
      <div class="kv"><span class="k">效率豆余额</span><span><b class="beans-text">${u.beans}</b> 豆</span></div>
      <div class="kv"><span class="k">SSO 主体</span><span class="mono small">${esc(u.sso_sub)}</span></div>
      <div class="kv"><span class="k">注册时间</span><span>${SL.fmtTime(u.created_at)}</span></div>
      <div class="kv"><span class="k">最近登录</span><span>${u.last_login_at ? SL.fmtTime(u.last_login_at) : '-'}</span></div>
      <hr class="sep"><h4 style="margin:0 0 6px">快捷调账</h4>
      <div class="row"><input class="input" id="ud-delta" type="number" placeholder="正加负扣" style="max-width:120px;padding:7px 10px"><input class="input" id="ud-remark" placeholder="备注（必填）" style="flex:1;min-width:140px;padding:7px 10px"><button class="btn btn-sm btn-pink" id="ud-adj">调账</button></div>
      <hr class="sep"><h4 style="margin:0 0 6px">订单（最近 ${d.orders.length} 笔）</h4>
      ${d.orders.length ? `<table class="tbl"><thead><tr><th>订单号</th><th>课程</th><th>金额</th><th>状态</th><th>时间</th></tr></thead><tbody>${d.orders.map((o) => `<tr><td class="mono small">${esc(o.order_no)}</td><td>${esc(o.course || '-')}</td><td>${SL.money(o.amount_cents)}</td><td><span class="tag ${(ORDER_STATUS[o.status] || ['', 'tag-gray'])[1]}">${(ORDER_STATUS[o.status] || ['未知'])[0]}</span></td><td class="small">${SL.fmtTime(o.created_at)}</td></tr>`).join('')}</tbody></table>` : '<div class="muted small">暂无订单</div>'}
      <hr class="sep"><h4 style="margin:0 0 6px">效率豆流水（最近 ${d.ledger.length} 条）</h4>
      ${d.ledger.length ? `<table class="tbl"><thead><tr><th>时间</th><th>类型</th><th>变动</th><th>余额</th><th>备注</th></tr></thead><tbody>${d.ledger.map((x) => `<tr><td class="small">${SL.fmtTime(x.created_at)}</td><td>${BIZ[x.biz_type] || esc(x.biz_type)}</td><td class="${x.delta >= 0 ? 'beans-plus' : 'beans-minus'}">${x.delta >= 0 ? '+' : ''}${x.delta}</td><td>${x.balance_after}</td><td class="muted small">${esc(x.remark || '')}</td></tr>`).join('')}</tbody></table>` : '<div class="muted small">暂无流水</div>'}
      <div class="row" style="margin-top:10px;gap:16px"><span class="small">解锁技能包：${d.skill_unlocks.length ? d.skill_unlocks.map((x) => `${esc(x.title)}（${x.beans_cost} 豆）`).join('、') : '无'}</span></div>
      <div class="row" style="margin-top:4px"><span class="small">解锁资源：${d.resource_unlocks.length ? d.resource_unlocks.map((x) => `${esc(x.title)}（${x.beans_cost} 豆）`).join('、') : '无'}</span></div>
      <div class="actions"><button class="btn" data-x="close">关闭</button></div>`);
    m.querySelector('[data-x="close"]').onclick = () => m.remove();
    m.querySelector('#ud-adj').onclick = async () => {
      const delta = Number(m.querySelector('#ud-delta').value), remark = m.querySelector('#ud-remark').value.trim();
      if (!delta) return SL.toast('变动数量不能为 0', 'err');
      if (!remark) return SL.toast('请填写备注', 'err');
      try { const r = await SL.api('/api/admin/beans/adjust', { method: 'POST', body: { user_id: u.id, delta, remark } }); SL.toast(`调账成功，余额 ${r.balance} 豆`, 'ok'); m.remove(); route(); } catch (e) { SL.toast(e.message, 'err'); }
    };
  }

  async function renderUsers(view) {
    const f = state.usersQ || (state.usersQ = { q: '', offset: 0 });
    const data = await SL.api(`/api/admin/users?limit=${PAGE_SIZE}&offset=${f.offset}` + (f.q ? `&q=${encodeURIComponent(f.q)}` : ''));
    view.innerHTML = top('用户管理', '用户通过 ShortcutSSO 登录自动创建；禁用后将无法购买 / 解锁 / 学习') + `
      <div class="panel"><div class="panel-head">
        <div class="row"><input class="input" id="us-q" placeholder="昵称 / 手机 / 邮箱 / SSO 主体" value="${esc(f.q)}" style="max-width:260px;padding:7px 10px"><button class="btn btn-sm" id="us-search">搜索</button></div>
        <span class="muted small">共 ${data.total} 人</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>昵称</th><th>手机</th><th>角色</th><th>效率豆</th><th>已付订单</th><th>状态</th><th>注册时间</th><th>最近登录</th><th>操作</th></tr></thead><tbody>
        ${data.items.map((u) => `<tr><td>${u.id}</td><td><b>${esc(u.nickname || '-')}</b></td><td class="small">${esc(u.phone || '-')}</td>
          <td><span class="tag ${u.role === 'admin' ? 'tag-purple' : 'tag-gray'}">${ROLE[u.role] || esc(u.role)}</span></td>
          <td class="beans-text"><b>${u.beans}</b></td><td>${u.paid_orders}</td>
          <td><span class="tag ${u.status === 'active' ? 'tag-green' : 'tag-orange'}">${u.status === 'active' ? '正常' : '已禁用'}</span></td>
          <td class="small">${SL.fmtTime(u.created_at)}</td><td class="small">${u.last_login_at ? SL.fmtTime(u.last_login_at) : '-'}</td>
          <td><div class="actions-cell"><button class="btn btn-sm" data-detail="${u.id}">详情</button>
            ${u.status === 'active' ? `<button class="btn btn-sm link-danger" data-status="${u.id}" data-to="disabled" ${u.id === state.me.id ? 'disabled' : ''}>禁用</button>` : `<button class="btn btn-sm btn-primary" data-status="${u.id}" data-to="active">启用</button>`}</div></td></tr>`).join('') || emptyRow(10, '没有找到学员')}
        </tbody></table></div>
        <div class="pager"><span>第 ${Math.floor(f.offset / PAGE_SIZE) + 1} 页</span><button class="btn btn-sm" id="us-prev" ${f.offset <= 0 ? 'disabled' : ''}>上一页</button><button class="btn btn-sm" id="us-next" ${f.offset + PAGE_SIZE >= data.total ? 'disabled' : ''}>下一页</button></div>
      </div>`;
    document.getElementById('us-search').onclick = () => { state.usersQ = { q: document.getElementById('us-q').value.trim(), offset: 0 }; route(); };
    document.getElementById('us-q').onkeydown = (e) => { if (e.key === 'Enter') { state.usersQ = { q: e.target.value.trim(), offset: 0 }; route(); } };
    document.getElementById('us-prev').onclick = () => { f.offset = Math.max(0, f.offset - PAGE_SIZE); route(); };
    document.getElementById('us-next').onclick = () => { f.offset += PAGE_SIZE; route(); };
    view.querySelectorAll('[data-detail]').forEach((b) => b.onclick = () => userDetailModal(b.dataset.detail));
    view.querySelectorAll('[data-status]').forEach((b) => b.onclick = async () => {
      const to = b.dataset.to;
      if (!(await SL.confirm(to === 'disabled' ? '禁用学员' : '启用学员', to === 'disabled' ? '禁用后该学员无法购买、解锁和学习，确认继续？' : '启用后该学员恢复正常使用。', to === 'disabled' ? '确认禁用' : '确认启用'))) return;
      try { await SL.api(`/api/admin/users/${b.dataset.status}/status`, { method: 'PATCH', body: { status: to } }); SL.toast(to === 'disabled' ? '已禁用' : '已启用', 'ok'); route(); } catch (e) { SL.toast(e.message, 'err'); }
    });
  }

  /* ====================================================================== 站点设置 */
  async function renderSettings(view) {
    const [s, audit] = await Promise.all([SL.api('/api/admin/settings'), SL.api('/api/admin/audit?limit=30')]);
    view.innerHTML = top('站点设置', '站点信息与全局参数；支付密钥只存服务端环境变量，绝不进前端') + `
      <div class="panel"><div class="panel-head"><h3>基础设置</h3></div>
        <div class="form-grid">
          <div class="field"><label class="req">站点名称</label><input class="input" id="st-name" value="${esc(s.site_name)}" maxlength="64"></div>
          <div class="field"><label>副标题 / 标语</label><input class="input" id="st-tag" value="${esc(s.site_tagline || '')}" maxlength="120"></div>
          <div class="field"><label>默认试看秒数</label><input class="input" id="st-trial" type="number" min="0" max="36000" value="${s.trial_seconds_default}"><span class="hint">新建视频课程时的默认试看时长，默认 180 秒</span></div>
          <div class="field"><label>订单待支付有效期（小时）</label><input class="input" id="st-expire" type="number" min="1" max="720" value="${s.order_expire_hours}"><span class="hint">超过后自动关闭，默认 48 小时</span></div>
          <div class="field"><label>注册赠送 / 签到奖励（豆）</label><div class="muted" style="padding:10px 0">${s.register_bonus_beans} / ${s.checkin_bonus_beans}　<a href="#/beans" style="text-decoration:underline">去效率豆修改 →</a></div></div>
        </div>
        <div class="row" style="margin-top:14px"><button class="btn btn-pink" id="st-save">保存设置</button></div>
      </div>
      <div class="panel"><div class="panel-head"><h3>运行环境（只读）</h3></div>
        <div class="kv"><span class="k">支付模式</span><span>${s.pay_mock ? '<span class="tag tag-orange">模拟支付（SL_PAY_MOCK=true）</span> 适合开发联调；上线前配置微信支付商户参数并关闭' : '<span class="tag tag-green">微信支付 v3 Native</span> 已启用真实下单，回调地址需公网可达：/api/pay/wechat/notify'}</span></div>
        <div class="kv"><span class="k">ShortcutSSO Issuer</span><span class="mono small">${esc(s.sso_issuer || '-')}</span></div>
        <div class="kv"><span class="k">ShortcutSSO Client ID</span><span class="mono small">${esc(s.sso_client_id || '-')}</span></div>
        <div class="muted small" style="margin-top:8px">登录方式（用户名密码 / 手机验证码 / 邮箱验证码 / Google / 微信扫码）由 ShortcutSSO 的应用配置决定，本系统只负责跳转 SSO 与接收 OIDC 回调。</div>
      </div>
      <div class="panel"><div class="panel-head"><h3>最近操作审计（${audit.items.length} 条）</h3></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>对象</th><th>详情</th></tr></thead><tbody>
        ${audit.items.map((a) => `<tr><td class="small">${SL.fmtTime(a.created_at)}</td><td>#${a.actor_user_id ?? '-'}</td><td><span class="tag tag-gray">${esc(a.action)}</span></td><td class="mono small">${esc(a.target || '-')}</td><td class="small muted" style="max-width:360px;word-break:break-all">${esc((typeof a.detail === 'string' ? a.detail : JSON.stringify(a.detail || '')).slice(0, 200))}</td></tr>`).join('') || emptyRow(5, '暂无审计记录')}
        </tbody></table></div>
      </div>`;
    document.getElementById('st-save').onclick = async (e) => {
      e.target.disabled = true;
      try {
        await SL.api('/api/admin/settings', { method: 'PUT', body: { site_name: document.getElementById('st-name').value.trim(), site_tagline: document.getElementById('st-tag').value.trim(), trial_seconds_default: parseInt(document.getElementById('st-trial').value || '180', 10), order_expire_hours: parseInt(document.getElementById('st-expire').value || '48', 10) } });
        SL.toast('设置已保存', 'ok'); route();
      } catch (err) { SL.toast(err.message, 'err'); e.target.disabled = false; }
    };
  }

  /* ====================================================================== 路由 */
  const PAGES = {
    overview: { nav: 'overview', render: renderOverview },
    courses: { nav: 'courses', render: renderCourses },
    resources: { nav: 'resources', render: renderResources },
    skills: { nav: 'skills', render: renderSkills },
    projects: { nav: 'projects', render: renderProjects },
    posts: { nav: 'posts', render: renderPosts },
    beans: { nav: 'beans', render: renderBeans },
    orders: { nav: 'orders', render: renderOrders },
    users: { nav: 'users', render: renderUsers },
    settings: { nav: 'settings', render: renderSettings },
  };

  async function route() {
    if (!state.me) return;
    const parts = (location.hash.replace(/^#\/?/, '') || 'overview').split('/');
    const key = PAGES[parts[0]] ? parts[0] : 'overview';
    const def = PAGES[key];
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
    try { const d = await SL.api('/api/auth/me'); me = d.user; } catch (e) { me = null; }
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