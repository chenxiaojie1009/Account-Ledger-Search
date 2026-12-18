#!/usr/bin/env node
/**
 * 统一版本号管理（Android APK / HarmonyOS HAP / 前端包）
 *
 * 版本来源:
 *   VERSION           —— 对外版本号，如 V261218（两位一组）
 *   build-number.txt  —— 打包构建号（整数，每次打包自动 +1）
 *
 * 作用:
 *   - 把版本号写入 package.json、package-lock.json、android/app/build.gradle、
 *     harmony/AppScope/app.json5、README.md
 *   - 每次打包前自动递增构建号，保证 Android versionCode / 鸿蒙 versionCode 单调递增
 *
 * 用法:
 *   node tools/version.js show            查看当前版本与构建号
 *   node tools/version.js sync            把当前版本写入各配置文件
 *   node tools/version.js next            构建号 +1 并写入各配置文件，输出版本号（打包脚本调用）
 *   node tools/version.js bump [patch|minor|major]
 *                                         将末段、中段或首段加一，并递增构建号
 */
'use strict';

const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const VERSION_FILE = path.join(root, 'VERSION');
const BUILD_FILE = path.join(root, 'build-number.txt');
const BUILD_FILE_DEFAULT = 1;

function readText(file, fallback) {
  try {
    return fs.readFileSync(file, 'utf8');
  } catch (e) {
    return fallback;
  }
}

function writeText(file, text) {
  fs.writeFileSync(file, text, 'utf8');
}

function readVersion() {
  const raw = readText(VERSION_FILE, '').trim();
  const m = /^V(\d{2})(\d{2})(\d{2})$/.exec(raw);
  if (!m) {
    console.error('[version] VERSION 应为大写 V 加六位数字，例如 V261218');
    process.exit(1);
  }
  const [major, minor, patch] = m.slice(1).map(Number);
  return { text: raw, major, minor, patch, numeric: [major, minor, patch].join('.') };
}

function writeVersion(v) {
  const parts = [v.major, v.minor, v.patch];
  if (parts.some(n => n > 99)) throw new Error('每段最多两位，请手动设置 VERSION');
  writeText(VERSION_FILE, 'V' + parts.map(n => String(n).padStart(2, '0')).join('') + '\n');
}

function readBuild() {
  const raw = readText(BUILD_FILE, '').trim();
  const n = parseInt(raw, 10);
  return Number.isFinite(n) && n > 0 ? n : BUILD_FILE_DEFAULT;
}

function writeBuild(n) {
  writeText(BUILD_FILE, String(n) + '\n');
}

function versionCodes(v, build) {
  // Android：versionCode 直接使用构建号（单调递增，升级安装靠它判断新旧）
  const androidCode = build;
  // 鸿蒙：versionCode = 主版本 * 1,000,000 + 构建号（构建号上限 999,999）
  const harmonyCode = v.major * 1000000 + build;
  if (harmonyCode > 2147483647) {
    console.error('[version] 鸿蒙 versionCode 超出 int32 上限，请调整公式');
    process.exit(1);
  }
  return { androidCode, harmonyCode };
}

function replaceOrFail(file, regex, replacement, label) {
  const text = readText(file, null);
  if (text === null) {
    console.warn('[version] 跳过（文件不存在）: ' + path.relative(root, file));
    return;
  }
  if (!regex.test(text)) {
    console.warn('[version] 未匹配到 ' + label + '，请检查: ' + path.relative(root, file));
    return;
  }
  writeText(file, text.replace(regex, replacement));
}

