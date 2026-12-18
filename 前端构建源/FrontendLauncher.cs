/* 台账查找系统 - 电脑端三维前端（单文件 EXE，无窗口版）
 *
 * 内置 www 前端页面，双击启动（不会弹出黑色控制台窗口）：
 *   1) 检测 / 自动启动后端（本目录 TaizhangBackend*.exe，端口 10600）
 *   2) 本地启动静态服务（0.0.0.0:10500，监听全部网卡、内网可访问）
 *   3) 自动打开默认浏览器进入三维台账界面
 *   4) 已在运行时不重复启动，直接打开已有页面
 *
 * 无窗口说明：编译为 GUI 子系统（/target:winexe），没有控制台，因此一切运行信息
 * 写入同目录「前端运行日志.txt」；启动失败 / 浏览器打不开时用系统弹窗提示。
 * 停止方式：双击「停止前端.vbs」，或用任务管理器结束该程序（关闭浏览器不会停止服务）。
 *
 * 命令行参数：
 *   --no-browser  不自动打开浏览器
 *   --no-backend  不自动启动后端
 *
 * 编译要求：C# 5 / .NET Framework 4.x（Windows 自带 csc.exe）。
 * 注意：此源码保持 C# 5 语法，不要使用字符串插值等新语法。
 */
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

[assembly: AssemblyInformationalVersion("V261218")]
[assembly: AssemblyFileVersion("26.12.18.20")]

namespace TaizhangFrontend
{
    internal static class Program
    {
        private const string BACKEND_HOST = "127.0.0.1";
        private const int BACKEND_PORT = 10600;
        private const int DEFAULT_WEB_PORT = 10500;
        private const int MAX_TRY_PORTS = 6;

        private static volatile bool _running = true;
        private static volatile bool _exitRequested;
        private static int _webPort = DEFAULT_WEB_PORT;
        private static bool _noBrowser;
        private static bool _noBackend;
        private static bool _alreadyRunning;
        private static int _notified;
        private static string _logFile;
        private static readonly object _logLock = new object();

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern int MessageBoxW(IntPtr hWnd, string text, string caption, uint type);

        private static void Main(string[] args)
        {
            try { Console.OutputEncoding = Encoding.UTF8; } catch { }
            try { Console.Title = "台账查找系统 - 三维前端"; } catch { }

            string selfDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            if (string.IsNullOrEmpty(selfDir)) selfDir = Directory.GetCurrentDirectory();

            InitLog(selfDir);
            try
            {
                AppDomain.CurrentDomain.UnhandledException += delegate(object s, UnhandledExceptionEventArgs e)
                {
                    Log("发生未处理异常: " + (e.ExceptionObject == null ? "(未知)" : e.ExceptionObject.ToString()));
                };
            }
            catch { }

            try
            {
                Run(selfDir, args);
            }
            catch (Exception ex)
            {
                Log("启动过程出错: " + ex.Message);
                Log(ex.ToString());
            }

            Log("");
            Log("前端服务在后台运行（无窗口版不会显示任何窗口，也不会显示黑框）。");
            Log("停止方式：双击本目录「停止前端.vbs」，或用任务管理器结束「台账查找前端.exe」。");
            Log("运行日志: " + (_logFile == null ? "(无法写入文件)" : _logFile));

            // 关键修复：旧版在这里用 Console.ReadKey(true) 阻塞等待按键，一旦输入被
            // 重定向、或进程没有真正的控制台（部分启动器 / 计划任务 / 脚本调用），
            // ReadKey 会立刻抛异常，程序随即退出——表现为“黑色窗口一闪而过”，
            // 浏览器打开时 10500 上的静态服务已经停止，于是页面打不开。
            // 现在改成：后台线程读键（读不到也不影响），主线程常驻，服务不再依赖控制台输入。
            try
            {
                Thread keyThread = new Thread(WaitForKey);
                keyThread.IsBackground = true;
                keyThread.Start();
            }
            catch { }
            try
            {
                Console.CancelKeyPress += delegate(object s, ConsoleCancelEventArgs e)
                {
                    e.Cancel = true;
                    _exitRequested = true;
                };
            }
            catch { }

            while (!_exitRequested)
            {
                try { Thread.Sleep(500); } catch { break; }
            }

            _running = false;
            Log("前端服务已停止。");
        }

