# 台账查找系统 V261227

[下载安卓平板 APK 和 Windows 安装包](https://github.com/chenxiaojie1009/Account-Ledger-Search/releases/latest)。本仓库只包含可构建源码，不含业务数据、附件或个人签名材料。

## 构建本次发布

以下命令在 Windows 项目根目录运行。Android 构建需安装 Android SDK 和 JDK，并配置环境变量。本次构建号为 20，平板包名为 `com.taizhang.sim.tablet`。

```powershell
npm ci
npm run cap:sync
Set-Location android
.\gradlew.bat :app:assembleDebug -PtabletPreview "-Pandroid.overridePathCheck=true"
Set-Location ..
```

- 平板调试包在 `android/app/build/outputs/apk/debug/app-debug.apk`。覆盖安装已有平板版需要使用相同签名。上面的路径检查参数用于本次中文归档目录，纯英文路径可省略。
- Windows 前端可运行 `前端构建源/构建前端.bat`。后端在根目录执行 `python -m pip install -r backend/requirements.txt pyinstaller`，再到 `backend` 目录执行 `python -m PyInstaller Taizhang.spec`。
- 运行后端时使用独立的 `data` 目录。新安装包不包含任何已有台账数据。旧环境升级前请先备份完整数据目录。
- 鸿蒙签名字段已清空，使用 DevEco Studio 配置自己的签名。构建前运行 `npm run harmony:sync` 生成网页资源。提交前请移除本机签名信息。

产品版本由 VERSION 管理。后端独立维护升级协议使用的数字版本 5.1.0，健康检查接口另有 displayVersion 字段显示产品版本。

基于 Three.js 的台账位置查找仿真系统，前端连接服务器数据库，支持目录统一维护、文件上传与查看、用户与权限管理。

## 功能

- **三维场景**：根据实拍照片建模，六个柜子（对开 / 对开 / 单开 / 对开 / 对开 / 单开），米灰柜体 + 玻璃门 + 彩色台账盒。
- **档案盒标签（按实拍照片建模）**：盒正面自上而下为「深色顶块 → 单位 logo（固定图片，含单位名称）→ 编号小标题 → 编号 → 竖排名称框 → 档案日期 → 部门 / 班组」。标签上的**粉色可由后台按层改色**（默认取照片里的浅粉 `#E6B8B8`，程序按同一色相自动派生出深 / 中 / 浅三档）；编号小标题、档案日期小标题、「永久」显示文字、部门与班组可**在后台修改**；顶部 logo 为**固定资源** `www/img/logo.png`，后台不可更改。
- **双重名称 + 档案日期**：每个台账显示「文档编号（横向）+ 台账名称（竖向）」，编号由后台维护，留空时自动按层内序号显示（01、02 …）；**档案日期**逐个档案盒填写，可选 4 位年份（如 `2026`，标签上显示为「2026 年」）、「永久」，或留空不显示。搜索支持编号与名称。
- **浏览档案柜**　点下方柜号可拉近对应的柜子。点「台账目录」可按柜号、层数和序号选盒，第一层在最上面。右上角的取景按钮可对准当前档案盒或柜子。
- **一键还原**　点右上角「一键还原」或底部「总览」可结束语音和搜索，收回突出显示的盒子，恢复整排柜子的初始视角。只改变当前画面，后台目录、附件和账号都保持原样。
- **语音查找**　安卓平板版使用当前输入法。点搜索栏麦克风后，在键盘上点语音键，说出台账名称或编号，再点「查找」或匹配建议。语音权限由输入法管理。网页版仍使用浏览器的语音识别，需要 HTTPS 或本机回环地址。
- **文件夹上传**　管理员、编辑或普通用户在电脑后台「文件管理」选择档案柜、层和台账，点「上传文件夹」或把文件夹拖进上传区。文件会逐个上传并保留相对路径，空文件夹不会单独创建。单文件大小以当前后台的上传区提示或登录后的 `/api/files/limits` 为准。部署程序与源码版本的默认值可能不同。
- **搜索定位**　在顶部输入名称或编号，包括盒面自动生成的序号。点搜索建议或「查找」即可定位。底部显示所选台账的名称、编号、柜号、层数及第几个，点左右箭头切换匹配结果。直接点盒时，左右箭头按本层顺序切换。
- **查看详情**　定位后直接点底部的「查看详情」可查档案日期及附件。预览文件后点「返回详情」或使用 Android 返回键逐层返回。关闭详情后保留定位，点「×」退出定位，点「总览」回到整排柜子。文件下载权限仍由服务器控制。
- **后台管理（网页）**：浏览器打开 `http://<服务器IP>:10600/admin` 登录后可管理：
  - 目录：每个柜子每层台账数量最多 **60** 个，名称可改、编号可填、**档案日期可选年份 / 永久 / 未填写**，数量可增删。
  - 导入 / 导出：下载 CSV 模板（柜号,层号,序号,文档编号,台账名称,档案日期），用 Excel 填好后上传批量导入；支持「导出 CSV」下载当前目录（含编号与档案日期）。旧版五列 / 四列模板仍兼容，缺少档案日期列时保留原有日期。
  - 标签样式：修改档案盒正面标签上的可改文字（编号 / 档案日期小标题、「永久」显示文字、部门、班组），保存后 APP 三维场景自动刷新；顶部单位 logo 固定为 `www/img/logo.png`，不可修改。
  - 柜体配置：柜子数量、对开 / 单开、以及**每层档案盒的粉色**。
  - 文件：上传 / 删除台账文件，统一存储在服务器。支持**多选文件**和**整个文件夹上传**（保留目录层级并在列表里显示所在文件夹），也支持把文件夹直接拖进上传区；上传失败会明确报出失败数量与原因（不会再出现“没上传成功却提示成功”）。
- 文件预览：后台列表里点「预览」即可在线查看——图片 / PDF 显示服务器加水印的预览图（PDF 可翻页）；`.xlsx/.xls` 用 SheetJS 渲染工作簿表格（前 5 张工作表、每表前 500 行）；`.docx` 用 mammoth 渲染排版与内嵌图片；`.pptx` 按页显示文字；旧版 `.doc`、txt、csv 等由后端抽取文字（UTF-8/GBK 自动识别）；旧版 `.ppt`、压缩包等不支持格式会明确提示下载查看。后端 `/api/files/{id}/text` 会按 ZIP/OLE 内部结构准确区分 docx/xlsx/pptx，不再把 Excel/PPT 误当 Word 解析。
- 用户：管理员可新增 / 修改角色（只读 / 普通用户 / 编辑 / 管理员）、重置密码、删除用户。
  - 备份 / 还原：一键下载备份 zip（台账目录 + 标签样式 + 上传文件 + 用户账号），导入即可按备份直接还原。
  - APK 只做查看，不做后台管理。

## 角色权限

| 角色 | 目录 / 柜体配置 | 导入 | 文件 | 用户 / 备份 / 日志 |
| ---- | ---- | ---- | ---- | -------- |
| 只读 viewer | 查看 | 无 | 查看 / 预览（不可下载） | 无 |
| 普通用户 normal | 查看 | 无 | 查看 / 预览 / 上传文件与文件夹（不可下载、不可删除） | 无 |
| 编辑 editor | 编辑 | 是 | 上传 / 删除 / 下载 | 无 |
| 管理员 admin | 编辑 | 是 | 上传 / 删除 / 下载 | 是 |

## 运行

```bash
# 开发后端（数据接口 + 后台管理网页）
python -m backend.main     # 数据接口 http://127.0.0.1:10600，后台管理 http://127.0.0.1:10600/admin
# 或 Node 版（备选，单端口 10600，仅数据接口）
npm start                  # http://127.0.0.1:10600

# APK 三维界面浏览器预览（可选，非 APK 必需；配合后端 10600）
npm run start:web          # http://127.0.0.1:10500

node tools/qa-tablet.js    # 离线模拟触控，使用样例数据，截图保存到 验证截图/平板
npm run qa                 # 仅限独立测试库，会改测试密码和目录。需先启动测试后端 10600 与 start:web 10500
```

默认管理员账号：**admin**，初始密码 **123456**（**仅出厂值**：系统首次登录后会强制改成新密码，现场请以管理员实际下发的密码为准）。新密码要求**至少 8 位且同时包含字母和数字**。可在「用户」页继续新增账号。

## 内网安全

针对“防止通过内网偷取资料”，后端做了以下加固（Python 版与 Node 版行为一致）：

- **默认密码强制修改**：admin / 123456 首次登录后必须改成新密码才能使用任何功能；其它接口在改密前一律返回 403。
- **服务端会话**：登录令牌对应服务器会话记录，登出 / 改密 / 删号 / 被重置密码都会立即吊销，不再有“假登出”。令牌默认 7 天过期（`TZ_TOKEN_TTL_DAYS`）。
- **文件短时效票据**：下载/预览 URL 只携带 10 分钟有效的独立票据（`TZ_FILE_TICKET_TTL`），主登录令牌不再出现在网址、浏览器历史或服务器日志中。
- **登录限流与锁定**：同一 IP + 账号连续失败 5 次锁定 15 分钟（`TZ_LOGIN_MAX_FAILS`、`TZ_LOGIN_LOCK_SECONDS`）；普通接口按 IP 限流（`TZ_REQ_RATE_LIMIT`，默认 600 次/分）。
- **只读 / 普通用户默认不能下载**：viewer 与 normal 只允许在线预览，禁止下载原始文件（可设 `TZ_VIEWER_CAN_DOWNLOAD=1` 放开）；普通用户额外可以上传文件 / 文件夹，但不能删除文件、不能修改目录 / 柜体配置 / 导入，也不能管理用户、备份、日志。图片 / PDF 预览由服务器叠加“内部资料 + 用户名 + 时间”水印。
- **上传消毒**：文件名去路径、扩展名白名单、危险类型（html/js/exe/bat 等）禁止上传，MIME 收敛到安全集合，下载按附件方式下发并加 `nosniff`。
- **操作审计**：登录、登录失败、文件上传 / 预览 / 下载、备份还原、用户管理等全部记入 `data/app.db` 的审计表，后台管理页新增「操作日志」页（仅管理员可见）。
- **IP 白名单（可选）**：设 `TZ_ALLOWED_IPS=192.168.1.0/24,192.168.1.10` 后，仅白名单内设备可访问，直接挡住内网其它人的扫描与抓取。
- **安全响应头 / 受限 CORS**：全站 `nosniff`、禁止被 iframe 嵌入、后台页 CSP、只允许本机 / 局域网 / 配置来源跨域（`TZ_ALLOWED_ORIGINS` 可追加）。
- **随机签名密钥**：首次启动在 `data/secret.key` 生成随机密钥（可设 `TZ_SECRET_KEY` 覆盖），不再使用硬编码密钥。

环境变量速查（均可选）：

| 变量 | 默认 | 说明 |
| ---- | ---- | ---- |
| `TZ_ALLOWED_IPS` | 空 | 客户端 IP 白名单，逗号分隔，支持 CIDR |
| `TZ_VIEWER_CAN_DOWNLOAD` | 0 | 设为 1 允许只读用户下载原始文件 |
| `TZ_TOKEN_TTL_DAYS` | 7 | 登录令牌有效期（天） |
| `TZ_FILE_TICKET_TTL` | 600 | 文件票据有效期（秒） |
| `TZ_LOGIN_MAX_FAILS` | 5 | 登录失败锁定阈值 |
| `TZ_LOGIN_LOCK_SECONDS` | 900 | 锁定时间（秒） |
| `TZ_MIN_PASSWORD_LEN` | 8 | 最短密码长度（同时要求含字母和数字） |
| `TZ_FORCE_DEFAULT_PWD_CHANGE` | 1 | 设为 0 可跳过“默认密码强制修改” |
| `TZ_SECRET_KEY` | 随机生成 | 签名密钥，部署多实例时需保持一致 |
| `TZ_ALLOWED_ORIGINS` | 本机/局域网 | 额外允许的跨域来源 |

> 注意：Node 备选后端（`npm start`）不包含 PDF 加水印预览能力（图片预览可用），生产环境建议使用 Python 版 `TaizhangBackend.exe`。

## 服务器地址

- 后端数据服务（APK 使用）：`http://<服务器IP>:10600`。
- 三维前端网页：`http://<服务器IP>:10600/`（根地址直接打开三维台账界面，电脑上也能像 APK 一样浏览）。
- 后台管理网页：`http://<服务器IP>:10600/admin`（账号 admin，密码为管理员实际下发的密码，出厂值 123456 首次登录即被要求修改）。
- 电脑端三维前端：统一由后端 10600 端口提供，`http://<服务器IP>:10600/`；**不再使用 10500 前端 EXE/端口**（`前端构建源` 与 `www` 仅作为历史调试/资源目录保留，Windows 发布包只包含 `TaizhangBackend.exe` 和启动脚本）。
- Android App（APK）首次登录时，在「服务器地址」填写电脑局域网 IP，例如 `192.168.1.5`，系统会补全为 `http://192.168.1.5:10600`。自定义端口或 HTTPS 可填完整地址。

## 数据

- 数据库：`data/app.db`（SQLite，Python SQLAlchemy，无需安装数据库）。
- 上传文件：`data/uploads/`。
- 签名密钥：`data/secret.key`（自动生成，请勿删除；删除后所有登录态与文件票据失效）。
- 操作审计：`data/app.db` 审计表 + `data/audit.log`（文本行，便于运维检索）。

## 构建 Android

```bash
npm run cap:sync
npm run build:apk
```

需要与原 APK 并排安装时，先运行 `npm run cap:sync`，再在 `android` 目录运行 `.\gradlew.bat :app:assembleDebug -PtabletPreview`。生成的 `app/build/outputs/apk/debug/app-debug.apk` 显示为「台账查找（平板版）」，包名为 `com.taizhang.sim.tablet`，与原应用独立保存服务器地址和登录状态。默认构建仍使用原包名。

> 注意：Android 已开启 `cleartext`，允许通过 HTTP 连接局域网服务器。

## 构建 iOS / iPad

> iOS 构建必须在 **macOS + Xcode** 环境下进行（Windows 无法编译 iOS）。

```bash
# 1. 同步前端资源到 iOS 工程
npm run cap:sync:ios

# 2. 用 Xcode 打开工程
npm run cap:open:ios
# 或手动打开 ios/App/App.xcworkspace

# 3. 在 Xcode 中：
#    - 选择签名团队（Signing & Capabilities → Team）
#    - 选择目标设备（iPad 模拟器或真机）
#    - 点击 Run 运行，或 Product → Archive 打包
```

配置说明：
- Bundle ID：`com.taizhang.sim`
- 最低系统：iOS 13.0
- 设备支持：iPhone + iPad（`TARGETED_DEVICE_FAMILY = 1,2`）
- 已开启 ATS 明文访问（`NSAllowsArbitraryLoads`），可连接局域网 HTTP 后端
- 首次在 Mac 上打开后需执行 `pod install`（Capacitor sync 会自动执行）

## Windows 部署（平板 + 电脑局域网）

```text
单端口服务（Windows 电脑，免安装 Python/Node，只需 10600 端口）：
  1. 在 backend 目录双击 build_backend.bat 生成 TaizhangBackend.exe。
  2. 把 TaizhangBackend.exe 与启动脚本（启动台账.vbs / 启动后台.vbs / 停止台账.vbs）放到同一目录。
  3. 双击「启动台账.vbs」启动后端并打开三维前端 http://127.0.0.1:10600/ ；
     双击「启动后台.vbs」打开后台管理 http://127.0.0.1:10600/admin 。
  4. 局域网其它设备访问 http://<服务器IP>:10600/ （前端）与 http://<服务器IP>:10600/admin （后台）。
  5. 停止服务双击「停止台账.vbs」；升级前先停止服务并完整备份 data 目录。
  6. 后台管理登录：admin / 初始密码以现场为准（新建库为 123456，首次登录强制改密）。

平板（Android APK）：
  1. 安装 dist 目录的 APK（或 android 重新打包）。
  2. 平板与电脑连同一局域网。
  3. 电脑 ipconfig 查看 IP（如 192.168.1.5）。
  4. 打开 App，登录界面「服务器地址」填电脑的局域网 IP，例如 192.168.1.5，默认端口 10600。
  5. 登录后即可查看三维柜子、搜索台账、查看文件；后台管理请用浏览器访问 /admin。
```

## 版本管理与打包

版本号只维护两个文件，其余位置由脚本自动写入：

- `VERSION` 使用大写 V 加六位数字，例如 V261218。npm 与 iOS 的数字版本对应 26.12.18。
- `build-number.txt`：打包构建号，每打一次包自动 +1，用来生成 Android / 鸿蒙的 `versionCode`（升级安装靠它判断新旧）。

```bash
npm run version             # 查看当前版本、构建号、两端 versionCode
npm run version:sync        # 把 VERSION 写入 package.json、package-lock.json、
                            # android/app/build.gradle、harmony/AppScope/app.json5、README
npm run version:bump        # 版本号 +1（V261218 → V261219）并同步
node tools/version.js bump minor   # V261218 → V261300
node tools/version.js bump major   # V261218 → V270000
```

打包命令会自动递增构建号，产物按版本命名放进 `dist/`：

| 命令 | 产物 |
| ---- | ---- |
| `npm run build:apk`（Windows 也可双击 `build_apk.bat`） | `dist/taizhang-<版本>-debug.apk` |
| `npm run harmony:build` | `dist/taizhang-<版本>-harmony-signed.hap`、`-unsigned.hap` |

- Android `versionCode` = 构建号；鸿蒙 `versionCode` = 主版本 × 1,000,000 + 构建号（例如 V261218 第 20 次构建 → 26000020）。
- `npm run harmony:build` 会自动查找 DevEco Studio（默认 `D:\STUDIO\DevEco Studio`，可用环境变量 `DEVECO_HOME` 指定），在临时目录构建，不往 `harmony/` 里装依赖。
- 在 DevEco Studio 里手动打包前，先跑一次 `npm run version:sync`，让 `app.json5` 的版本号保持最新。