function sync(opts) {
  opts = opts || {};
  const v = readVersion();
  const build = readBuild();
  const { androidCode, harmonyCode } = versionCodes(v, build);

  // package.json / package-lock.json
  const pkgFile = path.join(root, 'package.json');
  const pkg = JSON.parse(readText(pkgFile, '{}'));
  if (pkg.version !== v.numeric || pkg.displayVersion !== v.text) {
    pkg.version = v.numeric;
    pkg.displayVersion = v.text;
    writeText(pkgFile, JSON.stringify(pkg, null, 2) + '\n');
  }
  const lockFile = path.join(root, 'package-lock.json');
  const lockText = readText(lockFile, null);
  if (lockText) {
    const lock = JSON.parse(lockText);
    lock.version = v.numeric;
    if (lock.packages && lock.packages['']) lock.packages[''].version = v.numeric;
    writeText(lockFile, JSON.stringify(lock, null, 2) + '\n');
  }

  // Android
  const gradleFile = path.join(root, 'android', 'app', 'build.gradle');
  replaceOrFail(gradleFile, /versionCode\s+\d+/, 'versionCode ' + androidCode, 'versionCode');
  replaceOrFail(gradleFile, /versionName\s+"[^"]*"/, 'versionName "' + v.text + '"', 'versionName');

  // HarmonyOS
  const appJsonFile = path.join(root, 'harmony', 'AppScope', 'app.json5');
  replaceOrFail(appJsonFile, /"versionCode"\s*:\s*\d+/, '"versionCode": ' + harmonyCode, 'versionCode');
  replaceOrFail(appJsonFile, /"versionName"\s*:\s*"[^"]*"/, '"versionName": "' + v.text + '"', 'versionName');

  // iOS 和 Windows 文件版本只能使用数字。
  const ios = path.join(root, 'ios/App/App.xcodeproj/project.pbxproj');
  replaceOrFail(ios, /CURRENT_PROJECT_VERSION = \d+;/g, 'CURRENT_PROJECT_VERSION = ' + build + ';', 'build');
  replaceOrFail(ios, /MARKETING_VERSION = [\d.]+;/g, 'MARKETING_VERSION = ' + v.numeric + ';', 'marketing');
  const launcher = path.join(root, '前端构建源/FrontendLauncher.cs');
  replaceOrFail(launcher, /AssemblyInformationalVersion\("[^"]+"\)/, 'AssemblyInformationalVersion("' + v.text + '")', 'product');
  replaceOrFail(launcher, /AssemblyFileVersion\("[^"]+"\)/, 'AssemblyFileVersion("' + v.numeric + '.' + build + '")', 'file');

  // 独立保留升级程序校验用的后端版本。
  replaceOrFail(path.join(root, 'backend/app.py'), /^DISPLAY_VERSION = "[^"]+"/m,
    'DISPLAY_VERSION = "' + v.text + '"', 'displayVersion');
  for (const file of ['www/index.html', 'www/js/ui.js', 'backend/admin_web/index.html']) {
    replaceOrFail(path.join(root, file), /(台账查找 |台账后台管理 |三维档案定位系统 · )V\d{6}/,
      '$1' + v.text, 'displayVersion');
  }

  // README 里的版本标注
  const readmeFile = path.join(root, 'README.md');
  const readme = readText(readmeFile, null);
  if (readme) {
    const next = readme.replace(/^(# 台账查找系统 )V\d{6}/m, '$1' + v.text);
    if (next !== readme) writeText(readmeFile, next);
  }

  if (!opts.quiet) console.log('[version] ' + v.text + '  构建号 ' + build +
    '  Android versionCode=' + androidCode + '  鸿蒙 versionCode=' + harmonyCode);
}

function bump(level) {
  const v = readVersion();
  const lv = (level || 'patch').toLowerCase();
  if (lv === 'major') { v.major += 1; v.minor = 0; v.patch = 0; }
  else if (lv === 'minor') { v.minor += 1; v.patch = 0; }
  else if (lv === 'patch') { v.patch += 1; }
  else { console.error('[version] 未知级别: ' + level + '（可选 patch/minor/major）'); process.exit(1); }
  writeVersion(v);
  writeBuild(readBuild() + 1);
  sync();
}

function nextBuild(quiet) {
  readVersion();
  writeBuild(readBuild() + 1);
  sync({ quiet });
  console.log(readVersion().text);
}

const cmd = process.argv[2] || 'show';
switch (cmd) {
  case 'show': {
    const v = readVersion();
    const build = readBuild();
    const c = versionCodes(v, build);
    console.log('版本号: ' + v.text);
    console.log('构建号: ' + build);
    console.log('Android versionCode: ' + c.androidCode);
    console.log('鸿蒙 versionCode: ' + c.harmonyCode);
    break;
  }
  case 'sync':
    sync();
    break;
  case 'next':
    nextBuild(process.argv.includes('--quiet'));
    break;
  case 'name':
    console.log(readVersion().text);
    break;
  case 'bump':
    bump(process.argv[3]);
    break;
  default:
    console.error('未知命令: ' + cmd + '（可用: show / sync / next / bump / name）');
    process.exit(1);
}