        private static void WaitForKey()
        {
            // 只有真正读到了按键才退出；没有控制台 / 输入被重定向时抛异常，
            // 此时什么都不做，交给主线程常驻，服务照常提供。
            try
            {
                Console.ReadKey(true);
                _exitRequested = true;
            }
            catch { }
        }

        private static void Run(string selfDir, string[] args)
        {
            foreach (string a in args)
            {
                if (a == "--no-browser") _noBrowser = true;
                else if (a == "--no-backend") _noBackend = true;
            }

            try
            {
                Console.ForegroundColor = ConsoleColor.Cyan;
                Console.WriteLine("台账查找系统 - 三维前端 v1.0");
                Console.ResetColor();
            }
            catch { }   // 无窗口（GUI 子系统）运行时没有控制台，这里必须容错
            Log("程序目录: " + selfDir);

            // 1) 后端检测 / 自动启动
            if (ProbePort(BACKEND_HOST, BACKEND_PORT, 800))
            {
                Log("后端服务运行中: http://" + BACKEND_HOST + ":" + BACKEND_PORT);
            }
            else if (_noBackend)
            {
                Log("后端未运行（--no-backend，跳过自动启动）");
            }
            else
            {
                string bex = FindBackendExe(selfDir);
                if (bex == null)
                {
                    Log("后端未运行，且本目录未找到 TaizhangBackend*.exe");
                    Log("请先双击「启动.vbs」启动后端，或把后端 EXE 与本程序放同一文件夹。");
                }
                else
                {
                    Log("后端未运行，正在自动启动: " + Path.GetFileName(bex));
                    try
                    {
                        Process p = new Process();
                        p.StartInfo.FileName = bex;
                        p.StartInfo.WorkingDirectory = selfDir;
                        p.StartInfo.UseShellExecute = false;
                        p.StartInfo.CreateNoWindow = true;
                        if (p.Start())
                        {
                            if (WaitPort(BACKEND_HOST, BACKEND_PORT, 20000))
                                Log("后端已就绪（端口 " + BACKEND_PORT + "）。");
                            else
                                Log("后端启动中，暂时未响应；可稍后在浏览器重试登录。");
                        }
                    }
                    catch (Exception ex)
                    {
                        Log("启动后端失败: " + ex.Message);
                    }
                }
            }

            // 2) 前端静态服务
            bool served = false;
            if (ProbePort("127.0.0.1", DEFAULT_WEB_PORT, 500))
            {
                // 10500 已有前端在运行：不再起第二个（无窗口运行时重复实例很难发现）
                _webPort = DEFAULT_WEB_PORT;
                _running = false;
                _alreadyRunning = true;
                Log("10500 端口上已有前端在运行，本次不再重复启动，直接打开已有页面。");
            }
            else
            {
                int port = FindFreePort(DEFAULT_WEB_PORT, MAX_TRY_PORTS);
                if (port < 0)
                {
                    _webPort = DEFAULT_WEB_PORT;
                    _running = false;
                    Log("端口 " + DEFAULT_WEB_PORT + " 已被其它程序占用，无法启动前端服务。");
                    NotifyOnce("前端无法启动：端口 " + DEFAULT_WEB_PORT + " 已被其它程序占用。");
                }
                else
                {
                    _webPort = port;
                    Thread t = new Thread(ServerLoop);
                    t.IsBackground = true;
                    t.Start();
                    // 等静态服务真正起来再打开浏览器，避免浏览器比服务先到
                    if (WaitPort("127.0.0.1", port, 5000))
                    {
                        served = true;
                        Log("前端页面已启动: http://127.0.0.1:" + port + "/  (内网: " + GetLanAddresses(port) + ")");
                    }
                    else
                    {
                        Log("警告: 静态服务 5 秒内未就绪（端口可能被占用或被安全软件拦截）。");
                        NotifyOnce("前端服务启动失败：端口 " + port + " 无法对外提供访问，"
                                   + "可能被其它程序占用或被安全软件拦截。");
                    }
                }
            }

            // 3) 打开浏览器
            string url = "http://127.0.0.1:" + _webPort + "/";
            if (!_noBrowser)
            {
                Log("正在打开浏览器…");
                try
                {
                    Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
                }
                catch (Exception ex)
                {
                    Log("自动打开浏览器失败，请手动访问: " + url);
                    Log("  原因: " + ex.Message);
                    NotifyOnce("前端已启动，但自动打开浏览器失败。\r\n请手动在浏览器打开：" + url);
                }
            }
            else
            {
                Log("（--no-browser，跳过自动打开浏览器）");
            }

            Log("");
            Log("使用提示:");
            Log("  本机访问      http://127.0.0.1:" + _webPort + "/");
            Log("  内网设备访问  " + GetLanAddresses(_webPort) + "  (如无法访问请检查 Windows 防火墙)");
            Log("  后台管理网页  http://" + BACKEND_HOST + ":" + BACKEND_PORT + "/admin");
            Log("  首次登录 admin / 123456，按提示修改初始密码后再使用。");
            Log("  停止前端：双击本目录「停止前端.vbs」");

            // 本次没有真正对外提供服务（已在运行 / 端口被占）时直接退出，避免留下看不见的常驻进程
            if (_alreadyRunning || !served) _exitRequested = true;
        }

