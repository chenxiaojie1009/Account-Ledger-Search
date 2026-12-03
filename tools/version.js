#!/usr/bin/env node
/**
 * 统一版本号管理（Android APK / HarmonyOS HAP / 前端包）
 *
 * 版本来源:
 *   VERSION           —— 语义化版本号，如 5.0.0（人工维护）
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
 *                                         升级语义化版本（同时构建号 +1）并写入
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
  const m = /^(\d+)\.(\d+)\.(\d+)$/.exec(raw);
  if (!m) {
    console.error('[version] VERSION 文件内容无效，应为 x.y.z，实际为: ' + JSON.stringify(raw));
    process.exit(1);
  }
  return { text: raw, major: +m[1], minor: +m[2], patch: +m[3] };
}

function writeVersion(v) {
  writeText(VERSION_FILE, v.major + '.' + v.minor + '.' + v.patch + '\n');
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
  if (pkg.version !== v.text) {
    pkg.version = v.text;
    writeText(pkgFile, JSON.stringify(pkg, null, 2) + '\n');
  }
  const lockFile = path.join(root, 'package-lock.json');
  const lockText = readText(lockFile, null);
  if (lockText) {
    const lock = JSON.parse(lockText);
    lock.version = v.text;
    if (lock.packages && lock.packages['']) lock.packages[''].version = v.text;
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

  // 后端 FastAPI 版本号（/openapi.json 与健康检查里展示）
  const appPyFile = path.join(root, 'backend', 'app.py');
  replaceOrFail(appPyFile, /VERSION = "\d+\.\d+\.\d+"/, 'VERSION = "' + v.text + '"', 'VERSION');

  // README 里的版本标注
  const readmeFile = path.join(root, 'README.md');
  const readme = readText(readmeFile, null);
  if (readme) {
    const next = readme
      .replace(/(# 台账查找系统 v)\d+\.\d+\.\d+/, '$1' + v.text)
      .replace(/(当前 v)\d+\.\d+\.\d+/g, '$1' + v.text);
    if (next !== readme) writeText(readmeFile, next);
  }

  if (!opts.quiet) console.log('[version] v' + v.text + '  构建号 ' + build +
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
    console.log('版本号: v' + v.text);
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