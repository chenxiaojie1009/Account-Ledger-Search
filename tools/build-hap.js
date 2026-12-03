#!/usr/bin/env node
/**
 * 一条命令打包 HarmonyOS HAP（命令行，不用打开 DevEco Studio）
 *
 * 做的事情:
 *   1. 构建号 +1，并把版本号同步到 harmony/AppScope/app.json5
 *   2. 把 www/ 前端同步到 harmony/entry/src/main/resources/rawfile/www
 *   3. 在系统临时目录复制一份鸿蒙工程（不污染项目里的 harmony/），
 *      并从 DevEco Studio 里复制 hvigor 构建插件，避免往工程里装 node_modules
 *   4. 调用 DevEco 自带 hvigor 编译并签名
 *   5. 把 HAP 复制到 dist/taizhang-v<版本>-harmony-signed.hap / -unsigned.hap
 *
 * 用法:
 *   npm run harmony:build
 *   node tools/build-hap.js
 *
 * 可用环境变量指定 DevEco Studio 安装目录（默认自动查找 D:\STUDIO\DevEco Studio）:
 *   DEVECO_HOME=D:\STUDIO\DevEco Studio
 */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const cp = require('child_process');

const root = path.join(__dirname, '..');
const harmonyDir = path.join(root, 'harmony');
const distDir = path.join(root, 'dist');

function log(msg) {
  console.log('[hap] ' + msg);
}

function fail(msg) {
  console.error('[hap] 失败: ' + msg);
  process.exit(1);
}

function findDevEco() {
  const candidates = [];
  if (process.env.DEVECO_HOME) candidates.push(process.env.DEVECO_HOME);
  candidates.push(
    'D:\\STUDIO\\DevEco Studio',
    'D:\\Huawei\\DevEco Studio',
    'C:\\Program Files\\Huawei\\DevEco Studio'
  );
  for (const drive of ['C:\\', 'D:\\', 'E:\\']) {
    let entries = [];
    try { entries = fs.readdirSync(drive); } catch (e) { continue; }
    for (const name of entries) {
      if (name === 'DevEco Studio') { candidates.push(drive + name); continue; }
      candidates.push(path.join(drive, name, 'DevEco Studio'));
    }
  }
  for (const dir of candidates) {
    if (!dir) continue;
    const hvigor = path.join(dir, 'tools', 'hvigor', 'hvigor', 'bin', 'hvigor.js');
    if (fs.existsSync(hvigor) && fs.existsSync(path.join(dir, 'sdk'))) return dir;
  }
  fail('未找到 DevEco Studio，请用环境变量 DEVECO_HOME 指定安装目录');
}

function version(bump) {
  if (bump === false) {
    // --no-bump：只同步版本号、不递增构建号（改代码后反复装机调试时用）
    cp.execFileSync(process.execPath, [path.join(root, 'tools', 'version.js'), 'sync'], { stdio: 'inherit' });
    return cp.execFileSync(process.execPath, [path.join(root, 'tools', 'version.js'), 'name'], { encoding: 'utf8' }).trim();
  }
  return cp.execFileSync(process.execPath, [path.join(root, 'tools', 'version.js'), 'next', '--quiet'], { encoding: 'utf8' }).trim();
}

function syncWeb() {
  cp.execFileSync(process.execPath, [path.join(root, 'tools', 'sync-harmony.js')], { stdio: 'inherit' });
}

function copyProject(dest) {
  fs.cpSync(harmonyDir, dest, {
    recursive: true,
    filter: (src) => {
      const base = path.basename(src);
      if (base === 'build' || base === '.hvigor' || base === 'node_modules') return false;
      const rel = path.relative(harmonyDir, src).replace(/\\\\/g, '/');
      if (rel.startsWith('entry/build') || rel === '.hvigor') return false;
      return true;
    }
  });
}

function copyPlugin(deveco, projectDir, name) {
  const src = path.join(deveco, 'tools', 'hvigor', name);
  const dst = path.join(projectDir, 'node_modules', '@ohos', name);
  fs.mkdirSync(path.dirname(dst), { recursive: true });
  fs.cpSync(src, dst, { recursive: true });
  return dst;
}

function main() {
  const deveco = findDevEco();
  log('DevEco Studio: ' + deveco);

  const ver = version(!process.argv.includes('--no-bump'));
  log('版本: v' + ver);
  syncWeb();

  const staging = fs.mkdtempSync(path.join(os.tmpdir(), 'taizhang-hap-'));
  const projectDir = path.join(staging, 'harmony');
  log('准备构建目录: ' + projectDir);
  try {
    copyProject(projectDir);
    const hvigorPkg = copyPlugin(deveco, projectDir, 'hvigor');
    copyPlugin(deveco, projectDir, 'hvigor-ohos-plugin');

    const env = Object.assign({}, process.env, {
      DEVECO_SDK_HOME: path.join(deveco, 'sdk'),
      JAVA_HOME: path.join(deveco, 'jbr'),
      NODE_HOME: path.join(deveco, 'tools', 'node'),
      PATH: path.join(deveco, 'jbr', 'bin') + ';' + (process.env.PATH || '')
    });

    log('开始编译 HAP ...');
    const r = cp.spawnSync(process.execPath, [
      path.join(hvigorPkg, 'bin', 'hvigor.js'),
      '--mode', 'module',
      '-p', 'module=entry@default',
      '-p', 'product=default',
      '-p', 'buildMode=debug',
      'assembleHap',
      '--no-daemon'
    ], { cwd: projectDir, env, stdio: 'inherit' });
    if (r.status !== 0) fail('hvigor 编译失败（退出码 ' + r.status + '）');

    const outDir = path.join(projectDir, 'entry', 'build', 'default', 'outputs', 'default');
    const signed = path.join(outDir, 'entry-default-signed.hap');
    const unsigned = path.join(outDir, 'entry-default-unsigned.hap');
    if (!fs.existsSync(signed)) fail('没有找到签名后的 HAP: ' + signed);

    fs.mkdirSync(distDir, { recursive: true });
    const signedDest = path.join(distDir, 'taizhang-v' + ver + '-harmony-signed.hap');
    fs.copyFileSync(signed, signedDest);
    log('已生成: dist/' + path.basename(signedDest));
    if (fs.existsSync(unsigned)) {
      const unsignedDest = path.join(distDir, 'taizhang-v' + ver + '-harmony-unsigned.hap');
      fs.copyFileSync(unsigned, unsignedDest);
      log('已生成: dist/' + path.basename(unsignedDest));
    }
  } finally {
    fs.rmSync(staging, { recursive: true, force: true });
  }
}

main();