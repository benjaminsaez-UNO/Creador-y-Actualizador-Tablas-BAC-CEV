using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Threading;
using System.ComponentModel;
using System.Windows.Forms;

internal static class PanelLauncher {
    static string user, root;
    static string Hash(string file) {
        using(var sha=SHA256.Create()) using(var f=File.OpenRead(file))
            return BitConverter.ToString(sha.ComputeHash(f)).Replace("-", "").ToLowerInvariant();
    }
    static void Prepare(string archive, string versionFile, string destination, Action<string> status) {
        string version=File.ReadAllText(Path.Combine(root, versionFile)).Trim();
        string marker=Path.Combine(destination,"panel_package_version.txt");
        if(File.Exists(marker) && File.ReadAllText(marker).Trim()==version) return;
        // Reutilizar el entorno completo ya preparado por la versión anterior.
        if(versionFile=="runtime.version") {
            string old=Path.Combine(destination,"panel_runtime_version.txt");
            string python=Path.Combine(destination,"python.exe");
            string expected=File.ReadAllText(Path.Combine(root,"runtime.python-version")).Trim();
            if(File.Exists(old) && File.Exists(python) &&
               File.ReadAllText(old).Trim()==File.ReadAllText(Path.Combine(root,"runtime.legacy-version")).Trim() &&
               (FileVersionInfo.GetVersionInfo(python).ProductVersion ?? "").StartsWith(expected)) {
                File.WriteAllText(marker,version); return;
            }
        }
        status("Preparando " + archive + ". OneDrive transfiere un solo paquete...");
        string source=Path.Combine(root,archive);
        if(Hash(source)!=version) throw new IOException("El paquete no está completo. Espera a que OneDrive termine de sincronizar: "+archive);
        Directory.CreateDirectory(destination);
        string basePath=Path.GetFullPath(destination)+Path.DirectorySeparatorChar;
        using(var z=ZipFile.OpenRead(source)) {
            int i=0;
            foreach(var entry in z.Entries) {
                string target=Path.GetFullPath(Path.Combine(destination,entry.FullName));
                if(!target.StartsWith(basePath,StringComparison.OrdinalIgnoreCase)) throw new IOException("Ruta inválida dentro del paquete.");
                if(String.IsNullOrEmpty(entry.Name)) { Directory.CreateDirectory(target); continue; }
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                entry.ExtractToFile(target,true);
                if(++i%100==0) status("Extrayendo localmente: "+i+" / "+z.Entries.Count+" archivos");
            }
        }
        File.WriteAllText(marker,version);
    }
    static int Start(bool diagnostic, Action<string> status) {
        using(var mutex=new Mutex(false,"Local\\UnoAFP_PanelSQL_Preparacion")) {
            bool locked=false;
            try {
                try { locked=mutex.WaitOne(0); } catch(AbandonedMutexException) { locked=true; }
                if(!locked) throw new IOException("El panel ya está preparando el entorno. Espera a que termine.");
                Directory.CreateDirectory(user);
                Prepare("entorno.zip","runtime.version",Path.Combine(user,"runtime"),status);
                Prepare("aplicacion.zip","app.version",Path.Combine(user,"app"),status);
                status("Abriendo panel...");
                string python=Path.Combine(user,"runtime",diagnostic?"python.exe":"pythonw.exe");
                string script=Path.Combine(user,"app","iniciar_portable.py");
                var info=new ProcessStartInfo(python,"\""+script+"\""+(diagnostic?" --diagnostico":""));
                info.UseShellExecute=false; info.CreateNoWindow=true; info.WorkingDirectory=user;
                info.EnvironmentVariables["PANEL_USER_DIR"]=user;
                info.EnvironmentVariables["PANEL_RUNTIME_DIR"]=Path.Combine(user,"runtime");
                info.EnvironmentVariables["PANEL_DISTRIBUTION_ROOT"]=root;
                using(var process=Process.Start(info)) {
                    if(diagnostic) { process.WaitForExit(); return process.ExitCode; }
                }
                return 0;
            } finally { if(locked) mutex.ReleaseMutex(); }
        }
    }
    [STAThread] static int Main(string[] args) {
        bool diagnostic=args.Length==1 && args[0]=="--diagnostico";
        try {
            root=AppDomain.CurrentDomain.BaseDirectory;
            if(!File.Exists(Path.Combine(root,"runtime.version"))) root=Path.Combine(root,"distribucion","Panel_SQL_Windows");
            user=Environment.GetEnvironmentVariable("PANEL_USER_DIR");
            if(String.IsNullOrEmpty(user)) user=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"UnoAFP","PanelSQL");
            if(diagnostic) return Start(true,delegate(string s) {});
            Application.EnableVisualStyles();
            var form=new Form(); form.Text="Abriendo Panel SQL"; form.Width=560; form.Height=145;
            form.StartPosition=FormStartPosition.CenterScreen; form.FormBorderStyle=FormBorderStyle.FixedDialog;
            form.MaximizeBox=false; form.MinimizeBox=false; form.ControlBox=false;
            var label=new Label(); label.Dock=DockStyle.Fill; label.Padding=new Padding(12); label.Text="Comprobando entorno local...";
            var bar=new ProgressBar(); bar.Dock=DockStyle.Bottom; bar.Style=ProgressBarStyle.Marquee;
            form.Controls.Add(label); form.Controls.Add(bar);
            Exception failure=null; int result=0;
            var worker=new BackgroundWorker(); worker.WorkerReportsProgress=true;
            worker.DoWork+=delegate { try { result=Start(false,s=>worker.ReportProgress(0,s)); } catch(Exception e) { failure=e; } };
            worker.ProgressChanged+=delegate(object s,ProgressChangedEventArgs e) { label.Text=(string)e.UserState; };
            worker.RunWorkerCompleted+=delegate { form.Close(); };
            form.Shown+=delegate { worker.RunWorkerAsync(); };
            Application.Run(form);
            if(failure!=null) throw failure;
            return result;
        } catch(Exception error) {
            try { Directory.CreateDirectory(user); File.WriteAllText(Path.Combine(user,"error_lanzador.log"),error.ToString()); } catch { }
            if(!diagnostic) MessageBox.Show(error.Message,"Panel SQL",MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }
}
