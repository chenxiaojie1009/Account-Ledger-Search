(function () {
  'use strict';
  async function boot() {
    UI.init();
    var connecting = document.getElementById('connecting');
    var slow = setTimeout(function () { connecting.hidden = false; }, 1000);
    var state = await Store.init();
    clearTimeout(slow);
    connecting.remove();
    if (state.loggedIn) {
      if (state.mustChangePassword) {
        // 服务端已强制：未修改初始密码前所有接口不可用
        UI.showPwdChangeModal(true);
      } else {
        UI.afterLogin();
      }
    } else {
      UI.showLogin();
    }
    window.__app = {
      Store: Store,
      Scene3D: Scene3D,
      UI: UI,
      search: function (q) {
        document.getElementById('searchInput').value = q || '';
        UI.doSearch();
      }
    };
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
