// 台账查找 - 看门狗与更新程序共享的本地协调契约。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace UpdateControl {
    internal static class LocalLease {
        public static string Marker(string root,string id){return Path.Combine(root,"data","updates","leases",id+".lock");}
        public static string MutexName(string root){using(var sha=SHA256.Create())return "Local\\LedgerBackendUpgrade-"+BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(root.ToLowerInvariant()))).Replace("-","").Substring(0,24);}
        public static string BackendMutex(string root){using(var sha=SHA256.Create())return "Local\\LedgerBackendGuard-"+BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(root.ToLowerInvariant()))).Replace("-","").Substring(0,24);}
    }
    public static class LeaseTool {
        public static int Main(string[] args){
            if(args.Length<2)return 1;string root=Path.GetFullPath(args[1]);string marker=args.Length>2?args[2]:"";int seconds=args.Length>3?int.Parse(args[3]):120;
            try {
                if(args[0]=="upgrader"){
                    using(var m=new Mutex(false,LocalLease.MutexName(root))){if(!m.WaitOne(0))return 2;try{
                        string f=LocalLease.Marker(root,marker);Directory.CreateDirectory(Path.GetDirectoryName(f));File.WriteAllText(f,Process.GetCurrentProcess().Id.ToString());Thread.Sleep(seconds*1000);return 0;
                    }finally{try{File.Delete(LocalLease.Marker(root,marker));}catch{};m.ReleaseMutex();}}
                }
            }catch{return 3;}
            return 0;
        }
    }
}
