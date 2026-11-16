/* 台账查找 - 三维场景（根据实拍照片建模：六个柜子、米灰/浅灰柜体、玻璃门） */
(function () {
  'use strict';

  /* ---------------- 尺寸常量 ---------------- */
  var CAB_W = 1.7, CAB_H = 2.6, CAB_D = 0.55;
  var CAB_GAP = 0.06;                      // 柜子之间缝隙（小一点）
  var CAM_FOV = 26;                        // 较小视场角：透视变形更小，柜子上下宽度一致
  var CAB_TOP = 2.6;
  var SIDE_T = 0.045;                      // 侧板厚
  var INNER_W = CAB_W - SIDE_T * 2;        // 双开柜内宽
  var BOX_D = 0.36, BOX_H = 0.50;
  var BAY_TOPS = [0.13, 0.87, 1.61];       // 每层搁板上表面
  var BOX_CENTERS = BAY_TOPS.map(function (t) { return t + BOX_H / 2; });
  var FRONT_Z = CAB_D / 2;                 // 柜前面
  var BACK_Z = -FRONT_Z + 0.02;

  /* 每层台账（档案盒）颜色：后台可自定义；默认取实拍照片的浅粉 */
  var DEFAULT_COLORS = ['#E6B8B8', '#E6B8B8', '#E6B8B8'];

  /* 档案盒标签上「可后台修改」的文字（字段与后端 DEFAULT_LABEL_CONFIG 一致） */
  var DEFAULT_LABEL_CONFIG = {
    codeLabel: '编 号', dateLabel: '档案日期', permanentText: '永久',
    department: '运行检修部', team: '检修班'
  };
  /* 单位名称：只在 logo 图片尚未加载时作为兜底文字显示 */
  var FALLBACK_ORG_NAME = '福建中闽海上风电有限公司';

  function labelConfig() {
    var cfg = (Store.labelConfig && Store.labelConfig()) || null;
    if (!cfg) return DEFAULT_LABEL_CONFIG;
    var out = {};
    for (var k in DEFAULT_LABEL_CONFIG) {
      var v = cfg[k];
      out[k] = (v === undefined || v === null) ? DEFAULT_LABEL_CONFIG[k] : v;
    }
    return out;
  }

  /* ---------------- 固定 logo ----------------
   * 台账标签顶部的单位 logo 是固定资源（www/img/logo.png），不随后台配置变化。
   * 图片带透明通道，直接叠在粉色底上；加载完成后刷新一次全部标签。 */
  var LOGO_SRC = 'img/logo.png';
  var logoImg = null;
  var logoReady = false;
  function loadLogo() {
    var img = new Image();
    img.onload = function () {
      logoImg = img;
      logoReady = true;
      refreshAllLabels();
    };
    img.onerror = function () { logoReady = false; };
    img.src = LOGO_SRC;
  }
  function refreshAllLabels() {
    if (typeof boxes === 'undefined') return;
    Object.keys(boxes).forEach(function (key) { refreshBoxLabel(key); });
  }

  function boxColor(ci, si) {
    var cab = Store.data.cabinets[ci];
    var arr = (cab && cab.shelfColors && cab.shelfColors.length) ? cab.shelfColors : DEFAULT_COLORS;
    var hex = String(arr[si] || DEFAULT_COLORS[si % DEFAULT_COLORS.length]).replace('#', '');
    var v = parseInt(hex, 16);
    return isFinite(v) ? v : 0xE6B8B8;
  }

  /* ---------------- 颜色工具 ----------------
   * 由后台配置的“粉色”派生 深 / 中 / 浅 三档配色。
   * 照片实测：浅 #E6B8B8、中 #D99694、深 #BF504D —— 同一色相，明度递减约 0.10 / 0.29。 */
  function rgbToHsl(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    var max = Math.max(r, g, b), min = Math.min(r, g, b);
    var h = 0, s = 0, l = (max + min) / 2;
    if (max !== min) {
      var d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
      else if (max === g) h = (b - r) / d + 2;
      else h = (r - g) / d + 4;
      h /= 6;
    }
    return [h, s, l];
  }
  function hue2rgb(p, q, t) {
    if (t < 0) t += 1;
    if (t > 1) t -= 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  }
  function hexStr(hex) {
    return '#' + ('000000' + (hex >>> 0).toString(16).toUpperCase()).slice(-6);
  }
  function hslToHex(h, s, l) {
    var r, g, b;
    if (s === 0) { r = g = b = l; }
    else {
      var q = l < 0.5 ? l * (1 + s) : l + s - l * s;
      var p = 2 * l - q;
      r = hue2rgb(p, q, h + 1 / 3);
      g = hue2rgb(p, q, h);
      b = hue2rgb(p, q, h - 1 / 3);
    }
    return hexStr((Math.round(r * 255) << 16) | (Math.round(g * 255) << 8) | Math.round(b * 255));
  }
  function shadeHex(hex, dl) {
    if (!isFinite(hex)) hex = 0xE6B8B8;
    var hsl = rgbToHsl((hex >> 16) & 255, (hex >> 8) & 255, hex & 255);
    return hslToHex(hsl[0], hsl[1], Math.max(0.05, Math.min(0.96, hsl[2] + dl)));
  }
  function labelTones(hex) {
    return { dark: shadeHex(hex, -0.29), mid: shadeHex(hex, -0.10), light: hexStr(hex) };
  }

  var binderTexCache = {};
  function binderTexture(ci, si) {
    var key = ci + '-' + si;
    // 盒体（侧面/顶面）用深色档，正面标签顶部的深色块与之呼应
    if (!binderTexCache[key]) binderTexCache[key] = makeBinderTexture(shadeHex(boxColor(ci, si), -0.29));
    return binderTexCache[key];
  }

  /* 单开柜宽度为双开柜的一半，高度不变 */
  function cabDoorWidth(cab) {
    return (cab && cab.doorType === 'single') ? CAB_W * 0.5 : CAB_W;
  }
  function shelfUsableWidth(ci) {
    var cab = Store.data.cabinets[ci];
    return (cabDoorWidth(cab) - SIDE_T * 2) - 0.03;
  }
  var cabPositions = [];      // 每柜中心 x（已居中到 0）
  var rowHalf = 2.0;          // 整排柜子半宽
  function computeLayout() {
    cabPositions = [];
    var x = 0;
    Store.data.cabinets.forEach(function (c) {
      var w = cabDoorWidth(c);
      cabPositions.push(x + w / 2);
      x += w + CAB_GAP;
    });
    rowHalf = Math.max(1.5, (x - CAB_GAP) / 2);
    // 先按柜子边缘居中
    for (var i = 0; i < cabPositions.length; i++) cabPositions[i] -= rowHalf;
    // 再按“所有台账盒子”的实际左右边缘求内容中心，整体平移，保证视觉完全居中
    var left = Infinity, right = -Infinity;
    Store.data.cabinets.forEach(function (c, ci) {
      var uw = shelfUsableWidth(ci);
      c.shelves.forEach(function (shelf, si) {
        var n = shelf.length;
        if (!n) return;
        var w = uw / n;
        var x0 = cabPositions[ci] - uw / 2 + w * 0.5;
        var x1 = cabPositions[ci] - uw / 2 + w * (n - 0.5);
        if (x0 < left) left = x0;
        if (x1 > right) right = x1;
      });
    });
    var center = (left + right) / 2;
    for (var j = 0; j < cabPositions.length; j++) cabPositions[j] -= center;
    rowHalf -= center;
  }

  /* ---------------- 基础 ---------------- */
  var container, renderer, camera, controls, scene;
  var raycaster = new THREE.Raycaster();
  var pointerNdc = new THREE.Vector2();
  var boxes = {};        // key -> box record
  var boxMeshes = [];    // raycast targets
  var cabinetGroups = [];
  var hoverKey = null, markerKey = null, dimKey = null;
  var adminMode = false;
  var clock = new THREE.Clock();
  var tweens = [];
  var markerGroup = null, markerFrames = [];

  var onHoverCb = null, onClickCb = null, onFrameCb = null;

  function cabinetCount() { return (Store.data.cabinets && Store.data.cabinets.length) || 6; }
  function cabinetHalf() { return rowHalf; }

  /* ---------------- 缓动 ---------------- */
  function easeInOutCubic(t) { return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }
  function easeOutCubic(t) { return 1 - Math.pow(1 - t, 3); }
  function easeOutBack(t) { var c = 1.70158; return 1 + (c + 1) * Math.pow(t - 1, 3) + c * Math.pow(t - 1, 2); }

  function addTween(dur, ease, onUpdate, onDone, type) {
    tweens.push({ t0: clock.elapsedTime, dur: dur, ease: ease, onUpdate: onUpdate, onDone: onDone, type: type || '' });
  }
  // 取消指定类型的进行中动画（如相机飞行动画），避免连续点击时多个相机 tween 叠加互相覆盖
  function cancelTweens(type) {
    if (!type) return;
    tweens = tweens.filter(function (tw) { return tw.type !== type; });
  }

  function boxKey(ci, si, bi) { return ci + '-' + si + '-' + bi; }

  /* ---------------- 档案盒贴图 ---------------- */
  function makeBinderTexture(hex) {
    var c = document.createElement('canvas');
    c.width = 128; c.height = 256;
    var ctx = c.getContext('2d');
    var r = (hex >> 16) & 255, g = (hex >> 8) & 255, b = hex & 255;
    ctx.fillStyle = 'rgb(' + r + ',' + g + ',' + b + ')';
    ctx.fillRect(0, 0, 128, 256);
    // 顶部标签条
    ctx.fillStyle = 'rgba(255,255,255,0.35)';
    ctx.fillRect(0, 0, 128, 46);
    ctx.fillStyle = 'rgba(0,0,0,0.10)';
    ctx.fillRect(0, 46, 128, 3);
    // 竖向书脊折痕
    var vg = ctx.createLinearGradient(0, 0, 128, 0);
    vg.addColorStop(0, 'rgba(0,0,0,0.16)');
    vg.addColorStop(0.5, 'rgba(255,255,255,0.06)');
    vg.addColorStop(1, 'rgba(0,0,0,0.18)');
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, 128, 256);
    var i;
    for (i = 0; i < 120; i++) {
      var x = Math.random() * 128, y = Math.random() * 256;
      ctx.fillStyle = 'rgba(' + Math.max(0, Math.min(255, r + (Math.random() - 0.5) * 18)) + ',' +
        Math.max(0, Math.min(255, g + (Math.random() - 0.5) * 18)) + ',' +
        Math.max(0, Math.min(255, b + (Math.random() - 0.5) * 18)) + ',0.06)';
      ctx.fillRect(x, y, 1, 1 + Math.random() * 2);
    }
    var tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.minFilter = THREE.LinearFilter;
    tex.encoding = THREE.sRGBEncoding;
    return tex;
  }

  /* ---------------- 木纹/柜体贴图（米灰柜） ---------------- */
  function makeWoodTexture(base, grain, grainAlpha, repeats) {
    var c = document.createElement('canvas');
    c.width = 256; c.height = 256;
    var ctx = c.getContext('2d');
    ctx.fillStyle = base;
    ctx.fillRect(0, 0, 256, 256);
    var vg = ctx.createLinearGradient(0, 0, 0, 256);
    vg.addColorStop(0, 'rgba(255,255,255,0.08)');
    vg.addColorStop(0.5, 'rgba(0,0,0,0.02)');
    vg.addColorStop(1, 'rgba(0,0,0,0.10)');
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, 256, 256);
    for (var i = 0; i < 58; i++) {
      var y = Math.random() * 256;
      var h = 0.8 + Math.random() * 2.4;
      ctx.strokeStyle = grain;
      ctx.globalAlpha = 0.04 + Math.random() * grainAlpha;
      ctx.lineWidth = h;
      ctx.beginPath();
      ctx.moveTo(-10, y);
      ctx.bezierCurveTo(64, y + (Math.random() * 8 - 4), 192, y + (Math.random() * 8 - 4), 266, y + (Math.random() * 5 - 2.5));
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    var tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeats || 1, repeats || 1);
    tex.minFilter = THREE.LinearFilter;
    tex.encoding = THREE.sRGBEncoding;
    return tex;
  }

  /* ---------------- 材质（米灰/浅灰柜，优化质感） ---------------- */
  var matBody = new THREE.MeshLambertMaterial({ map: makeWoodTexture('#C2BBB2', '#A89F94', 0.08, 1) });
  var matBoard = new THREE.MeshLambertMaterial({ map: makeWoodTexture('#B6AEA4', '#9A9186', 0.10, 1) });
  var matBack = new THREE.MeshLambertMaterial({ map: makeWoodTexture('#AEA69C', '#928A7F', 0.10, 1) });
  var matPlinth = new THREE.MeshLambertMaterial({ map: makeWoodTexture('#9E968C', '#857D74', 0.10, 1) });
  var matDoor = new THREE.MeshLambertMaterial({ map: makeWoodTexture('#C9C2B9', '#ADA59B', 0.07, 1) });
  var matFrame = new THREE.MeshLambertMaterial({ map: makeWoodTexture('#ABA399', '#90887E', 0.10, 1) });
  var matHandle = new THREE.MeshPhongMaterial({ color: 0x7A746C, shininess: 80, specular: 0xBBBBBB });
  var matGlass = new THREE.MeshPhongMaterial({
    color: 0xd8e8f2, transparent: true, opacity: 0.10,
    shininess: 100, specular: 0x88aacc, depthWrite: false,
    reflectivity: 0.3
  });
  var matFloor = new THREE.MeshLambertMaterial({ color: 0xE8ECF2 });

  function roundedBox(w, h, d, mat, radius) {
    var geo = new THREE.RoundedBoxGeometry(w, h, d, 2, radius || 0.02);
    var m = new THREE.Mesh(geo, mat);
    m.castShadow = false; m.receiveShadow = false;
    return m;
  }

  /* ---------------- 标签贴图 ---------------- */
  function roundRectPath(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  function makeLabelTexture(rec, aspect) {
    /* 画布按盒子正面的真实长宽比绘制；像素总量超过预算时等比例缩小画布宽度，
     * 而不是把高度截断——否则窄盒子（每层 40~60 个）的标签会被纵向拉伸变形。 */
    var PIXEL_BUDGET = 256 * 1536;
    var cw = 256;
    var ch = Math.max(320, Math.round(cw * aspect));
    if (cw * ch > PIXEL_BUDGET) {
      var k = Math.sqrt(PIXEL_BUDGET / (cw * ch));
      cw = Math.max(64, Math.round(cw * k));
      ch = Math.max(320, Math.round(cw * aspect));
    }
    var canvas = document.createElement('canvas');
    canvas.width = cw; canvas.height = ch;
    var ctx = canvas.getContext('2d');

    var cfg = labelConfig();
    var tones = labelTones(rec.color != null ? rec.color : boxColor(rec.ci || 0, rec.si || 0));
    var FONT_FAMILY = '"Microsoft YaHei", "PingFang SC", sans-serif';
    var INK = '#111111';

    /* 竖向分区比例：逐段取自实拍照片测量（正面 16→739px 归一化） */
    var FT = 0.004, F_BLOCK = 0.101, F_LOGO = 0.163, F_CLAB = 0.195, F_CVAL = 0.295,
      F_NAME_TOP = 0.307, F_NAME_BOT = 0.705, F_NAME_END = 0.762, F_DATE = 0.816,
      F_GAP = 0.842, F_DEPT = 0.942, F_BOT = 0.998;
    var pad = Math.round(cw * 0.022);
    var x0 = pad, x1 = cw - pad, W = x1 - x0;
    var radius = Math.round(cw * 0.03);
    function y(f) { return Math.round(f * ch); }
    function line(f, lw) {
      ctx.strokeStyle = tones.mid;
      ctx.lineWidth = Math.max(1, lw || Math.round(cw * 0.008));
      ctx.beginPath();
      ctx.moveTo(x0, y(f));
      ctx.lineTo(x1, y(f));
      ctx.stroke();
    }

    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, cw, ch);

    /* 1) 顶部深色块 */
    ctx.fillStyle = tones.dark;
    ctx.fillRect(x0, y(FT), W, y(F_BLOCK) - y(FT));
    line(F_BLOCK);

    /* 2) 固定单位 logo（图片自带单位名称），资源未就绪时退回单位名称文字 */
    var logoTop = y(F_BLOCK), logoBot = y(F_LOGO), logoH = logoBot - logoTop;
    ctx.fillStyle = tones.light;
    ctx.fillRect(x0, logoTop, W, logoH);
    if (logoReady && logoImg && logoImg.width > 0) {
      var maxW = W * 0.94, maxH = logoH * 0.84;
      var ratio = logoImg.width / logoImg.height;
      var dw = maxW, dh = dw / ratio;
      if (dh > maxH) { dh = maxH; dw = dh * ratio; }
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(logoImg,
        Math.round((cw - dw) / 2), Math.round(logoTop + (logoH - dh) / 2),
        Math.round(dw), Math.round(dh));
    } else if (FALLBACK_ORG_NAME) {
      autoFont(ctx, FALLBACK_ORG_NAME, W * 0.9, logoH * 0.6, FONT_FAMILY);
      ctx.fillStyle = INK;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(FALLBACK_ORG_NAME, cw / 2, logoTop + logoH / 2);
    }
    line(F_LOGO);

    /* 3) 「编号」标题行（白底，字距拉开） */
    var labTop = y(F_LOGO), labBot = y(F_CLAB), labH = labBot - labTop;
    var labText = cfg.codeLabel || '编号';
    var labFont = Math.max(7, Math.min(Math.floor(labH * 0.45), Math.floor(W * 0.34)));
    ctx.fillStyle = INK;
    drawSpaced(ctx, labText, cw / 2, labTop + labH / 2, W * 0.66, labFont, FONT_FAMILY);
    line(F_CLAB);

    /* 4) 编号值（放不下时逐字竖排，对应窄盒子的观感） */
    var cTop = y(F_CLAB), cBot = y(F_CVAL), cH = cBot - cTop;
    var codeStr = String(rec.code || '').trim();
    ctx.fillStyle = tones.light;
    ctx.fillRect(x0, cTop, W, cH);
    if (codeStr) {
      ctx.fillStyle = INK;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      var cf = Math.max(7, Math.floor(cH * 0.20));
      ctx.font = 'bold ' + cf + 'px ' + FONT_FAMILY;
      if (ctx.measureText(codeStr).width <= W * 0.86) {
        ctx.fillText(codeStr, cw / 2, cTop + cH / 2);
      } else {
        var n = codeStr.length;
        var vf = Math.max(7, Math.min(Math.floor(W * 0.66), Math.floor(cH / n * 0.72)));
        ctx.font = 'bold ' + vf + 'px ' + FONT_FAMILY;
        var step = cH / n;
        for (var ci2 = 0; ci2 < n; ci2++) ctx.fillText(codeStr.charAt(ci2), cw / 2, cTop + step * (ci2 + 0.5));
      }
    }
    line(F_CVAL);

    /* 5) 名称框：白底 + 粉框 + 竖向名称 */
    var nTop = y(F_NAME_TOP), nBot = y(F_NAME_BOT);
    var nx0 = cw * 0.088, nx1 = cw * 0.912;
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(nx0, nTop, nx1 - nx0, nBot - nTop);
    ctx.strokeStyle = tones.mid;
    ctx.lineWidth = Math.max(2, Math.round(cw * 0.011));
    ctx.strokeRect(nx0, nTop, nx1 - nx0, nBot - nTop);
    var nameChars = String(rec.name || '').split('');
    if (nameChars.length) {
      var boxW = nx1 - nx0, boxH = nBot - nTop;
      var nf = Math.max(7, Math.floor(Math.min(boxW * 0.72, boxH / nameChars.length * 0.79)));
      ctx.font = 'bold ' + nf + 'px ' + FONT_FAMILY;
      ctx.fillStyle = INK;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      var nStep = Math.min(boxH / nameChars.length, nf * 1.16);
      var nStart = nTop + (boxH - nStep * nameChars.length) / 2 + nStep / 2;
      for (var ni = 0; ni < nameChars.length; ni++) {
        ctx.fillText(nameChars[ni], cw / 2, nStart + ni * nStep);
      }
    }
    line(F_NAME_END);

    /* 6) 档案日期（年份 或 永久） */
    var dTop = y(F_NAME_END), dBot = y(F_DATE), dH = dBot - dTop;
    ctx.fillStyle = tones.light;
    ctx.fillRect(x0, dTop, W, dH);
    var dateVal = archiveDateText(rec.archiveDate, cfg);
    var dateLab = cfg.dateLabel || '档案日期';
    ctx.fillStyle = INK;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    if (dateVal) {
      autoFont(ctx, dateLab, W * 0.78, dH * 0.25, FONT_FAMILY);
      ctx.fillText(dateLab, cw / 2, dTop + dH * 0.33);
      autoFont(ctx, dateVal, W * 0.8, dH * 0.28, FONT_FAMILY);
      ctx.fillText(dateVal, cw / 2, dTop + dH * 0.7);
    } else {
      autoFont(ctx, dateLab, W * 0.78, dH * 0.42, FONT_FAMILY);
      ctx.fillText(dateLab, cw / 2, dTop + dH / 2);
    }
    line(F_DATE);

    /* 7) 部门 / 班组 */
    var pTop = y(F_GAP), pBot = y(F_DEPT), pH = pBot - pTop;
    ctx.fillStyle = tones.light;
    ctx.fillRect(x0, pTop, W, pH);
    var dept = cfg.department || '';
    var team = cfg.team || '';
    ctx.fillStyle = INK;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    if (dept && team) {
      autoFont(ctx, dept, W * 0.82, pH * 0.155, FONT_FAMILY);
      ctx.fillText(dept, cw / 2, pTop + pH * 0.25);
      var half = Math.min(W * 0.22, cw * 0.19);
      ctx.strokeStyle = INK;
      ctx.lineWidth = Math.max(2, Math.round(cw * 0.012));
      ctx.beginPath();
      ctx.moveTo(cw / 2 - half, pTop + pH * 0.5);
      ctx.lineTo(cw / 2 + half, pTop + pH * 0.5);
      ctx.stroke();
      autoFont(ctx, team, W * 0.82, pH * 0.155, FONT_FAMILY);
      ctx.fillText(team, cw / 2, pTop + pH * 0.75);
    } else {
      var only = dept || team;
      if (only) {
        autoFont(ctx, only, W * 0.82, pH * 0.30, FONT_FAMILY);
        ctx.fillText(only, cw / 2, pTop + pH / 2);
      }
    }
    line(F_DEPT);

    /* 8) 整幅外框 */
    ctx.strokeStyle = tones.mid;
    ctx.lineWidth = Math.max(2, Math.round(cw * 0.012));
    roundRectPath(ctx, x0, y(FT), W, y(F_BOT) - y(FT), radius);
    ctx.stroke();

    var tex = new THREE.CanvasTexture(canvas);
    tex.minFilter = THREE.LinearFilter;
    tex.encoding = THREE.sRGBEncoding;
    return tex;
  }

  /* 档案日期显示：空 = 不显示；永久；年份补「年」 */
  function archiveDateText(v, cfg) {
    var s = String(v == null ? '' : v).trim();
    if (!s) return '';
    if (s === '永久' || s === '无期限' || s === '长期' || s === '永久保存') return cfg.permanentText || '永久';
    return /^\d{4}$/.test(s) ? s + ' 年' : s;
  }

  /* 居中并拉开字距（如「编 号」） */
  function drawSpaced(ctx, text, cx, cy, span, font, family) {
    var chars = String(text || '').replace(/\s+/g, '').split('');
    if (!chars.length) return;
    ctx.font = 'bold ' + font + 'px ' + family;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    if (chars.length === 1) { ctx.fillText(chars[0], cx, cy); return; }
    // 照片里「编 号」两字横向拉开约 4 个字宽，这里据此放大字距
    var step = Math.min(span / (chars.length - 1), font * 4.0);
    var total = step * (chars.length - 1);
    for (var i = 0; i < chars.length; i++) ctx.fillText(chars[i], cx - total / 2 + i * step, cy);
  }

  /* 在给定宽高内自动缩字号，返回最终字号 */
  function autoFont(ctx, text, maxW, maxH, family) {
    var size = Math.max(6, Math.floor(maxH));
    for (; size > 6; size--) {
      ctx.font = 'bold ' + size + 'px ' + family;
      if (ctx.measureText(String(text)).width <= maxW) break;
    }
    ctx.font = 'bold ' + size + 'px ' + family;
    return size;
  }

  function boxLabelMesh(rec) {
    var w = rec.dims.w * 0.96, h = rec.dims.h * 0.94;
    var aspect = h / w;
    var label = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ map: makeLabelTexture(rec, aspect), transparent: false })
    );
    label.position.z = rec.dims.d / 2 + 0.006;
    return label;
  }

  /* ---------------- 缩放时显示的台账名称 Sprite（已移除：名称仅保留在档案盒本体标签上） ---------------- */

  function makePlaqueTexture(text) {
    var canvas = document.createElement('canvas');
    canvas.width = 256; canvas.height = 64;
    var ctx = canvas.getContext('2d');
    ctx.fillStyle = '#C5BEB5';
    ctx.fillRect(0, 0, 256, 64);
    ctx.strokeStyle = 'rgba(90,80,66,0.5)';
    ctx.lineWidth = 4;
    ctx.strokeRect(6, 6, 244, 52);
    ctx.fillStyle = '#4f483f';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = 'bold 30px "Microsoft YaHei", "PingFang SC", sans-serif';
    ctx.fillText(text, 128, 34);
    var tex = new THREE.CanvasTexture(canvas);
    tex.minFilter = THREE.LinearFilter;
    tex.encoding = THREE.sRGBEncoding;
    return tex;
  }

  /* ---------------- 场景构建 ---------------- */
  function buildLights() {
    // 环境光：暖白 + 冷蓝双色调，更有层次
    scene.add(new THREE.HemisphereLight(0xf5f8ff, 0xe8ecf2, 0.7));
    // 主光：右上方暖色
    var key = new THREE.DirectionalLight(0xfff8ee, 1.1);
    key.position.set(5, 9, 7);
    scene.add(key);
    // 补光：左方冷色
    var fill = new THREE.DirectionalLight(0xe8f0ff, 0.5);
    fill.position.set(-5, 4, 8);
    scene.add(fill);
    // 轮廓光：后方冷白
    var rim = new THREE.DirectionalLight(0xffffff, 0.6);
    rim.position.set(0, 7, -6);
    scene.add(rim);
    // 底部微弱反光
    var bounce = new THREE.DirectionalLight(0xf0f4ff, 0.25);
    bounce.position.set(0, -2, 4);
    scene.add(bounce);
  }

  function buildBackdrop() {
    var c = document.createElement('canvas');
    c.width = 16; c.height = 512;
    var ctx = c.getContext('2d');
    var grad = ctx.createLinearGradient(0, 0, 0, 512);
    grad.addColorStop(0, '#f8faff');
    grad.addColorStop(0.4, '#f2f6fc');
    grad.addColorStop(0.75, '#edf1f8');
    grad.addColorStop(1, '#e6ebf4');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 16, 512);
    var tex = new THREE.CanvasTexture(c);
    tex.encoding = THREE.sRGBEncoding;
    scene.background = tex;
    scene.fog = new THREE.Fog(0xf0f4fa, 12, 28);
  }

  function buildFloor() {
    var floor = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), matFloor);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.001;
    scene.add(floor);

    // 地面网格（微妙）
    var gridHelper = new THREE.GridHelper(40, 40, 0xd0d8e4, 0xe2e8f0);
    gridHelper.position.y = 0.003;
    gridHelper.material.transparent = true;
    gridHelper.material.opacity = 0.35;
    scene.add(gridHelper);

    var c = document.createElement('canvas');
    c.width = 512; c.height = 160;
    var ctx = c.getContext('2d');
    var grad = ctx.createRadialGradient(256, 70, 10, 256, 70, 280);
    grad.addColorStop(0, 'rgba(40,60,95,0.28)');
    grad.addColorStop(0.6, 'rgba(40,60,95,0.10)');
    grad.addColorStop(1, 'rgba(40,60,95,0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 512, 160);
    var st = new THREE.CanvasTexture(c);
    var shadowW = cabinetHalf() * 2 + 1.6;
    var shadowPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(shadowW, 1.8),
      new THREE.MeshBasicMaterial({ map: st, transparent: true, depthWrite: false })
    );
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.position.y = 0.004;
    shadowPlane.userData.isFloorShadow = true;
    scene.add(shadowPlane);
  }

  function clearCabinets() {
    cabinetGroups.forEach(function (g) {
      scene.remove(g);
      g.traverse(function (o) {
        if (o.geometry) o.geometry.dispose();
        // 材质与贴图为多个柜子共享，dispose 会破坏后续重建，因此只释放几何体
      });
    });
    cabinetGroups = [];
  }

  function buildCabinet(cx, cab) {
    var group = new THREE.Group();
    group.position.x = cx;
    scene.add(group);
    cabinetGroups.push(group);

    var w = cabDoorWidth(cab);            // 单开柜宽度为双开柜一半，高度不变
    var innerW = w - SIDE_T * 2;
    var hw = w / 2, hh = CAB_H / 2;
    var sx = hw - SIDE_T / 2;
    function addBox(bw, h, d, mat, x, y, z, radius) {
      var m = roundedBox(bw, h, d, mat, radius);
      m.position.set(x, y, z);
      group.add(m);
      return m;
    }

    // 侧板
    addBox(SIDE_T, CAB_H, CAB_D, matBody, -sx, hh, 0, 0.012);
    addBox(SIDE_T, CAB_H, CAB_D, matBody, sx, hh, 0, 0.012);

    // 背板
    var backH = 2.31 - 0.09;
    addBox(innerW, backH, 0.02, matBack, 0, 0.09 + backH / 2, BACK_Z, 0.006);

    // 底座
    addBox(innerW - 0.02, 0.09, CAB_D - 0.06, matPlinth, 0, 0.045, 0, 0.008);

    // 搁板（3层）
    [0.11, 0.85, 1.59].forEach(function (y) {
      addBox(w, 0.04, CAB_D, matBoard, 0, y, 0, 0.008);
    });

    // 顶板与冠线
    addBox(w, 0.16, CAB_D + 0.02, matBody, 0, 2.31 + 0.08, 0.01, 0.02);
    addBox(w + 0.02, 0.13, CAB_D + 0.04, matBoard, 0, 2.6 - 0.065, 0.012, 0.02);

    // 玻璃柜门 + 门框（对开/单开）
    addGlassFront(group, cab.doorType, innerW);

    // 柜号牌
    var plaque = new THREE.Mesh(
      new THREE.PlaneGeometry(0.3, 0.085),
      new THREE.MeshBasicMaterial({ map: makePlaqueTexture(cab.name), transparent: false })
    );
    plaque.position.set(0, 2.535, FRONT_Z + 0.03);
    group.add(plaque);
    return group;
  }

  function addGlassFront(group, doorType, glassW) {
    var z = FRONT_Z + 0.02;
    var yb = 0.14, yt = 2.29;
    var glassH = yt - yb;
    // 玻璃
    var glass = roundedBox(glassW, glassH, 0.015, matGlass, 0.005);
    glass.position.set(0, (yb + yt) / 2, z);
    group.add(glass);

    var t = 0.032, d = 0.02, zf = z + 0.008;
    function bar(w, h, x, y) {
      var m = roundedBox(w, h, d, matFrame, 0.008);
      m.position.set(x, y, zf);
      group.add(m);
    }
    bar(glassW, t, 0, yb);       // 下
    bar(glassW, t, 0, yt);       // 上
    bar(t, glassH, -glassW / 2, (yb + yt) / 2);
    bar(t, glassH, glassW / 2, (yb + yt) / 2);
    // 对开柜中间不再添加竖直分隔条，避免遮挡正中位置台账名称；玻璃门不再添加把手
  }

  /* ---------------- 档案盒 ---------------- */
  function boxDims(ci, si, count) {
    var w = shelfUsableWidth(ci) / count;
    return { w: w, h: BOX_H, d: BOX_D };
  }

  function boxCenterX(ci, bi, count) {
    var uw = shelfUsableWidth(ci);
    var w = uw / count;
    return cabPositions[ci] - uw / 2 + w * (bi + 0.5);
  }

  function createBoxMesh(key, ci, si, bi, name, code, count) {
    var dims = boxDims(ci, si, count);
    var color = boxColor(ci, si);
    var archiveDate = Store.archiveDateOf(ci, si, bi);
    var mat = new THREE.MeshPhongMaterial({
      map: binderTexture(ci, si),
      shininess: 18,
      specular: 0x222222,
      transparent: true, opacity: 1
    });
    var mesh = roundedBox(dims.w, dims.h, dims.d, mat, 0.012);
    mesh.userData.key = key;
    mesh.userData.baseMat = mat;

    var group = new THREE.Group();
    group.add(mesh);
    group.add(boxLabelMesh({
      dims: dims, name: name, code: code, archiveDate: archiveDate,
      color: color, ci: ci, si: si
    }));

    var x = boxCenterX(ci, bi, count);
    var rec = {
      key: key, ci: ci, si: si, bi: bi, name: name, code: code, archiveDate: archiveDate,
      group: group, mesh: mesh, mat: mat, color: color,
      basePos: new THREE.Vector3(x, BOX_CENTERS[si], FRONT_Z - dims.d / 2),
      dims: dims
    };
    group.position.copy(rec.basePos);
    return rec;
  }

  function ensureBoxes() {
    Store.data.cabinets.forEach(function (c, ci) {
      c.shelves.forEach(function (shelf, si) {
        var count = shelf.length;
        shelf.forEach(function (name, bi) {
          var key = boxKey(ci, si, bi);
          if (boxes[key]) return;
          var rec = createBoxMesh(key, ci, si, bi, name, Store.codeOf(ci, si, bi), count);
          boxes[key] = rec;
          scene.add(rec.group);
          boxMeshes.push(rec.mesh);
        });
      });
    });
  }

  function rebuildBoxMesh(key) {
    var rec = boxes[key];
    rec.name = Store.data.cabinets[rec.ci].shelves[rec.si][rec.bi];
    rec.code = Store.codeOf(rec.ci, rec.si, rec.bi);
    rec.archiveDate = Store.archiveDateOf(rec.ci, rec.si, rec.bi);
    rec.color = boxColor(rec.ci, rec.si);
    var dims = boxDims(rec.ci, rec.si, Store.data.cabinets[rec.ci].shelves[rec.si].length);
    rec.dims = dims;
    var cnt = Store.data.cabinets[rec.ci].shelves[rec.si].length;
    rec.basePos = new THREE.Vector3(
      boxCenterX(rec.ci, rec.bi, cnt),
      BOX_CENTERS[rec.si], FRONT_Z - dims.d / 2
    );

    var idx = boxMeshes.indexOf(rec.mesh);
    if (idx >= 0) boxMeshes.splice(idx, 1);
    rec.group.remove(rec.mesh);
    rec.mesh.geometry.dispose();
    rec.group.children.forEach(function (child) {
      rec.group.remove(child);
      if (child.geometry) child.geometry.dispose();
      if (child.material) {
        if (child.material.map) child.material.map.dispose();
        child.material.dispose();
      }
    });
    rec.mesh = roundedBox(dims.w, dims.h, dims.d, rec.mat, 0.012);
    rec.mesh.userData.key = rec.key;
    rec.group.add(rec.mesh);
    boxMeshes.push(rec.mesh);

    rec.group.add(boxLabelMesh(rec));
  }

  function animateLayout(animate) {
    Object.keys(boxes).forEach(function (key) { rebuildBoxMesh(key); });

    if (animate) {
      Object.keys(boxes).forEach(function (key, i) {
        var rec = boxes[key];
        rec.group.scale.setScalar(0.001);
        addTween(0.55 + Math.min(i * 0.008, 0.4), easeOutBack, function (k) {
          rec.group.scale.setScalar(Math.max(0.001, k));
        });
      });
      var starts = {};
      Object.keys(boxes).forEach(function (key) { starts[key] = boxes[key].group.position.clone(); });
      addTween(0.7, easeOutCubic, function (k) {
        Object.keys(boxes).forEach(function (key) {
          boxes[key].group.position.lerpVectors(starts[key], boxes[key].basePos, k);
        });
      });
    } else {
      Object.keys(boxes).forEach(function (key) {
        var rec = boxes[key];
        rec.group.position.copy(rec.basePos);
        rec.group.scale.setScalar(1);
      });
    }
  }

  function rebuildShelf(ci, si) {
    var shelf = Store.data.cabinets[ci].shelves[si];
    var count = shelf.length;
    var starts = {};
    shelf.forEach(function (name, bi) {
      var key = boxKey(ci, si, bi);
      if (!boxes[key]) {
        var rec = createBoxMesh(key, ci, si, bi, name, Store.codeOf(ci, si, bi), count);
        boxes[key] = rec;
        scene.add(rec.group);
        boxMeshes.push(rec.mesh);
        rec.group.scale.setScalar(0.001);
        addTween(0.5, easeOutBack, function (k) {
          rec.group.scale.setScalar(Math.max(0.001, k));
        });
      }
    });
    Object.keys(boxes).forEach(function (key) {
      var rec = boxes[key];
      if (rec.ci !== ci || rec.si !== si) return;
      if (rec.bi >= count) {
        var g = rec.group;
        addTween(0.25, easeOutCubic, function (k) {
          g.scale.setScalar(1 - k);
        }, function () {
          scene.remove(g);
          g.traverse(function (o) {
            if (o.geometry) o.geometry.dispose();
            if (o.material) {
              if (o.material.map) o.material.map.dispose();
              o.material.dispose();
            }
          });
          var idx = boxMeshes.indexOf(rec.mesh);
          if (idx >= 0) boxMeshes.splice(idx, 1);
          if (markerKey === key) clearMarker();
          delete boxes[key];
        });
      }
    });
    Object.keys(boxes).forEach(function (key) {
      var rec = boxes[key];
      if (rec.ci !== ci || rec.si !== si || rec.bi >= count) return;
      starts[key] = rec.group.position.clone();
      rebuildBoxMesh(key);
    });
    addTween(0.55, easeOutCubic, function (k) {
      Object.keys(boxes).forEach(function (key) {
        var rec = boxes[key];
        if (rec.ci !== ci || rec.si !== si || rec.bi >= count) return;
        if (starts[key]) rec.group.position.lerpVectors(starts[key], rec.basePos, k);
      });
    });
  }

  function refreshBoxLabel(key) {
    var rec = boxes[key];
    if (!rec) return;
    rec.name = Store.data.cabinets[rec.ci].shelves[rec.si][rec.bi];
    rec.code = Store.codeOf(rec.ci, rec.si, rec.bi);
    rec.archiveDate = Store.archiveDateOf(rec.ci, rec.si, rec.bi);
    // 移除旧的标签和名称 sprite（保留 mesh，即第一个子对象）
    var toRemove = [];
    rec.group.children.forEach(function (child, i) {
      if (i > 0) toRemove.push(child);
    });
    toRemove.forEach(function (child) {
      rec.group.remove(child);
      if (child.geometry) child.geometry.dispose();
      if (child.material) {
        if (child.material.map) child.material.map.dispose();
        child.material.dispose();
      }
    });
    rec.group.add(boxLabelMesh(rec));
  }

  /* ---------------- 标记框 ---------------- */
  function clearMarker() {
    if (markerGroup) {
      // 修复：markerGroup 在 showMarker() 里是挂在档案盒 group 下的
      // （rec.group.add(markerGroup)），旧代码只执行 scene.remove(markerGroup)，
      // 对它没有任何作用——于是橙色的高亮框与光晕会一直留在盒子上，
      // 清空搜索 / 回主页后也不消失。这里改为从它真正的父节点上摘除。
      if (markerGroup.parent) markerGroup.parent.remove(markerGroup);
      else scene.remove(markerGroup);
      markerGroup.traverse(function (o) {
        if (o.geometry) o.geometry.dispose();
        if (o.material) o.material.dispose();
      });
      markerGroup = null;
      markerFrames = [];
    }
    markerKey = null;
  }

  function showMarker(key) {
    clearMarker();
    var rec = boxes[key];
    if (!rec) return;
    markerKey = key;
    var d = rec.dims;
    markerGroup = new THREE.Group();
    var geos = [
      { s: 1.12, color: 0xFF7A2E, phase: 0, weight: 1 },
      { s: 1.24, color: 0xFFB070, phase: Math.PI / 2, weight: 2 }
    ];
    geos.forEach(function (spec) {
      var geo = new THREE.EdgesGeometry(new THREE.BoxGeometry(d.w * spec.s, d.h * spec.s, d.d * spec.s));
      var mat = new THREE.LineBasicMaterial({ color: spec.color, transparent: true, opacity: 0.9 });
      var line = new THREE.LineSegments(geo, mat);
      line.userData = spec;
      markerGroup.add(line);
      markerFrames.push(line);
    });
    // 背后光晕面
    var glowGeo = new THREE.PlaneGeometry(d.w * 2.2, d.h * 2.2);
    var glowMat = new THREE.MeshBasicMaterial({
      color: 0xFF7A2E, transparent: true, opacity: 0.10,
      depthWrite: false, side: THREE.DoubleSide
    });
    var glow = new THREE.Mesh(glowGeo, glowMat);
    glow.position.z = -d.d / 2 - 0.02;
    glow.userData.isGlow = true;
    markerGroup.add(glow);
    markerFrames.push(glow);
    rec.group.add(markerGroup);
  }

  function updateMarker(t) {
    if (!markerGroup) return;
    markerFrames.forEach(function (obj) {
      if (obj.userData.isGlow) {
        var pulse = 0.5 + 0.5 * Math.sin(t * 4);
        obj.material.opacity = 0.06 + pulse * 0.12;
        var s = 1 + pulse * 0.15;
        obj.scale.set(s, s, 1);
      } else {
        var s = obj.userData.s;
        var pulse = 0.5 + 0.5 * Math.sin(t * 5 + obj.userData.phase);
        obj.scale.setScalar(1 + pulse * 0.05);
        obj.material.opacity = 0.4 + pulse * 0.55;
      }
    });
  }

  /* ---------------- 明暗 ---------------- */
  function setDimTarget(key) {
    dimKey = key;
    Object.keys(boxes).forEach(function (k) {
      var rec = boxes[k];
      var target = key === k;
      rec.mat.opacity = target ? 1 : 0.18;
      rec.mat.emissive.setHex(target ? 0x553311 : 0x000000);
      rec.mat.emissiveIntensity = target ? 0.4 : 0;
    });
  }

  function clearDim() {
    dimKey = null;
    Object.keys(boxes).forEach(function (k) {
      var rec = boxes[k];
      rec.mat.opacity = 1;
      rec.mat.emissive.setHex(0x000000);
      rec.mat.emissiveIntensity = 0;
      if (hoverKey !== k) rec.group.scale.setScalar(1);
    });
  }

  /* ---------------- 点击聚焦 ---------------- */
  var focusKey = null;

  function setFocusBox(key) {
    clearFocusBox();
    focusKey = key;
    var rec = boxes[key];
    if (!rec) return;
    if (hoverKey === key) hoverKey = null;
    Object.keys(boxes).forEach(function (k) {
      boxes[k].mat.opacity = k === key ? 1 : 0.4;
    });
    var startScale = rec.group.scale.x;
    var startPos = rec.group.position.clone();
    var endPos = rec.basePos.clone().add(new THREE.Vector3(0, 0.05, 0.09));
    addTween(0.3, easeOutCubic, function (k) {
      rec.group.scale.setScalar(startScale + (1.28 - startScale) * k);
      rec.group.position.lerpVectors(startPos, endPos, k);
    });
    rec.mat.emissive.setRGB(0.2, 0.2, 0.2);
  }

  function clearFocusBox() {
    var key = focusKey;
    focusKey = null;
    if (!key) return;
    var rec = boxes[key];
    Object.keys(boxes).forEach(function (k) {
      boxes[k].mat.opacity = 1;
    });
    if (rec) {
      var startScale = rec.group.scale.x;
      var startPos = rec.group.position.clone();
      addTween(0.3, easeOutCubic, function (k) {
        rec.group.scale.setScalar(startScale + (1 - startScale) * k);
        rec.group.position.lerpVectors(startPos, rec.basePos, k);
      });
      rec.mat.emissive.setRGB(0, 0, 0);
    }
  }

  /* ---------------- 相机 ---------------- */
  // 放大查看时拖拽=平移（往右移显示右侧架子、往左移显示左侧架子）；
  // 缩略总览时拖拽=旋转柜子，右键/双指可平移。
  var PAN_MODE_DIST = 3.5;   // 相机到目标距离小于此值视为“放大查看”
  var panModeOn = false;
  function panModeActive() {
    var d = camera ? camera.position.distanceTo(controls.target) : 99;
    return d < PAN_MODE_DIST;
  }
  function updateGestures() {
    var pan = panModeActive();
    if (pan === panModeOn) return;
    panModeOn = pan;
    if (pan) {
      // 放大查看：左键/单指平移，右键/双指旋转+缩放
      controls.mouseButtons.LEFT = THREE.MOUSE.PAN;
      controls.mouseButtons.RIGHT = THREE.MOUSE.ROTATE;
      controls.touches.ONE = THREE.TOUCH.PAN;
      controls.touches.TWO = THREE.TOUCH.DOLLY_ROTATE;
    } else {
      // 缩略总览：左键/单指旋转，右键/双指缩放+平移
      controls.mouseButtons.LEFT = THREE.MOUSE.ROTATE;
      controls.mouseButtons.RIGHT = THREE.MOUSE.PAN;
      controls.touches.ONE = THREE.TOUCH.ROTATE;
      controls.touches.TWO = THREE.TOUCH.DOLLY_PAN;
    }
  }
  // 平移边界：避免把整排柜子移出视野（按整排半宽限制，垂直方向也限位）
  function clampPan() {
    var t = controls.target;
    var lim = Math.max(rowHalf * 0.95, 1.6);
    t.x = Math.max(-lim, Math.min(lim, t.x));
    t.y = Math.max(0.35, Math.min(2.3, t.y));
  }

  function fitParams() {
    var aspect = camera ? camera.aspect : 16 / 10;
    var vHalf = Math.tan(THREE.MathUtils.degToRad(CAM_FOV) / 2);
    var hHalf = vHalf * aspect;
    var az = 0, el = 0.015;
    var ca = Math.cos(az), ce = Math.cos(el);
    var c = ca * ce, s = Math.sin(az) * ce;
    var margin = 0.4;
    var ty = overviewTarget().y;
    var dH = (cabinetHalf() + margin) / Math.max(c * hHalf - s, 0.05);
    var dVT = (CAB_TOP - ty + 0.15) / Math.max(ce * vHalf - Math.sin(el), 0.05);
    var dVB = (ty + 0.1) / (ce * vHalf + Math.sin(el));
    var dist = Math.max(dH, dVT, dVB);
    return Math.min(Math.max(dist, 4.2), 60);
  }

  function overviewTarget() {
    return new THREE.Vector3(0, adminMode ? 1.7 : 1.10, 0);
  }

  function flyToOverview(dur, done) {
    var dist = fitParams();
    var target = overviewTarget();
    var startPos = camera.position.clone();
    var startTarget = controls.target.clone();
    var az = 0, el = 0.015;
    var dir = new THREE.Vector3(
      Math.sin(az) * Math.cos(el),
      Math.sin(el),
      Math.cos(az) * Math.cos(el)
    );
    var endPos = target.clone().add(dir.multiplyScalar(dist));
    cancelTweens('cam');
    addTween(dur || 0.9, easeInOutCubic, function (k) {
      camera.position.lerpVectors(startPos, endPos, k);
      controls.target.lerpVectors(startTarget, target, k);
      controls.update();
    }, done || null, 'cam');
  }

  function flyToBox(key, dur, done) {
    var rec = boxes[key];
    if (!rec) { if (done) done(); return; }
    var boxPos = new THREE.Vector3();
    rec.group.getWorldPosition(boxPos);

    var startPos = camera.position.clone();
    var startTarget = controls.target.clone();
    // 只取当前视角的水平方位角；俯仰固定为 EL，避免“沿当前视线方向飞”产生的正反馈，
    // 导致连续点击台账时相机越点越往下仰（每次方向都带上前一次的俯仰角）。
    var dir = startPos.clone().sub(startTarget).normalize();
    var az = Math.atan2(dir.x, dir.z);
    var EL = 0.21;    // 固定俯仰角 ≈12°，每次聚焦视角一致
    var dist = 2.4;   // 固定聚焦距离，保证每次点击/定位后画面大小一致，不会越点越大
    var endPos = boxPos.clone().add(new THREE.Vector3(
      Math.sin(az) * Math.cos(EL) * dist,
      Math.sin(EL) * dist,
      Math.cos(az) * Math.cos(EL) * dist
    ));
    endPos.y += 0.18;
    if (endPos.y < 0.4) endPos.y = 0.4;
    var endTarget = boxPos.clone();

    cancelTweens('cam');
    addTween(dur || 1.15, easeInOutCubic, function (k) {
      camera.position.lerpVectors(startPos, endPos, k);
      controls.target.lerpVectors(startTarget, endTarget, k);
      controls.update();
    }, done || null, 'cam');
  }

  /* ---------------- 拾取 ---------------- */
  function pick(event) {
    var rect = renderer.domElement.getBoundingClientRect();
    pointerNdc.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    pointerNdc.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointerNdc, camera);
    var hits = raycaster.intersectObjects(boxMeshes, false);
    return hits.length ? hits[0].object.userData.key : null;
  }

  function project(key) {
    var rec = boxes[key];
    if (!rec) return null;
    var v = new THREE.Vector3(0, rec.dims.h * 0.7, 0);
    v.add(rec.group.position);
    v.project(camera);
    var rect = renderer.domElement.getBoundingClientRect();
    return {
      x: rect.left + (v.x * 0.5 + 0.5) * rect.width,
      y: rect.top + (-v.y * 0.5 + 0.5) * rect.height,
      visible: v.z < 1
    };
  }

  /* ---------------- 主循环 ---------------- */
  function animate() {
    requestAnimationFrame(animate);
    var t = clock.getElapsedTime();
    clock.getDelta();
    if (tweens.length) {
      var remaining = [];
      for (var i = 0; i < tweens.length; i++) {
        var tw = tweens[i];
        var k = Math.min(1, (t - tw.t0) / tw.dur);
        var e = tw.ease(k);
        try { tw.onUpdate(e, k); } catch (err) { /* noop */ }
        if (k < 1) remaining.push(tw);
        else if (tw.onDone) { try { tw.onDone(); } catch (err) { /* noop */ } }
      }
      tweens = remaining;
    }
    updateMarker(t);
    controls.update();
    updateGestures();
    clampPan();
    renderer.render(scene, camera);
    if (onFrameCb) onFrameCb();
  }

  /* ---------------- 交互 ---------------- */
  var downPos = null, downKey = null, touchDismissTimer = null;
  var HOVER_SCALE = 1.22;

  function setHovered(key) {
    if (key === hoverKey) return;
    if (focusKey && key === focusKey) return;
    if (hoverKey) clearHovered();
    hoverKey = key;
    if (!key) return;
    var rec = boxes[key];
    if (!rec) return;
    var startScale = rec.group.scale.x;
    var startPos = rec.group.position.clone();
    var endPos = rec.basePos.clone().add(new THREE.Vector3(0, 0.045, 0.10));
    addTween(0.22, easeOutCubic, function (k) {
      rec.group.scale.setScalar(startScale + (HOVER_SCALE - startScale) * k);
      rec.group.position.lerpVectors(startPos, endPos, k);
    });
    if (dimKey !== key) rec.mat.emissive.setRGB(0.26, 0.26, 0.26);
  }

  function clearHovered() {
    var key = hoverKey;
    hoverKey = null;
    if (!key) return;
    if (key === focusKey) return;
    var rec = boxes[key];
    if (!rec) return;
    var startScale = rec.group.scale.x;
    var startPos = rec.group.position.clone();
    addTween(0.25, easeOutCubic, function (k) {
      rec.group.scale.setScalar(startScale + (1 - startScale) * k);
      rec.group.position.lerpVectors(startPos, rec.basePos, k);
    });
    rec.mat.emissive.setRGB(0, 0, 0);
  }

  function onPointerMove(e) {
    if (downPos) {
      var ddx = e.clientX - downPos.x, ddy = e.clientY - downPos.y;
      if (ddx * ddx + ddy * ddy > 64) {
        if (hoverKey) clearHovered();
        return;
      }
    }
    var key = pick(e);
    if (key === hoverKey) return;
    setHovered(key);
    if (onHoverCb) onHoverCb(hoverKey);
  }

  function onPointerLeave() {
    clearHovered();
    if (onHoverCb) onHoverCb(null);
  }

  function onPointerDown(e) {
    downPos = { x: e.clientX, y: e.clientY };
    downKey = pick(e);
    if (downKey) setHovered(downKey);
  }

  function onPointerUp(e) {
    if (!downPos) return;
    var dx = e.clientX - downPos.x, dy = e.clientY - downPos.y;
    downPos = null;
    var key = downKey;
    downKey = null;
    if (dx * dx + dy * dy > 36) return;
    if (key && onClickCb) onClickCb(key);
    if (e.pointerType === 'touch' && key) {
      if (touchDismissTimer) clearTimeout(touchDismissTimer);
      touchDismissTimer = setTimeout(function () { clearHovered(); }, 1600);
    }
  }

  /* ---------------- 对外接口 ---------------- */
  function buildCabinets() {
    computeLayout();
    clearCabinets();
    Store.data.cabinets.forEach(function (c, ci) {
      buildCabinet(cabPositions[ci], c);
    });
    buildFloorShadowWidth();
  }

  function buildFloorShadowWidth() {
    var shadowPlane = null;
    scene.children.forEach(function (o) {
      if (o.userData && o.userData.isFloorShadow) shadowPlane = o;
    });
    if (shadowPlane) {
      var shadowW = cabinetHalf() * 2 + 1.6;
      shadowPlane.geometry.dispose();
      shadowPlane.geometry = new THREE.PlaneGeometry(shadowW, 1.5);
    }
  }

  window.Scene3D = {
    init: function (el) {
      container = el;
      loadLogo();   // 固定 logo：加载完成后会自动刷新全部标签
      scene = new THREE.Scene();
      camera = new THREE.PerspectiveCamera(CAM_FOV, el.clientWidth / el.clientHeight, 0.1, 100);
      camera.position.set(0, 1.7, 8);

      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
      // 平板/手机高 DPI 下 2x 渲染开销大，拖动会卡；上限 1.5x 明显更流畅（清晰度差异很小）
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.setSize(el.clientWidth, el.clientHeight);
      renderer.outputEncoding = THREE.sRGBEncoding;
      el.appendChild(renderer.domElement);

      controls = new THREE.OrbitControls(camera, renderer.domElement);
      controls.target.set(0, 1.12, 0);
      controls.enableDamping = true;
      controls.dampingFactor = 0.08;
      // 开启平移：放大查看时用拖拽平移柜子（而非转动柜子）
      controls.enablePan = true;
      controls.panSpeed = 0.6;
      // 启用双手捏合缩放：用户可双手放大查看台账，近距离时显示台账名称标签
      controls.enableZoom = true;
      controls.zoomSpeed = 0.8;
      controls.minDistance = 1.2;
      controls.maxDistance = 20;
      controls.minPolarAngle = 0.25;
      controls.maxPolarAngle = Math.PI / 2 - 0.15;
      controls.minAzimuthAngle = -0.9;
      controls.maxAzimuthAngle = 0.9;
      updateGestures();

      buildLights();
      buildBackdrop();
      buildFloor();

      renderer.domElement.addEventListener('pointermove', onPointerMove);
      renderer.domElement.addEventListener('pointerleave', onPointerLeave);
      renderer.domElement.addEventListener('pointerdown', onPointerDown);
      renderer.domElement.addEventListener('pointerup', onPointerUp);

      window.addEventListener('resize', this.resize);
      animate();
      this.resize();
      flyToOverview(1.4);

      // 若已有目录信息，则直接构建（例如已登录后重新打开）
      if (Store.data.cabinets && Store.data.cabinets.length) {
        buildCabinets();
        ensureBoxes();
      }
    },

    resize: function () {
      if (!renderer || !container) return;
      var w = container.clientWidth, h = container.clientHeight;
      if (!w || !h) return;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    },

    refit: function () { flyToOverview(0.7); },

    onBoxHover: function (cb) { onHoverCb = cb; },
    onBoxClick: function (cb) { onClickCb = cb; },
    onFrame: function (cb) { onFrameCb = cb; },

    setAdminMode: function (flag) {
      adminMode = flag;
      flyToOverview(0.6);
    },

    rebuildShelf: rebuildShelf,
    rebuildAll: function (animate) {
      buildCabinets();
      // 后台可能改了每层颜色/标签样式：先让盒体贴图缓存失效，再更新已有盒体的贴图与配色
      binderTexCache = {};
      Object.keys(boxes).forEach(function (key) {
        var rec = boxes[key];
        rec.color = boxColor(rec.ci, rec.si);
        var tex = binderTexture(rec.ci, rec.si);
        if (rec.mat && rec.mat.map !== tex) {
          rec.mat.map = tex;
          rec.mat.needsUpdate = true;
        }
      });
      // 移除数据中已不存在的盒子
      Object.keys(boxes).forEach(function (key) {
        var rec = boxes[key];
        var count = Store.data.cabinets[rec.ci].shelves[rec.si].length;
        if (rec.bi >= count) {
          var g = rec.group;
          scene.remove(g);
          g.traverse(function (o) {
            if (o.geometry) o.geometry.dispose();
            if (o.material) {
              if (o.material.map) o.material.map.dispose();
              o.material.dispose();
            }
          });
          var idx = boxMeshes.indexOf(rec.mesh);
          if (idx >= 0) boxMeshes.splice(idx, 1);
          if (markerKey === key) clearMarker();
          delete boxes[key];
        }
      });
      ensureBoxes();
      animateLayout(!!animate);
      flyToOverview(0.7);
    },
    refreshBoxLabel: refreshBoxLabel,

    flyToBox: flyToBox,
    flyToOverview: flyToOverview,
    showMarker: showMarker,
    clearMarker: clearMarker,
    setDimTarget: setDimTarget,
    clearDim: clearDim,
    setFocusBox: setFocusBox,
    clearFocusBox: clearFocusBox,
    project: project,
    boxInfo: function (key) {
      var rec = boxes[key];
      return rec ? { ci: rec.ci, si: rec.si, bi: rec.bi, name: rec.name, code: rec.code, archiveDate: rec.archiveDate } : null;
    },
    colorOf: function (ci) {
      var c = boxColor(ci, 0);
      return '#' + ('00000' + c.toString(16)).slice(-6);
    },
    /* 自检/后台预览用：直接按给定尺寸生成档案盒正面标签画布（不进入三维场景） */
    labelPreview: function (opts) {
      opts = opts || {};
      var w = opts.w || 0.105, h = opts.h || BOX_H;
      var rec = {
        dims: { w: w, h: h, d: BOX_D },
        name: opts.name == null ? '陆上升压站电气一次总的部分' : opts.name,
        code: opts.code == null ? 'S0214' : opts.code,
        archiveDate: opts.archiveDate == null ? '2026' : opts.archiveDate,
        color: opts.color != null ? opts.color : boxColor(0, 0),
        ci: 0, si: 0
      };
      return makeLabelTexture(rec, h / w).image;
    },
    debug: function () {
      return {
        boxCount: Object.keys(boxes).length,
        markerKey: markerKey,
        dimKey: dimKey,
        hoverKey: hoverKey,
        tweenCount: tweens.length,
        camera: camera ? {
          pos: camera.position.toArray(),
          target: controls ? controls.target.toArray() : null,
          aspect: camera.aspect,
          fov: camera.fov
        } : null,
        projectWorld: function (x, y, z) {
          var v = new THREE.Vector3(x, y, z).project(camera);
          return { x: v.x, y: v.y };
        },
        boxWorld: function (key) {
          return boxes[key] ? boxes[key].group.position.toArray() : null;
        },
        hoverScale: hoverKey && boxes[hoverKey] ? boxes[hoverKey].group.scale.x : null,
        focusKey: focusKey,
        focusScale: focusKey && boxes[focusKey] ? boxes[focusKey].group.scale.x : null,
        cabinetCount: cabinetCount()
      };
    },
    currentHover: function () { return hoverKey; }
  };
})();
