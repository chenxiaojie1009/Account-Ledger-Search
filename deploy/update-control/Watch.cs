// 台账看门狗与升级事务使用同一命名临界区，升级中不会直接启动旧后端。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace UpdateControl {
    internal static class Watchdog {
        static string Root,Work,Log,Port;
        static string Read(string path){try{return File.ReadAllText(path,Encoding.UTF8);}catch{return "";}}
        static string HashTag(string v){using(var h=SHA256.Create())return BitConverter.ToString(h.ComputeHash(Encoding.UTF8.GetBytes(v))).Replace("-","").ToLowerInvariant().Substring(0,24);}
        static void Write(string message){try{File.AppendAllText(Log,DateTime.Now.ToString("s")+" "+message+"\r\n",Encoding.UTF8);}catch{}}
        static Dictionary<string,object> Obj(string text){try{return new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(text);}catch{return new Dictionary<string,object>();}}
        static string Val(Dictionary<string,object> d,string k){object x;return d.TryGetValue(k,out x)&&x!=null?Convert.ToString(x):"";}
        public static int Run(){
            Root=Path.GetFullPath(Directory.GetCurrentDirectory());Work=Path.Combine(Root,"data","updates");Log=Path.Combine(Work,"watchdog.log");
            Port=Read(Path.Combine(Work,"service-port.txt")).Trim();Directory.CreateDirectory(Work);
            var gate=new Mutex(false,"Local\\LedgerCriticalSection-"+HashTag(Root.ToLowerInvariant()));bool requested=false;
            while(true){
                bool held=false;
                try{
                    try{held=gate.WaitOne(450);}catch(AbandonedMutexException){held=true;}
                    if(!held){Thread.Sleep(300);continue;}
                    bool online=false;
                    if(Port.Length>0){try{HttpWebRequest req=(HttpWebRequest)WebRequest.Create("http://127.0.0.1:"+Port+"/api/health");req.Proxy=null;req.Timeout=1000;
                            using(var response=(HttpWebResponse)req.GetResponse())using(var reader=new StreamReader(response.GetResponseStream())){
                                var h=Obj(reader.ReadToEnd());online=Val(h,"service")=="taizhang-backend"&&Val(h,"probe")!="true";
                            }
                        }catch{}
                    }
                    if(!online&&Port.Length>0){
                        string launcher=Path.Combine(Root,"update-launcher.exe");
                        if(File.Exists(launcher)&&!requested){Write("offline; requesting managed recovery");requested=true;}
                        if(File.Exists(launcher)&&requested){
                            using(var p=Process.Start(new ProcessStartInfo(launcher,"--restore-watch"){WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden})){
                                if(p!=null&&!p.WaitForExit(12000)){try{p.Kill();}catch{}}
                            }
                        }
                    }else if(online)requested=false;
                }catch(Exception e){Write(e.Message);}
                finally{if(held)gate.ReleaseMutex();}
                Thread.Sleep(900);
            }
        }
    }
}
