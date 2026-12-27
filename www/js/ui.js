/* 台账查找 - APP 界面层 v2（三维场景、搜索、台账位置与文件内容；后台管理在网页 /admin） */
(function () {
  'use strict';

  var $ = function (sel) { return document.querySelector(sel); };

  var els = {};
  var results = [];
  var resultIndex = 0;
  var activeKey = null;
  var focusKey = null;
  var cabinet = -1;
  var detailKey = null;
  var recognition = null;
  var keyboardQuery = false;
  var sceneReady = false;
  var suggestTimer = null, suggestItems = [], suggestIdx = -1;

  /* ---------------- 图标 ---------------- */
  var ICON_LOCK = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2.5"></rect><path d="M8 11V7a4 4 0 0 1 8 0v4"></path></svg>';
  var ICON_FILE = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><path d="M14 2v6h6"></path></svg>';
  function icon(id) { return '<svg class="ic" aria-hidden="true"><use href="#i-' + id + '"/></svg>'; }
  var ICON_PIN = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path><circle cx="12" cy="10" r="3"></circle></svg>';
  var ICON_EYE = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>';
  var ICON_DOWNLOAD = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>';

  function fileIconSvg(kind) {
    var paths = {
      image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/>',
      pdf: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M9 13h1.5a1.5 1.5 0 0 1 0 3H9v-3zm0 3h2"/>',
      excel: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M9 13l3 4M12 13l-3 4"/>',
      word: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13l1.5 5 2-6 2 6 1.5-5"/>',
      ppt: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M9 18v-5h2a1.5 1.5 0 0 1 0 3H9"/>',
      text: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h6M8 9h3"/>',
      other: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M12 18v-4M12 11h.01"/>'
    };
    var p = paths[kind] || paths.other;
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" style="width:20px;height:20px">' + p + '</svg>';
  }

  function fileKindLabel(kind) {
    return { image: 'IMG', pdf: 'PDF', excel: 'XLS', word: 'DOC', 'word-legacy': 'DOC', ppt: 'PPT', text: 'TXT', other: 'FILE' }[kind] || 'FILE';
  }

  /* ---------------- 基础工具 ---------------- */
  function toast(msg, type) {
    var el = document.createElement('div');
    el.className = 'toast' + (type ? ' ' + type : '');
    el.textContent = msg;
    els.toastWrap.appendChild(el);
    setTimeout(function () { el.remove(); }, 2900);
  }
  // 弹窗统一带一层真遮罩（.overlay 本来就写好了，但一直没人用它）：
  // ① 挡住后面的三维场景，避免弹窗打开时还能误拖场景、Tab 焦点穿到背后；
  // ② 点击遮罩可按弹窗类型关闭。
  var previousFocus;
  function openModal(html) {
    cancelVoice();
    hideSuggest();
    if (!els.overlayRoot.firstChild) previousFocus = document.activeElement;
    els.workspace.inert = true;
    els.overlayRoot.innerHTML = html ? '<div class="overlay" id="modalBackdrop"></div>' + html : '';
    var dialog = $('.modal-card');
    if (!dialog) return;
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    var title = dialog.querySelector('.modal-title, h2');
    if (title) dialog.setAttribute('aria-label', title.textContent);
    dialog.tabIndex = -1;
    dialog.focus({ preventScroll: true });
  }
  function closeModal() {
    els.overlayRoot.innerHTML = '';
    els.workspace.inert = false;
    if (previousFocus && previousFocus.isConnected && previousFocus !== els.searchInput) previousFocus.focus({ preventScroll: true });
    previousFocus = null;
  }

  // 关闭最上层“可以关”的弹窗；登录 / 强制改密不响应遮罩与 Esc，避免把用户关在门外无路可走
  function closeTopModal() {
    if (!els.overlayRoot || !els.overlayRoot.firstChild) return false;
    var viewerClose = $('#viewerClose');
    if ($('#viewerModal') && viewerClose) { viewerClose.click(); return true; }
    if ($('#detailModal')) { closeDetail(); return true; }
    if ($('#userMenuModal') || $('#directoryModal') || ($('#pwdCancel') && !$('#pwdOk').disabled)) { closeModal(); return true; }
    return false;
  }
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function highlightMatch(text, q) {
    if (!q) return escapeHtml(text);
    var idx = text.toLowerCase().indexOf(q.toLowerCase());
    if (idx < 0) return escapeHtml(text);
    return escapeHtml(text.slice(0, idx)) + '<mark>' + escapeHtml(text.slice(idx, idx + q.length)) + '</mark>' + escapeHtml(text.slice(idx + q.length));
  }
  function formatSize(n) {
    if (n == null) return '';
    if (n < 1024) return n + ' B';
    if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
    return (n / 1048576).toFixed(1) + ' MB';
  }
  function layerNo(si) { return 3 - si; }

  // 档案日期文案：空 = 未填写；永久；年份补「年」
  function archiveDateLabel(v) {
    var s = String(v == null ? '' : v).trim();
    if (!s) return '未填写';
    if (s === '永久' || s === '无期限' || s === '长期' || s === '永久保存') {
      var cfg = (Store.labelConfig && Store.labelConfig()) || null;
      return (cfg && cfg.permanentText) || '永久';
    }
    return /^\d{4}$/.test(s) ? s + ' 年' : s;
  }
  function filePreviewMime(f) {
    var m = (f.mime || '').toLowerCase();
    if (m.indexOf('image/') === 0) return 'image';
    if (m === 'application/pdf') return 'pdf';
    if (m.indexOf('text/') === 0 || m === 'application/json' || m === 'application/xml' || m === 'text/xml' || m === 'application/javascript') return 'text';
    var ext = (f.originalName || '').split('.').pop().toLowerCase();
    if (['txt', 'md', 'json', 'csv', 'html', 'htm', 'xml', 'log'].indexOf(ext) >= 0) return 'text';
    if (m.indexOf('spreadsheet') >= 0 || m === 'application/vnd.ms-excel' || ['xlsx', 'xls', 'xlsm', 'xlsb'].indexOf(ext) >= 0) return 'excel';
    if (ext === 'docx' || m.indexOf('wordprocessingml') >= 0) return 'word';
    if (ext === 'doc' || m === 'application/msword') return 'word-legacy';
    if (['pptx', 'pptm'].indexOf(ext) >= 0 || m.indexOf('presentationml') >= 0) return 'ppt';
    if (ext === 'ppt' || m === 'application/vnd.ms-powerpoint') return 'ppt-legacy';
    return 'other';
  }

  /* ---------------- 登录 ---------------- */
  function showLogin() {
    els.workspace.classList.add('signed-out');
    var savedUser = 'admin';
    try { savedUser = localStorage.getItem('taizhang_username') || savedUser; } catch (e) {}
    var savedApi = Store.apiBase();
    if (!savedApi && /^https?:$/.test(location.protocol) && location.port === '10600') savedApi = location.origin;
    openModal(
      '<div class="modal" id="loginModal">' +
        '<div class="landscape" aria-hidden="true"></div>' +
        '<div class="login-brand"><img src="img/logo.png" alt="福建中闽海上风电有限公司">' +
        '<div class="login-heading"><h1>台账查找</h1><p>三维档案定位系统 · V261227</p></div></div>' +
        '<form class="modal-card login-card" id="loginForm">' +
        '<h2>用户登录</h2>' +
        '<label class="field-label" for="userInput">用户名</label>' +
        '<div class="input-wrap">' + icon('user') + '<input class="text-input" id="userInput" autocomplete="username" placeholder="请输入用户名" enterkeyhint="next" value="' + escapeHtml(savedUser) + '"></div>' +
        '<label class="field-label" for="pwInput">密码</label>' +
        '<div class="input-wrap">' + ICON_LOCK + '<input class="text-input" id="pwInput" type="password" autocomplete="current-password" placeholder="请输入密码" enterkeyhint="' + (savedApi ? 'go' : 'next') + '">' +
        '<button class="icon-btn" type="button" id="togglePassword" aria-label="显示密码" aria-pressed="false">' + ICON_EYE + '</button></div>' +
        '<label class="field-label" for="apiInput">服务器地址</label>' +
        '<div class="input-wrap">' + icon('server') + '<input class="text-input" id="apiInput" inputmode="url" enterkeyhint="go" autocapitalize="none" spellcheck="false" autocomplete="off" placeholder="例如 192.168.1.10" value="' + escapeHtml(savedApi) + '"></div>' +
        '<p class="field-note">输入服务器的局域网 IP，默认端口为 10600</p>' +
        '<div id="loginError" class="error-hint" role="alert"></div>' +
        '<button class="btn btn-primary" id="loginOk" type="submit">登录' + icon('arrow') + '</button>' +
        '</form></div>'
    );
    var passwordInput = $('#pwInput');
    var apiInput = $('#apiInput');
    var btn = $('#loginOk');
    var hint = $('#loginError');
    $('#togglePassword').onclick = function () {
      var show = passwordInput.type === 'password';
      passwordInput.type = show ? 'text' : 'password';
      this.setAttribute('aria-pressed', String(show));
      this.setAttribute('aria-label', show ? '隐藏密码' : '显示密码');
    };
    $('#loginForm').onkeydown = function (e) {
      if (e.key !== 'Enter' || e.isComposing) return;
      if (e.target === $('#userInput')) { e.preventDefault(); passwordInput.focus(); }
      else if (e.target === passwordInput && !apiInput.value.trim()) { e.preventDefault(); apiInput.focus(); }
    };
    function error(message, field) {
      hint.textContent = message;
      if (field) field.focus();
      else hint.scrollIntoView({ block: 'nearest' });
    }
    $('#loginForm').onsubmit = async function (e) {
      e.preventDefault();
      if (btn.disabled) return;
      var username = $('#userInput').value.trim();
      var password = passwordInput.value;
      var api = apiInput.value.trim().replace(/\/+$/, '');
      if (!username) return error('请输入用户名', $('#userInput'));
      if (!password) return error('请输入密码', passwordInput);
      if (!api) return error('请输入服务器地址', apiInput);
      if (/^(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?$/.test(api)) api = 'http://' + api + (api.includes(':') ? '' : ':10600');
      try {
        var address = new URL(api);
        if (!/^https?:$/.test(address.protocol) || address.username || address.password || address.search || address.hash) throw new Error();
      } catch (err) { return error('请填写局域网 IP 或完整的 HTTP / HTTPS 地址', apiInput); }
      apiInput.value = api;
      document.activeElement.blur();
      Store.setApiBase(api);
      hint.textContent = '';
      btn.disabled = true;
      btn.textContent = '登录中…';
      try {
        var res = await Store.login(username, password);
        try { localStorage.setItem('taizhang_username', username); } catch (err) {}
        closeModal();
        if (res.mustChangePassword) showPwdChangeModal(true);
        else afterLogin();
      } catch (err) {
        var msg = err.message || '登录失败';
        if (/failed to fetch|network|fetch|load failed|net::ERR/i.test(msg)) {
          msg = '无法连接服务器，请核对 IP 和端口，并确认平板与电脑在同一局域网。';
        }
        error(msg);
        btn.disabled = false;
        btn.innerHTML = '登录' + icon('arrow');
      }
    };
  }
  /* ---------------- 目录自动检测刷新（后台改颜色/名称后实时生效） ---------------- */
  var _pollTimer = null;
  function startCatalogPolling() {
    if (_pollTimer) return;
    _pollTimer = setInterval(async function () {
      try {
        if (els.overlayRoot.firstChild) return;
        var changed = await Store.pollCatalog();
        if (changed && Store.user()) {
          clearSelection();
          resetInput();
          cabinet = -1;
          Scene3D.rebuildAll(true);
          renderCabinets();
          toast('目录配置已更新');
        }
      } catch (e) { /* 网络暂时不可用则跳过本轮 */ }
    }, 60000); // 每分钟检查一次后台目录/颜色/标签样式变化（局域网单请求开销很小）
  }
  function stopCatalogPolling() {
    if (_pollTimer) { clearInterval(_pollTimer); _pollTimer = null; }
  }

  function afterLogin() {
    // 登录成功再创建画布。恢复会话时，首帧直接绘制已加载的目录。
    if (!sceneReady) {
      Scene3D.init(els.scene);
      sceneReady = true;
    } else {
      Scene3D.resize();
      Scene3D.rebuildAll(true);
    }
    renderUserUI();
    renderCabinets();
    els.workspace.classList.remove('signed-out');
    startCatalogPolling();
  }

  async function logout() {
    stopCatalogPolling();
    clearSelection();
    resetInput();
    cabinet = -1;
    await Store.logout();
    if (sceneReady) Scene3D.rebuildAll(false);
    closeModal();
    showLogin();
  }
  function renderUserUI() {
    var u = Store.user();
    var label = $('#userLabel');
    if (label) label.textContent = u ? (u.displayName || u.username) : '用户';
  }

  /* ---------------- 用户菜单 / 修改密码 ---------------- */
  var pwdForce = false; // true 时强制改密，未完成不能进入主界面

  function openUserMenu() {
    var u = Store.user();
    if (!u) { showLogin(); return; }
    openModal(
      '<div class="modal" id="userMenuModal">' +
      '<div class="modal-card user-menu-card">' +
      '<div class="modal-title">' + icon('user') + '<span>当前用户</span></div>' +
      '<div class="user-menu-info"><b>' + escapeHtml(u.displayName || u.username) + '</b>' +
        '<span>@' + escapeHtml(u.username) + ' · ' + (u.role === 'admin' ? '管理员' : u.role === 'editor' ? '编辑' : u.role === 'normal' ? '普通用户' : '只读') + '</span></div>' +
      '<div class="modal-actions" style="flex-direction:column;gap:10px">' +
      '<button class="btn btn-primary" id="menuChangePwd" type="button" style="width:100%">修改密码</button>' +
      '<button class="btn btn-ghost" id="menuLogout" type="button" style="width:100%">退出登录</button>' +
      '<button class="btn btn-ghost" id="menuClose" type="button" style="width:100%">取消</button>' +
      '</div></div></div>'
    );
    $('#menuChangePwd').addEventListener('click', function () { showPwdChangeModal(false); });
    $('#menuLogout').addEventListener('click', function () { closeModal(); logout(); });
    $('#menuClose').addEventListener('click', closeModal);
    $('#userMenuModal').addEventListener('click', function (e) { if (e.target === this) closeModal(); });
  }

  // 修改密码弹窗；force=true 时不可关闭（首次登录强制改密）
  function showPwdChangeModal(force) {
    pwdForce = !!force;
    openModal(
      '<div class="modal" id="pwdModal">' +
      '<div class="modal-card pwd-card">' +
      '<div class="modal-title"><span class="ic-wrap">' + ICON_LOCK + '</span>修改密码</div>' +
      (force ? '<div class="pwd-warn">为保障内网资料安全，首次登录必须修改初始密码</div>' : '') +
      '<label class="field-label">原密码</label>' +
      '<input class="text-input" id="pwdOld" type="password" autocomplete="current-password">' +
      '<label class="field-label">新密码（至少 8 位，含字母和数字）</label>' +
      '<input class="text-input" id="pwdNew" type="password" autocomplete="new-password">' +
      '<label class="field-label">确认新密码</label>' +
      '<input class="text-input" id="pwdConfirm" type="password" autocomplete="new-password">' +
      '<div class="error-hint" id="pwdErr"></div>' +
      '<div class="modal-actions" style="flex-direction:column;gap:10px">' +
      '<button class="btn btn-primary" id="pwdOk" type="button" style="width:100%">确认修改</button>' +
      (force ? '' : '<button class="btn btn-ghost" id="pwdCancel" type="button" style="width:100%">取消</button>') +
      '</div></div></div>'
    );
    if (!matchMedia('(pointer: coarse)').matches) $('#pwdOld').focus();
    $('#pwdOk').addEventListener('click', submitPwdChange);
    var can = $('#pwdCancel');
    if (can) can.addEventListener('click', closeModal);
    $('#pwdModal').addEventListener('click', function (e) {
      if (e.target === this && !force) closeModal();
    });
    $('#pwdOld').addEventListener('keydown', function (e) { if (e.key === 'Enter') $('#pwdNew').focus(); });
    $('#pwdNew').addEventListener('keydown', function (e) { if (e.key === 'Enter') $('#pwdConfirm').focus(); });
    $('#pwdConfirm').addEventListener('keydown', function (e) { if (e.key === 'Enter') submitPwdChange(); });
  }

  async function submitPwdChange() {
    if ($('#pwdOk').disabled) return;
    var oldP = $('#pwdOld').value;
    var newP = $('#pwdNew').value;
    var cfP = $('#pwdConfirm').value;
    var errBox = $('#pwdErr');
    if (!oldP) { errBox.textContent = '请输入原密码'; return; }
    if (newP.length < 8) { errBox.textContent = '新密码至少 8 位'; return; }
    if (!/[A-Za-z]/.test(newP) || !/[0-9]/.test(newP)) { errBox.textContent = '新密码需同时包含字母和数字'; return; }
    if (newP !== cfP) { errBox.textContent = '两次输入的新密码不一致'; return; }
    if (newP === oldP) { errBox.textContent = '新密码不能与原密码相同'; return; }
    var btn = $('#pwdOk');
    if ($('#pwdCancel')) $('#pwdCancel').disabled = true;
    btn.disabled = true; btn.textContent = '提交中…';
    try {
      await Store.changePassword(oldP, newP);
      var wasForce = pwdForce;
      pwdForce = false;
      closeModal();
      toast('密码修改成功');
      if (wasForce) {
        try { await Store.loadCatalog(); afterLogin(); }
        catch (loadError) { showLogin(); toast('目录加载失败，请重新登录', 'err'); }
      }
    } catch (e) {
      if ($('#pwdCancel')) $('#pwdCancel').disabled = false;
      errBox.textContent = e.message || '修改失败';
      btn.disabled = false; btn.textContent = '确认修改';
    }
  }

  /* ---------------- 台账详情 ---------------- */
  function openBoxDetail(key) {
    var info = Scene3D.boxInfo(key);
    if (!info) return;
    if (key !== (activeKey || focusKey)) focusBox(key);
    detailKey = key;
    showDetailModal(info.ci, info.si, info.bi);
  }
  function showDetailModal(ci, si, bi) {
    var name = Store.data.cabinets[ci].shelves[si][bi];
    var code = Store.codeOf(ci, si, bi);
    var dateText = archiveDateLabel(Store.archiveDateOf(ci, si, bi));
    var loc = (ci + 1) + '号柜 · 第 ' + layerNo(si) + ' 层 · 第 ' + (bi + 1) + ' 个';
    openModal(
      '<div class="modal" id="detailModal">' +
      '<div class="modal-card detail-card">' +
      '<div class="detail-head">' +
      '<div class="modal-title"><span class="ic-wrap">' + ICON_FILE + '</span>台账详情</div>' +
      '<button class="icon-btn modal-x" id="detailClose" type="button" aria-label="关闭详情" title="关闭（Esc）">' + icon('x') + '</button>' +
      '</div>' +
      '<div class="detail-body">' +
      '<div class="detail-name-readonly"><b>' + escapeHtml(name) + '</b></div>' +
      '<div class="detail-meta"><div class="detail-loc">' + ICON_PIN + escapeHtml(loc) + '</div>' +
      '<span>编号 <b>' + escapeHtml(code) + '</b></span><span>档案日期 <b>' + escapeHtml(dateText) + '</b></span></div>' +
      '<div class="detail-files-head"><span>台账文件</span><span class="file-count" id="fileCount"></span></div>' +
      '<div class="detail-files" id="detailFiles"><span class="shelf-empty">加载中…</span></div>' +
      '</div>' +
      '</div></div>'
    );
    $('#detailClose').addEventListener('click', closeDetail);
    $('#detailModal').addEventListener('click', function (e) { if (e.target === this) closeDetail(); });
    renderBoxFiles(ci, si, bi);
  }

  function closeDetail() {
    detailKey = null;
    closeModal();
    // 关闭详情后停留在当前柜子放大视图，不退回主页视角
  }

  async function renderBoxFiles(ci, si, bi) {
    var box = $('#detailFiles');
    if (!box) return;
    box.innerHTML = '<span class="shelf-empty">加载中…</span>';
    var files;
    try { files = await Store.listFiles(ci, si, bi); } catch (e) {
      box.innerHTML = '<div class="empty">文件加载失败<button class="btn btn-ghost" type="button">重新加载</button></div>';
      box.querySelector('button').onclick = function () { renderBoxFiles(ci, si, bi); };
      return;
    }
    if (!box.isConnected) return;
    var fc = $('#fileCount');
    if (fc) fc.textContent = files.length ? files.length + ' 个文件' : '';
    if (!files.length) {
      box.innerHTML = '<div class="empty">' + ICON_FILE + '暂无文件</div>';
      return;
    }
    box.innerHTML = files.map(function (f) {
      var kind = filePreviewMime(f);
      return '<div class="file-row">' +
        '<div class="file-icon ic-' + kind + '">' + fileIconSvg(kind) + '</div>' +
        '<div class="file-info">' +
        '<div class="file-name">' + escapeHtml(f.originalName) + '</div>' +
        '<div class="file-meta">' + formatSize(f.size) + ' · ' + fileKindLabel(kind) + '</div>' +
        '</div>' +
        '<div class="file-actions">' +
        '<button class="file-btn" data-act="view" data-id="' + f.id + '" type="button">' + ICON_EYE + '<span>查看</span></button>' +
        (f.downloadable
          ? '<a class="file-btn" href="' + escapeHtml(f.url) + '" download="' + escapeHtml(f.originalName) + '" title="下载到设备">' + ICON_DOWNLOAD + '<span>下载</span></a>'
          : '<span class="file-btn readonly-tag" title="当前账号仅可预览，不能下载原始文件">仅预览</span>') +
        '</div>' +
        '</div>';
    }).join('');
    box.querySelectorAll('[data-act="view"]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var id = Number(btn.dataset.id);
        var f = files.find(function (x) { return x.id === id; });
        if (f) openFileViewer(f);
      });
    });
  }

  function openFileViewer(f) {
    var kind = filePreviewMime(f);
    // 图片/PDF 走服务器加水印的预览接口；Office/文本用内联预览地址（均为短时效票据）
    var preview = f.previewUrl || f.url;
    var inner;
    if (kind === 'image') {
      inner = '<img class="file-img" src="' + escapeHtml(preview) + '" alt="' + escapeHtml(f.originalName) + '">';
    } else if (kind === 'pdf') {
      inner = '<div class="pdf-viewer" data-id="' + f.id + '">' +
        '<div class="pdf-nav"><button type="button" id="pdfPrev">上一页</button>' +
        '<span id="pdfPage">加载中…</span>' +
        '<button type="button" id="pdfNext">下一页</button></div>' +
        '<img class="pdf-img" id="pdfImg" alt="' + escapeHtml(f.originalName) + '"></div>';
    } else if (kind === 'text') {
      inner = '<div class="file-text" data-url="' + escapeHtml(preview) + '"><span class="shelf-empty">加载中…</span></div>';
    } else if (kind === 'excel') {
      inner = '<div class="file-excel" data-url="' + escapeHtml(preview) + '"><span class="shelf-empty">正在解析 Excel…</span></div>';
    } else if (kind === 'word') {
      inner = '<div class="file-word" data-url="' + escapeHtml(preview) + '"><span class="shelf-empty">正在解析 Word…</span></div>';
    } else if (kind === 'word-legacy') {
      // 旧版 .doc（Word 97-2003）浏览器无法直接渲染，改由后端抽取正文文字
      inner = '<div class="file-word"><span class="shelf-empty">正在解析 Word 文档…</span></div>';
    } else if (kind === 'ppt') {
      inner = '<div class="file-ppt" data-url="' + escapeHtml(preview) + '"><span class="shelf-empty">正在解析 PPT…</span></div><div class="ppt-note">（PPT 在线预览仅显示每页文字内容）</div>';
    } else {
      inner = '<div class="file-other"><div class="ficon">📄</div><p>该格式无法在线预览。</p>' +
        (f.downloadable
          ? '<a class="btn btn-primary" href="' + escapeHtml(f.url) + '" download="' + escapeHtml(f.originalName) + '" style="margin-top:8px">下载查看</a>'
          : '<p style="color:var(--text-3)">当前账号仅可预览，如需下载请联系管理员</p>') +
        '</div>';
    }
    openModal(
      '<div class="modal" id="viewerModal">' +
      '<div class="modal-card viewer-card">' +
      '<div class="detail-head"><div class="viewer-title"><div class="modal-title">' + escapeHtml(f.originalName) + '</div>' +
      '<div class="wm-note">内部资料 · 仅供查看 · 请勿外传</div></div>' +
      '<button class="btn btn-ghost" id="viewerClose" type="button">返回详情</button></div>' +
      '<div class="viewer-body">' + inner + '</div>' +
      '</div></div>'
    );
    if (kind === 'text') {
      fetch(preview).then(function (r) { return r.arrayBuffer(); }).then(function (buf) {
        var text = '';
        try {
          text = new TextDecoder('utf-8', { fatal: true }).decode(buf);
        } catch (e) {
          try { text = new TextDecoder('gbk').decode(buf); }
          catch (e2) { text = new TextDecoder('utf-8').decode(buf); }
        }
        var box = $('.file-text'); if (box) box.innerHTML = '<pre>' + escapeHtml(text) + '</pre>';
      }).catch(function () {
        var box = $('.file-text'); if (box) box.innerHTML = '<span class="shelf-empty">无法读取文本内容</span>';
      });
    }
    if (kind === 'pdf') initPdfViewer(f);
    if (kind === 'excel') renderExcelPreview(preview);
    if (kind === 'word') renderWordPreview(preview);
    if (kind === 'word-legacy') renderLegacyWordPreview(f);
    if (kind === 'ppt') renderPptPreview(preview);
    $('#viewerClose').addEventListener('click', showDetailModalFromCache);
    $('#viewerModal').addEventListener('click', function (e) { if (e.target === this) $('#viewerClose').click(); });
  }

  function initPdfViewer(f) {
    var img = $('#pdfImg');
    var pageLabel = $('#pdfPage');
    var cur = 1, total = 1;
    function previewUrl(p) {
      var base = f.previewUrl || f.url;
      if (base.indexOf('/preview') >= 0) {
        return base.replace(/[?&]page=\d*/, '') + '&page=' + p;
      }
      return base.replace('/download', '/preview').replace(/[?&]name=[^&]*/, '') + '&page=' + p;
    }
    function pdfFail() {
      if (!img.isConnected) return;
      // 图片加载失败：可能是服务器未运行、渲染失败或预览票据过期；
      // 给出准确提示并提供重试 / 下载，而不是笼统归咎“后端不支持”。
      var box = $('.pdf-viewer');
      if (!box) return;
      box.innerHTML = '<div class="file-other"><div class="ficon">📄</div>' +
        '<p>PDF 预览加载失败。可能原因：服务器未运行、页面渲染超时，或预览票据已过期（约 10 分钟）。</p>' +
        '<div class="modal-actions" style="justify-content:center;margin-top:10px">' +
        '<button class="btn btn-ghost" id="pdfRetry" type="button">重试</button>' +
        (f.downloadable
          ? '<a class="btn btn-primary" href="' + escapeHtml(f.url) + '" download="' + escapeHtml(f.originalName) + '" style="margin-left:8px">下载查看</a>'
          : '') +
        '</div></div>';
      var rb = $('#pdfRetry');
      if (rb) rb.addEventListener('click', function () {
        // 重建分页查看器并重试；若票据已过期，重新打开文件详情即可获得新票据
        box.innerHTML = '<div class="pdf-nav"><button type="button" id="pdfPrev">上一页</button>' +
          '<span id="pdfPage">加载中…</span>' +
          '<button type="button" id="pdfNext">下一页</button></div>' +
          '<img class="pdf-img" id="pdfImg" alt="">';
        initPdfViewer(f);
      });
    }
    function load() {
      if (!img.isConnected) return;
      $('.viewer-body').scrollTop = 0;
      img.onerror = function () { pdfFail(); };
      img.src = previewUrl(cur);
      pageLabel.textContent = '第 ' + cur + ' / ' + (total || '?') + ' 页';
      var p = $('#pdfPrev'), n = $('#pdfNext');
      if (p) p.disabled = cur <= 1;
      if (n) n.disabled = total >= 1 && cur >= total;
    }
    var infoUrl = (f.previewUrl || f.url).replace('/preview', '/pdf-info').replace('/download', '/pdf-info').replace(/[?&]page=\d*/, '').replace(/[?&]name=[^&]*/, '');
    fetch(infoUrl)
      .then(function (r) { return r.json(); }).then(function (j) {
        total = (j && j.pageCount) || 1;
        load();
      }).catch(function () { total = 1; load(); });
    var p = $('#pdfPrev'), n = $('#pdfNext');
    if (p) p.addEventListener('click', function () { if (cur > 1) { cur--; load(); } });
    if (n) n.addEventListener('click', function () { if (cur < total) { cur++; load(); } });
    load();
  }

  function renderExcelPreview(url) {
    fetch(url).then(function (r) { return r.arrayBuffer(); }).then(function (buf) {
      var box = $('.file-excel');
      if (!box) return;
      if (typeof XLSX === 'undefined') { box.innerHTML = '<span class="shelf-empty">缺少 Excel 解析组件</span>'; return; }
      var wb;
      try { wb = XLSX.read(new Uint8Array(buf), { type: 'array' }); }
      catch (e) { box.innerHTML = '<span class="shelf-empty">Excel 解析失败：' + escapeHtml(e.message || e) + '</span>'; return; }
      var html = '';
      wb.SheetNames.slice(0, 5).forEach(function (name, idx) {
        var ws = wb.Sheets[name];
        if (!ws) return;
        var rows = [];
        try { rows = XLSX.utils.sheet_to_json(ws, { header: 1, defval: '' }); } catch (e) { rows = []; }
        html += '<div class="excel-sheet"><div class="excel-name">工作表' + (idx + 1) + '：' + escapeHtml(name) + '</div>' +
          '<div class="excel-scroll"><table class="excel-table"><tbody>';
        rows.slice(0, 500).forEach(function (row, ri) {
          html += '<tr' + (ri === 0 ? ' style="font-weight:600"' : '') + '>';
          (row || []).forEach(function (cell) {
            html += ri === 0 ? '<th>' + escapeHtml(String(cell == null ? '' : cell)) + '</th>' : '<td>' + escapeHtml(String(cell == null ? '' : cell)) + '</td>';
          });
          html += '</tr>';
        });
        html += '</tbody></table></div></div>';
      });
      box.innerHTML = html || '<span class="shelf-empty">Excel 中没有可显示的内容</span>';
    }).catch(function () { var box = $('.file-excel'); if (box) box.innerHTML = '<span class="shelf-empty">Excel 文件读取失败</span>'; });
  }

  function renderWordPreview(url) {
    fetch(url).then(function (r) { return r.arrayBuffer(); }).then(function (buf) {
      var box = $('.file-word');
      if (!box) return;
      if (typeof mammoth === 'undefined') { box.innerHTML = '<span class="shelf-empty">缺少 Word 解析组件</span>'; return; }
      mammoth.convertToHtml({ arrayBuffer: buf }).then(function (result) {
        box.innerHTML = result.value || '<span class="shelf-empty">Word 文档为空</span>';
      }).catch(function (e) { box.innerHTML = '<span class="shelf-empty">Word 解析失败：' + escapeHtml(e.message || e) + '</span>'; });
    }).catch(function () { var box = $('.file-word'); if (box) box.innerHTML = '<span class="shelf-empty">Word 文件读取失败</span>'; });
  }

  // 旧版 .doc：由后端抽取正文（/api/files/{id}/text），这里只负责展示
  function renderLegacyWordPreview(f) {
    var box = $('.file-word');
    if (!box) return;
    var url = f.textUrl || (f.url || '').replace('/download', '/text').replace(/[?&]name=[^&]*/, '');
    fetch(url).then(function (r) { return r.json(); }).then(function (res) {
      if (!res || res.ok === false) throw new Error((res && res.error) || '无法解析该文档');
      box.innerHTML = '<pre class="file-doc-text">' + escapeHtml(res.text || '') + '</pre>' +
        (res.note ? '<div class="ppt-note">（' + escapeHtml(res.note) + (res.truncated ? '；内容较长，仅显示前 30 万字' : '') + '）</div>' : '');
    }).catch(function (e) {
      box.innerHTML = '<span class="shelf-empty">该 .doc 无法在线预览：' + escapeHtml(e.message || e) + '，请下载查看</span>';
    });
  }

  function renderPptPreview(url) {
    fetch(url).then(function (r) { return r.arrayBuffer(); }).then(function (buf) {
      var box = $('.file-ppt');
      if (!box) return;
      if (typeof JSZip === 'undefined') { box.innerHTML = '<span class="shelf-empty">缺少 PPT 解析组件</span>'; return; }
      return JSZip.loadAsync(buf).then(function (zip) {
        var slideFiles = Object.keys(zip.files).filter(function (n) {
          return /^ppt\/slides\/slide\d+\.xml$/.test(n);
        }).sort(function (a, b) {
          return parseInt(a.match(/slide(\d+)/)[1], 10) - parseInt(b.match(/slide(\d+)/)[1], 10);
        });
        if (!slideFiles.length) { box.innerHTML = '<span class="shelf-empty">PPT 中没有可预览的幻灯片</span>'; return; }
        var chain = Promise.resolve();
        var html = '';
        var idx = 0;
        slideFiles.forEach(function (name) {
          chain = chain.then(function () {
            return zip.file(name).async('string').then(function (xml) {
              var doc = new DOMParser().parseFromString(xml, 'text/xml');
              var texts = Array.prototype.map.call(doc.getElementsByTagName('a:t'), function (t) { return t.textContent; });
              idx++;
              html += '<div class="ppt-slide"><div class="ppt-title">第 ' + idx + ' 页</div>' +
                '<div class="ppt-text">' + escapeHtml(texts.join(' ') || '（本页无文字）') + '</div></div>';
            });
          });
        });
        return chain.then(function () { box.innerHTML = html; });
      }).catch(function (e) { box.innerHTML = '<span class="shelf-empty">PPT 解析失败：' + escapeHtml(e.message || e) + '</span>'; });
    }).catch(function () { var box = $('.file-ppt'); if (box) box.innerHTML = '<span class="shelf-empty">PPT 文件读取失败</span>'; });
  }

  function showDetailModalFromCache() {
    if (detailKey) {
      var info = Scene3D.boxInfo(detailKey);
      if (info) showDetailModal(info.ci, info.si, info.bi);
    }
  }

  /* ---------------- 档案柜与按层目录 ---------------- */
  function cabinetName(i) {
    return Store.data.cabinets[i].name || (i + 1) + '号柜';
  }

  function renderCabinets() {
    var names = Store.data.cabinets.map(function (c, i) { return escapeHtml(cabinetName(i)); });
    els.cabinetNav.innerHTML = names.map(function (name, i) {
      return '<button type="button" class="btn" data-cab="' + i + '">' + name + '</button>';
    }).join('');
    els.cabinetLabels.innerHTML = names.map(function (name, i) {
      return '<button type="button" tabindex="-1" data-cab="' + i + '" hidden>' + name + '</button>';
    }).join('');
    updateView();
  }

  // 标注跟随三维投影。空间不足时让位给工具栏和档案盒。
  function positionLabels() {
    var selected = activeKey || focusKey;
    var rect = els.scene.getBoundingClientRect();
    if (selected) {
      var p = Scene3D.project(selected);
      els.locator.hidden = !p || !p.visible || p.y < rect.top + 44;
      if (!els.locator.hidden) {
        els.locator.style.left = p.x + 'px';
        els.locator.style.top = p.y + 'px';
      }
      return;
    }
    var labels = els.cabinetLabels.children;
    var hintTop = $('#gestureHint').getBoundingClientRect().top || rect.bottom;
    var prev = -Infinity;
    for (var i = 0; i < labels.length; i++) {
      var label = labels[i], point = Scene3D.projectCabinet(i, false, rect);
      var minSpace = i === cabinet ? 48 : 105;
      var below = point && point.y < rect.top + minSpace;
      if (below) point = Scene3D.projectCabinet(i, true, rect);
      label.hidden = !point || !point.visible || (cabinet >= 0 && i !== cabinet) ||
        (below && point.y + 48 > hintTop) ||
        point.x < 32 || point.x > innerWidth - 32 || point.x - prev < 64;
      if (label.hidden) continue;
      prev = point.x;
      label.classList.toggle('below', below);
      label.style.left = point.x + 'px';
      label.style.top = point.y + 'px';
      label.classList.toggle('current', i === cabinet);
    }
  }

  function updateView() {
    var selected = activeKey || focusKey;
    var list = Store.data.cabinets;
    var current = list[cabinet];
    var count = 0;
    (current ? [current] : list).forEach(function (c) {
      c.shelves.forEach(function (s) { count += s.length; });
    });
    $('#viewTitle').textContent = current ? cabinetName(cabinet) : '档案柜总览';
    $('#viewStats').textContent = (current ? current.shelves.length + ' 层' : list.length + ' 个档案柜') + ' · ' + count + ' 个档案盒';
    $('#gestureText').textContent = matchMedia('(pointer: coarse)').matches
      ? '轻触档案盒查看 · 双指缩放' : '点击档案盒查看 · 滚轮缩放';
    els.workspace.classList.toggle('has-selection', !!selected);
    els.selection.hidden = !selected;
    els.cabinetLabels.hidden = !!selected;
    els.locator.hidden = true;
    els.btnBoxDetail.hidden = !selected;
    els.cabinetNav.hidden = !!selected;
    els.btnHome.setAttribute('aria-pressed', String(!selected && !current));
    els.cabinetNav.querySelectorAll('button').forEach(function (btn, i) {
      btn.setAttribute('aria-pressed', String(i === cabinet));
      if (i === cabinet && !selected) btn.scrollIntoView({block:'nearest',inline:'nearest'});
    });
    if (!selected) return;
    var r = Scene3D.boxInfo(selected);
    if (!r) return;
    var loc = Store.posLabel(r) + ' · 第' + (r.bi + 1) + '个';
    els.locator.innerHTML = '<span>' + escapeHtml(r.code) + '</span>';
    $('#foundTag').innerHTML = '<b><span class="code">' + escapeHtml(r.code) + '</span>' +
      '<span class="title-text">' + escapeHtml(r.name) + '</span></b><small>' + ICON_PIN + loc + '</small>';
    var total = activeKey ? results.length : list[r.ci].shelves[r.si].length;
    els.resultPager.hidden = total < 2;
    $('#pgText').textContent = (activeKey ? '结果 ' : '本层 ') + ((activeKey ? resultIndex : r.bi) + 1) + ' / ' + total;
  }

  function goToCabinet(i) {
    resetInput();
    clearSelection();
    cabinet = i;
    updateView();
    if (i < 0) Scene3D.resetView();
    else fitView();
  }

  function fitView() {
    var key = activeKey || focusKey;
    if (key) Scene3D.flyToBox(key, 0.5, function () {
      if (activeKey === key) {
        Scene3D.setDimTarget(key);
        Scene3D.showMarker(key);
      } else if (focusKey === key) Scene3D.setFocusBox(key);
    });
    else if (cabinet >= 0) Scene3D.flyToCabinet(cabinet, 0.55);
    else Scene3D.flyToOverview(0.55);
  }

  function openDirectory() {
    var list = Store.data.cabinets;
    if (!list.length) { toast('暂无档案柜', 'warn'); return; }
    var selected = Scene3D.boxInfo(activeKey || focusKey);
    var ci = selected ? selected.ci : Math.max(0, cabinet);
    var si = selected ? selected.si : list[ci].shelves.length - 1;
    openModal(
      '<div class="modal" id="directoryModal"><div class="modal-card directory-card">' +
      '<div class="detail-head"><div class="modal-title">' + icon('list') + '台账目录</div>' +
      '<button type="button" class="icon-btn modal-x" id="closeDirectory" aria-label="关闭目录">' + icon('x') + '</button></div>' +
      '<div class="directory-filters"><select id="dirCabinet" aria-label="选择档案柜">' +
      list.map(function (c, i) { return '<option value="' + i + '">' + escapeHtml(cabinetName(i)) + '</option>'; }).join('') +
      '</select><div id="dirShelves"></div></div>' +
      '<div id="dirList"></div></div></div>');
    var select = $('#dirCabinet'), tabs = $('#dirShelves'), rows = $('#dirList');
    select.value = ci;
    function renderRows() {
      var shelf = list[ci].shelves[si] || [];
      tabs.innerHTML = list[ci].shelves.map(function (_, i) {
        return '<button class="btn" type="button" data-shelf="' + i + '" aria-pressed="' + (i === si) + '">第' + layerNo(i) + '层</button>';
      }).reverse().join('');
      rows.innerHTML = shelf.map(function (name, bi) {
        var key = Store.keyOf(ci,si,bi);
        return '<button class="dir-row" type="button" data-key="' + key + '" aria-current="' + (key === (activeKey || focusKey)) + '">' +
          '<span class="ordinal">' + (bi + 1) + '</span><span class="code">' + escapeHtml(Store.codeOf(ci,si,bi)) + '</span>' +
          '<span class="dir-name">' + escapeHtml(name) + '</span>' + icon('next') + '</button>';
      }).join('') || '<div class="empty">本层暂无台账</div>';
      rows.scrollTop = 0;
      var current = rows.querySelector('[aria-current="true"]');
      if (current) current.scrollIntoView({block:'nearest'});
    }
    select.onchange = function () { ci = Number(select.value); renderRows(); };
    tabs.onclick = function (e) {
      var btn = e.target.closest('[data-shelf]');
      if (btn) { si = Number(btn.dataset.shelf); renderRows(); }
    };
    rows.onclick = function (e) {
      var btn = e.target.closest('[data-key]');
      if (!btn) return;
      closeModal();
      cabinet = ci;
      focusBox(btn.dataset.key);
    };
    $('#closeDirectory').onclick = closeModal;
    renderRows();
  }

  /* ---------------- 搜索与定位 ---------------- */
  function searchQuery() {
    var q = els.searchInput.value.trim();
    if (!keyboardQuery || !q || Store.find(q).length) return q;
    // 输入法可能为中文听写添加句末标点，或将编号分成几段。优先保留原样匹配。
    var plain = q.replace(/[。？！.?!，,]+$/, '').trim();
    var compact = plain.replace(/\s+/g, '');
    if (plain && plain !== q && Store.find(plain).length) return plain;
    return compact && compact !== q && Store.find(compact).length ? compact : q;
  }

  function buildSuggest() {
    var q = searchQuery();
    if (!q) return hideSuggest();
    var box = els.searchSuggest;
    suggestItems = Store.find(q);
    suggestIdx = -1;
    box.innerHTML = suggestItems.length
      ? '<div class="suggest-count">找到 ' + suggestItems.length + ' 处匹配</div>' +
        suggestItems.map(function (r, i) {
          return '<div class="suggest-item" role="option" id="suggest-' + i + '" data-i="' + i + '">' +
            '<span class="code">' + highlightMatch(r.code, q) + '</span><span class="s-name">' + highlightMatch(r.name, q) +
            '</span><span class="s-loc">' + Store.posLabel(r) + '</span></div>';
        }).join('')
      : '<div class="empty">没有找到相关台账，请换个名称或编号</div>';
    box.scrollTop = 0;
    box.classList.add('show');
    els.searchInput.setAttribute('aria-expanded','true');
  }

  function hideSuggest() {
    clearTimeout(suggestTimer);
    els.searchSuggest.classList.remove('show');
    els.searchInput.setAttribute('aria-expanded','false');
    els.searchInput.removeAttribute('aria-activedescendant');
    suggestItems = [];
    suggestIdx = -1;
  }

  function resetInput() {
    cancelVoice();
    keyboardQuery = false;
    hideSuggest();
    els.searchInput.value = '';
    els.btnClearSearch.hidden = true;
    els.searchInput.blur();
  }

  function clearSelection() {
    els.boxTip.hidden = true;
    if (focusKey) Scene3D.clearFocusBox();
    if (activeKey) { Scene3D.clearMarker(); Scene3D.clearDim(); }
    activeKey = focusKey = null;
    results = [];
    resultIndex = 0;
  }

  function doSearch(index) {
    cancelVoice();
    var q = searchQuery();
    if (!q) { els.searchInput.focus(); toast('请输入台账名称或编号', 'warn'); return; }
    if (keyboardQuery) els.searchInput.value = q;
    keyboardQuery = false;
    var matches = typeof index === 'number' ? suggestItems : Store.find(q);
    hideSuggest();
    els.btnClearSearch.hidden = false;
    els.searchInput.blur();
    clearSelection();
    if (!matches.length) {
      updateView();
      fitView();
      toast('没有找到相关台账，请换个名称或编号', 'warn');
      return;
    }
    results = matches;
    showResult(typeof index === 'number' ? index : 0);
  }

  function showResult(i) {
    resultIndex = (i + results.length) % results.length;
    var r = results[resultIndex];
    var key = Store.keyOf(r.ci, r.si, r.bi);
    Scene3D.clearMarker();
    Scene3D.clearDim();
    activeKey = key;
    updateView();
    fitView();
  }

  function focusBox(key) {
    clearSelection();
    resetInput();
    focusKey = key;
    updateView();
    fitView();
  }

  function stepSelection(delta) {
    cancelVoice();
    if (activeKey && results.length > 1) showResult(resultIndex + delta);
    else if (focusKey) {
      var r = Scene3D.boxInfo(focusKey);
      var count = Store.data.cabinets[r.ci].shelves[r.si].length;
      if (count > 1) focusBox(Store.keyOf(r.ci, r.si, (r.bi + delta + count) % count));
    }
  }

  function showHoverTip(key) {
    var info = Scene3D.boxInfo(key);
    var p = Scene3D.project(key);
    if (!info || !p || !p.visible || key === activeKey || key === focusKey) { els.boxTip.hidden = true; return; }
    els.boxTip.innerHTML = escapeHtml(info.code + '  ' + info.name) + '<small>' + Store.posLabel(info) + '</small>';
    els.boxTip.style.left = Math.max(130, Math.min(innerWidth - 130, p.x)) + 'px';
    els.boxTip.style.top = Math.max(158, p.y) + 'px';
    els.boxTip.hidden = false;
  }

  function boxClickHandler(key) {
    if (!Store.user() || els.overlayRoot.firstChild) return;
    if (focusKey === key) {
      clearSelection();
      updateView();
    } else focusBox(key);
  }
  /* ---------------- 语音输入 ---------------- */
  function endVoice() {
    clearTimeout(recognition.timer);
    recognition = null;
    els.voiceStatus.hidden = true;
    els.searchBar.classList.remove('listening');
    els.btnVoice.classList.remove('listening');
    els.btnVoice.setAttribute('aria-pressed', 'false');
    els.btnVoice.title = '语音输入';
  }

  function cancelVoice() {
    if (!recognition) return;
    var session = recognition;
    endVoice();
    if (session.abort) {
      try { session.abort(); } catch (e) { /* 识别服务已关闭 */ }
    }
  }

  function androidInput() {
    var cap = window.Capacitor;
    return cap && (cap.platform === 'android' || (cap.getPlatform && cap.getPlatform() === 'android') ||
      (cap.Plugins && cap.Plugins.LedgerInput));
  }

  function openVoiceKeyboard() {
    // 必须在点击回调内同步聚焦，输入法才能接收语音转写的文字。
    var input = els.searchInput;
    keyboardQuery = true;
    input.focus();
    input.setSelectionRange(0, input.value.length);
    hideSuggest();
    var plugins = window.Capacitor.Plugins;
    if (plugins && plugins.LedgerInput) {
      plugins.LedgerInput.showKeyboard().catch(function () { /* 聚焦仍会请求系统键盘 */ });
    }
    toast('点键盘上的麦克风，说完后点「查找」');
  }

  function voiceError(code) {
    if (code === 'aborted') return;
    var messages = {
      'not-allowed': '浏览器未允许语音输入，请检查此网站的麦克风权限',
      'service-not-allowed': '语音服务被禁用，请检查系统语音设置',
      'audio-capture': '麦克风不可用，请检查是否被占用',
      'no-speech': '没有听清，请再说一次',
      'network': '语音服务连接失败，请检查网络或使用输入法语音',
      'language-not-supported': '请在系统语音服务中启用中文，或使用输入法语音',
      'busy': '语音服务正忙，请稍后重试',
      'insecure': '浏览器语音需要 HTTPS 或本机地址，可用输入法语音',
      'unavailable': '未检测到语音服务，请使用输入法的麦克风'
    };
    if (code !== 'no-speech' && code !== 'busy') els.searchInput.focus();
    toast(messages[code] || '语音识别失败，请重试或使用输入法语音', 'warn');
  }

  function toggleVoice() {
    if (recognition) { cancelVoice(); return; }
    if (androidInput()) { openVoiceKeyboard(); return; }
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!window.isSecureContext) { voiceError('insecure'); return; }
    if (!SR) { voiceError('unavailable'); return; }
    hideSuggest();
    els.searchInput.blur();
    els.voiceStatus.hidden = false;
    els.searchBar.classList.add('listening');
    els.btnVoice.classList.add('listening');
    els.btnVoice.setAttribute('aria-pressed', 'true');
    els.btnVoice.title = '取消语音输入';
    var session = recognition = {};
    session.timer = setTimeout(function () {
      if (recognition !== session) return;
      cancelVoice();
      voiceError('no-speech');
    }, 30000);
    function finish(text, error) {
      // 取消、切换档案柜或手动输入后，旧识别回调不能覆盖现在的搜索。
      if (recognition !== session) return;
      endVoice();
      var q = String(text || '').trim().replace(/[。？！.?!，,]+$/, '').trim();
      if (error || !q) { voiceError(error || 'no-speech'); return; }
      var compact = q.replace(/\s+/g, '');
      if (compact !== q && !Store.find(q).length && Store.find(compact).length) q = compact;
      els.searchInput.value = q;
      doSearch();
    }
    try {
      var web = new SR();
      session.abort = function () { web.abort(); };
      web.lang = 'zh-CN';
      web.interimResults = false;
      web.maxAlternatives = 1;
      web.onresult = function (e) {
        var result = e.results[e.resultIndex || 0];
        if (result && result.isFinal && result[0]) finish(result[0].transcript);
      };
      web.onerror = function (e) { finish('', e.error); };
      web.onend = function () { finish('', 'no-speech'); };
      web.start();
    } catch (e) { finish('', e.name === 'NotAllowedError' ? 'not-allowed' : 'failed'); }
  }

  // Android 系统返回键和桌面 Esc 按同样的层次退出。
  function goBack() {
    if (recognition) { cancelVoice(); return true; }
    if (els.overlayRoot.firstChild) return closeTopModal();
    if (els.searchSuggest.classList.contains('show') || document.activeElement === els.searchInput) {
      hideSuggest();
      els.searchInput.blur();
    } else if (activeKey || focusKey || els.searchInput.value) goToCabinet(cabinet);
    else if (cabinet >= 0) goToCabinet(-1);
    else return false;
    return true;
  }

  function init() {
    ['workspace','scene','searchBar','searchInput','btnVoice','voiceStatus','btnClearSearch','btnBoxDetail','btnHome','cabinetNav','cabinetLabels','locator',
      'selection','resultPager','boxTip','toastWrap','overlayRoot','searchSuggest'].forEach(function (id) {
      els[id] = document.getElementById(id);
    });
    $('#btnUser').onclick = openUserMenu;
    $('#btnDirectory').onclick = openDirectory;
    $('#resetScene').onclick = els.btnHome.onclick = function () { goToCabinet(-1); };
    els.cabinetLabels.onclick = els.cabinetNav.onclick = function (e) {
      var btn = e.target.closest('[data-cab]');
      if (btn) goToCabinet(Number(btn.dataset.cab));
    };
    $('#zoomIn').onclick = function () { Scene3D.zoomBy(0.78); };
    $('#zoomOut').onclick = function () { Scene3D.zoomBy(1 / 0.78); };
    $('#fitView').onclick = fitView;
    $('#btnSearch').onclick = function () { doSearch(); };
    $('#pgPrev').onclick = function () { stepSelection(-1); };
    $('#pgNext').onclick = function () { stepSelection(1); };
    $('#exitSelection').onclick = els.btnClearSearch.onclick = function () { goToCabinet(cabinet); };
    els.btnVoice.onclick = toggleVoice;
    if (androidInput()) {
      els.btnVoice.title = '打开键盘，使用输入法语音';
      els.btnVoice.setAttribute('aria-label', els.btnVoice.title);
      els.btnVoice.removeAttribute('aria-pressed');
    }
    $('#voiceCancel').onclick = cancelVoice;
    window.addEventListener('pagehide', cancelVoice);
    els.btnBoxDetail.onclick = function () { if (!detailKey) openBoxDetail(activeKey || focusKey); };
    els.overlayRoot.onclick = function (e) {
      if (e.target.id === 'modalBackdrop') closeTopModal();
    };
    document.addEventListener('keydown', function (e) {
      if (e.isComposing) return;
      if (e.key === 'Escape') { goBack(); return; }
      if (els.overlayRoot.firstChild || e.target === els.searchInput) return;
      if ((activeKey || focusKey) && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
        e.preventDefault();
        stepSelection(e.key === 'ArrowRight' ? 1 : -1);
      }
    });
    els.searchInput.addEventListener('keydown', function (e) {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'Enter') {
        e.preventDefault();
        doSearch(suggestIdx < 0 ? undefined : suggestIdx);
        return;
      }
      if (!suggestItems.length || !['ArrowDown','ArrowUp'].includes(e.key)) return;
      e.preventDefault();
      if (suggestIdx >= 0) $('#suggest-' + suggestIdx).classList.remove('active');
      suggestIdx = Math.max(0, Math.min(suggestIdx + (e.key === 'ArrowDown' ? 1 : -1), suggestItems.length - 1));
      var item = $('#suggest-' + suggestIdx);
      item.classList.add('active');
      item.scrollIntoView({block:'nearest'});
      els.searchInput.setAttribute('aria-activedescendant',item.id);
    });
    els.searchInput.addEventListener('input', function () {
      cancelVoice();
      hideSuggest();
      els.btnClearSearch.hidden = !els.searchInput.value;
      if (!els.searchInput.value.trim()) {
        if (activeKey) { clearSelection(); updateView(); fitView(); }
      } else suggestTimer = setTimeout(buildSuggest, 150);
    });
    els.searchInput.addEventListener('focus', function () { cancelVoice(); buildSuggest(); });
    els.searchSuggest.addEventListener('pointerdown', function (e) { e.preventDefault(); });
    els.searchSuggest.onclick = function (e) {
      var item = e.target.closest('[data-i]');
      if (item) doSearch(Number(item.dataset.i));
    };
    document.addEventListener('pointerdown', function (e) {
      if (!els.searchBar.contains(e.target)) hideSuggest();
    });
    els.searchBar.addEventListener('focusout', function (e) {
      if (e.relatedTarget && !els.searchBar.contains(e.relatedTarget)) hideSuggest();
    });
    Scene3D.onBoxHover(function (key) {
      if (key) showHoverTip(key);
      else els.boxTip.hidden = true;
    });
    Scene3D.onBoxClick(boxClickHandler);
    Scene3D.onFrame(positionLabels);
  }
  window.UI = {
    init: init,
    goBack: goBack,
    doSearch: doSearch,
    showLogin: showLogin,
    showPwdChangeModal: showPwdChangeModal,
    afterLogin: afterLogin,
    logout: logout,
    openBoxDetail: openBoxDetail,
    startCatalogPolling: startCatalogPolling,
    stopCatalogPolling: stopCatalogPolling
  };
})();
