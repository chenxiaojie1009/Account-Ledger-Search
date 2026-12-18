// 台账后端升级入口试验（不部署）。当前仅编译门禁：禁止无受信脚本的未完成升级。
using System;
using System.IO;
using System.Threading;

namespace UpdateControl {
    internal static class HostEntry {
        [STAThread]
        public static int Main(string[] args) {
            string root=Path.GetFullPath(Directory.GetCurrentDirectory());
            // Fixed root convention; no command line paths/PIDs. Data is never deleted by this draft.
            if(!File.Exists(Path.Combine(root,"data","updates","release-policy.json")))return 1;
            using(var mutex=new Mutex(false,"Local\\TaizhangUpdateUnsupported")) {
                if(!mutex.WaitOne(0))return 0;
                try {
                    File.AppendAllText(Path.Combine(root,"data","updates","control.log"),DateTime.Now.ToString("s")+" 升级执行端尚未安装\r\n");
                    return 1;
                } finally {mutex.ReleaseMutex();}
            }
        }
    }
}