        /* ---------------- 前端静态服务 ---------------- */

        private static void ServerLoop()
        {
            TcpListener listener = null;
            try
            {
                listener = new TcpListener(IPAddress.Any, _webPort);
                listener.Start();
            }
            catch (Exception ex)
            {
                Log("前端服务启动失败: " + ex.Message);
                return;
            }
            Log("静态服务就绪（127.0.0.1:" + _webPort + "）。");
            while (_running)
            {
                TcpClient client = null;
                try { client = listener.AcceptTcpClient(); }
                catch { break; }
                if (client != null)
                    ThreadPool.QueueUserWorkItem(HandleClient, client);
            }
            try { listener.Stop(); } catch { }
        }

        private static void HandleClient(object state)
        {
            TcpClient client = (TcpClient)state;
            try
            {
                using (client)
                {
                    client.NoDelay = true;
                    NetworkStream ns = client.GetStream();
                    ns.ReadTimeout = 5000;
                    ns.WriteTimeout = 10000;

                    byte[] buf = new byte[16384];
                    int pos = 0;
                    int headerEnd = -1;
                    DateTime deadline = DateTime.UtcNow.AddSeconds(8);
                    while (pos < buf.Length)
                    {
                        int n = ns.Read(buf, pos, buf.Length - pos);
                        if (n <= 0) break;
                        pos += n;
                        headerEnd = FindHeaderEnd(buf, pos);
                        if (headerEnd >= 0) break;
                        if (DateTime.UtcNow > deadline) break;
                    }
                    if (headerEnd < 0) return;

                    string head = Encoding.ASCII.GetString(buf, 0, headerEnd);
                    string[] lines = head.Split('\n');
                    string requestLine = lines.Length > 0 ? lines[0].Trim() : "";
                    string[] parts = requestLine.Split(' ');
                    if (parts.Length < 2) return;
                    string method = parts[0];
                    string path = parts[1];
                    if (method != "GET" && method != "HEAD")
                    {
                        RespondSimple(ns, "405 Method Not Allowed", "text/plain; charset=utf-8",
                                      "405 Method Not Allowed");
                        return;
                    }
                    Serve(ns, method, path);
                }
            }
            catch { /* 客户端异常直接忽略 */ }
        }

        private static void Serve(NetworkStream ns, string method, string rawPath)
        {
            string p = rawPath;
            int q = p.IndexOf('?');
            if (q >= 0) p = p.Substring(0, q);
            string decoded;
            try { decoded = Uri.UnescapeDataString(p); }
            catch { decoded = p; }
            if (decoded.Length == 0) decoded = "/";
            if (decoded == "/") decoded = "/index.html";
            if (decoded.StartsWith("/")) decoded = decoded.Substring(1);

            // 路径穿越防护（资源是嵌入内存的，双重保险）
            if (decoded.IndexOf("..", StringComparison.Ordinal) >= 0
                || decoded.IndexOf('\\') >= 0
                || decoded.IndexOf(':') >= 0)
            {
                RespondSimple(ns, "404 Not Found", "text/plain; charset=utf-8", "404 Not Found");
                return;
            }

            string resName = "www." + decoded.Replace('/', '.');
            byte[] body = LoadResource(resName, decoded);
            if (body == null)
            {
                RespondSimple(ns, "404 Not Found", "text/plain; charset=utf-8",
                              "404 Not Found: /" + decoded);
                return;
            }
            Respond(ns, "200 OK", MimeOf(decoded), body, method == "HEAD");
        }

        private static byte[] LoadResource(string resName, string filePath)
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            byte[] body = ReadResource(asm, resName);
            if (body == null) return null;
            // 首页注入：首次打开时预填后端地址（本机默认 127.0.0.1:10600）
            if (resName == "www.index.html")
            {
                string html = Encoding.UTF8.GetString(body);
                // 预填后端地址：跟随浏览器实际访问的主机名。
                // 本机打开 → http://127.0.0.1:10600；用局域网 IP（或平板/手机）打开
                // → http://<该IP>:10600，避免在平板上被预填成 127.0.0.1 而连不上。
                string inject = "<script>/*launcher-seed*/try{if(!localStorage.getItem('taizhang_api_base')){"
                    + "var h=location.hostname||'127.0.0.1';"
                    + "localStorage.setItem('taizhang_api_base',location.protocol+'//'+h+':" + BACKEND_PORT + "');"
                    + "}}catch(e){}</script>";
                int idx = html.IndexOf("</head>", StringComparison.OrdinalIgnoreCase);
                if (idx >= 0)
                    html = html.Substring(0, idx) + inject + html.Substring(idx);
                else
                    html = inject + html;
                body = Encoding.UTF8.GetBytes(html);
            }
            return body;
        }

        private static byte[] ReadResource(Assembly asm, string name)
        {
            try
            {
                using (Stream s = asm.GetManifestResourceStream(name))
                {
                    if (s == null) return null;
                    byte[] data = new byte[s.Length];
                    int read = 0;
                    while (read < data.Length)
                    {
                        int n = s.Read(data, read, data.Length - read);
                        if (n <= 0) break;
                        read += n;
                    }
                    return data;
                }
            }
            catch { return null; }
        }

        private static string MimeOf(string path)
        {
            string ext = "";
            int i = path.LastIndexOf('.');
            if (i >= 0) ext = path.Substring(i).ToLowerInvariant();
            switch (ext)
            {
                case ".html": case ".htm": return "text/html; charset=utf-8";
                case ".js":   case ".mjs": return "application/javascript; charset=utf-8";
                case ".css":  return "text/css; charset=utf-8";
                case ".svg":  return "image/svg+xml";
                case ".png":  return "image/png";
                case ".jpg":  case ".jpeg": return "image/jpeg";
                case ".gif":  return "image/gif";
                case ".ico":  return "image/x-icon";
                case ".woff": return "font/woff";
                case ".woff2": return "font/woff2";
                case ".ttf":  return "font/ttf";
                case ".json": case ".map": return "application/json; charset=utf-8";
                case ".pdf":  return "application/pdf";
                case ".txt":  return "text/plain; charset=utf-8";
                case ".mp4":  return "video/mp4";
                case ".webm": return "video/webm";
                default:      return "application/octet-stream";
            }
        }

        private static void Respond(NetworkStream ns, string status, string contentType,
                                    byte[] body, bool headOnly)
        {
            StringBuilder sb = new StringBuilder();
            sb.Append("HTTP/1.1 ").Append(status).Append("\r\n");
            sb.Append("Content-Type: ").Append(contentType).Append("\r\n");
            sb.Append("Content-Length: ").Append(body.Length.ToString(CultureInfo.InvariantCulture)).Append("\r\n");
            sb.Append("Cache-Control: no-cache\r\n");
            sb.Append("X-Content-Type-Options: nosniff\r\n");
            sb.Append("Connection: close\r\n\r\n");
            byte[] hdr = Encoding.ASCII.GetBytes(sb.ToString());
            ns.Write(hdr, 0, hdr.Length);
            if (!headOnly) ns.Write(body, 0, body.Length);
            ns.Flush();
        }

        private static void RespondSimple(NetworkStream ns, string status, string contentType, string text)
        {
            byte[] body = Encoding.UTF8.GetBytes(text);
            Respond(ns, status, contentType, body, false);
        }

        private static int FindHeaderEnd(byte[] buf, int len)
        {
            for (int i = 0; i < len - 3; i++)
            {
                if (buf[i] == 13 && buf[i + 1] == 10 && buf[i + 2] == 13 && buf[i + 3] == 10)
                    return i;
            }
            for (int i = 0; i < len - 1; i++)
            {
                if (buf[i] == 10 && buf[i + 1] == 10)
                    return i;
            }
            return -1;
        }

        /* ---------------- 后端检测 / 端口检测 ---------------- */

        private static bool ProbePort(string host, int port, int timeoutMs)
        {
            try
            {
                using (TcpClient c = new TcpClient())
                {
                    IAsyncResult ar = c.BeginConnect(host, port, null, null);
                    if (!ar.AsyncWaitHandle.WaitOne(timeoutMs, false)) return false;
                    c.EndConnect(ar);
                    return c.Connected;
                }
            }
            catch { return false; }
        }

        private static bool WaitPort(string host, int port, int totalMs)
        {
            DateTime end = DateTime.UtcNow.AddMilliseconds(totalMs);
            while (DateTime.UtcNow < end)
            {
                if (ProbePort(host, port, 500)) return true;
                Thread.Sleep(500);
            }
            return ProbePort(host, port, 500);
        }

        private static int FindFreePort(int start, int count)
        {
            for (int i = 0; i < count; i++)
            {
                if (!ProbePort("127.0.0.1", start + i, 300)) return start + i;
            }
            return -1;
        }

        private static string GetLanAddresses(int port)
        {
            StringBuilder sb = new StringBuilder();
            try
            {
                string host = Dns.GetHostName();
                IPAddress[] addrs = Dns.GetHostAddresses(host);
                foreach (IPAddress a in addrs)
                {
                    if (a.AddressFamily == AddressFamily.InterNetwork && !IPAddress.IsLoopback(a))
                    {
                        if (sb.Length > 0) sb.Append("  ");
                        sb.Append("http://" + a.ToString() + ":" + port + "/");
                    }
                }
            }
            catch { }
            if (sb.Length == 0) sb.Append("(未检测到局域网IP，请用 ipconfig 查看)");
            return sb.ToString();
        }

        private static string FindBackendExe(string dir)
        {
            try
            {
                string[] files = Directory.GetFiles(dir, "TaizhangBackend*.exe");
                if (files.Length > 0) return files[0];
            }
            catch { }
            return null;
        }

        /* ---------------- 日志与弹窗提示 ---------------- */

        /// <summary>无窗口运行时唯一能提醒用户的方式：系统弹窗（同一进程只弹一次）。</summary>
        private static void NotifyOnce(string msg)
        {
            if (Interlocked.Exchange(ref _notified, 1) == 1) return;
            try
            {
                MessageBoxW(IntPtr.Zero,
                    msg + "\r\n\r\n运行日志：" + (_logFile == null ? "(无法写入文件)" : _logFile),
                    "台账查找前端", 0x00000030 /* MB_ICONWARNING */);
            }
            catch { }
        }

        private static void InitLog(string dir)
        {
            string path = null;
            try { path = Path.Combine(dir, "前端运行日志.txt"); }
            catch { path = null; }
            try
            {
                if (path != null)
                {
                    FileInfo fi = new FileInfo(path);
                    if (fi.Exists && fi.Length > 512 * 1024) File.Delete(path);
                    File.AppendAllText(path,
                        "\r\n==== " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " 启动 ====\r\n",
                        Encoding.UTF8);
                    _logFile = path;
                    return;
                }
            }
            catch { }
            // 程序目录不可写时退到临时目录
            try
            {
                string tmp = Path.Combine(Path.GetTempPath(), "台账查找前端-运行日志.txt");
                File.AppendAllText(tmp,
                    "\r\n==== " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " 启动 ====\r\n",
                    Encoding.UTF8);
                _logFile = tmp;
            }
            catch { _logFile = null; }
        }

        private static void Log(string msg)
        {
            try { Console.WriteLine("  " + msg); } catch { }
            if (_logFile == null) return;
            try
            {
                lock (_logLock)
                {
                    File.AppendAllText(_logFile,
                        DateTime.Now.ToString("HH:mm:ss") + "  " + msg + "\r\n", Encoding.UTF8);
                }
            }
            catch { }
        }
    }
}
