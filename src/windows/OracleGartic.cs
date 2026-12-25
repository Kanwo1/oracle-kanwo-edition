using System;
using System.IO;
using System.Text.RegularExpressions;
using System.Drawing;
using System.Windows.Forms;
using System.Threading;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class GameWindow : Form {
    const string Home = "https://garticphone.com/ru";
    readonly WebView2 web = new WebView2();
    readonly Label info = new Label();
    bool waiting;
    string pending = null;
    [STAThread] static void Main() {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new GameWindow());
    }
    GameWindow() {
        Text = "Gartic Phone · Oracle";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        WindowState = FormWindowState.Maximized;
        MinimumSize = new Size(640, 420);
        BackColor = Color.FromArgb(25, 16, 62);
        info.Dock = DockStyle.Top;
        info.TextAlign = ContentAlignment.MiddleCenter;
        info.Font = new Font("Segoe UI", 11, FontStyle.Bold);
        info.ForeColor = Color.White;
        info.Height = 44;
        info.Text = "Открываем Gartic Phone…";
        web.Dock = DockStyle.Fill;
        web.DefaultBackgroundColor = BackColor;
        Controls.Add(web);
        Controls.Add(info);
        Shown += Init;
    }
    static bool Allowed(string address) {
        Uri parsed;
        return Uri.TryCreate(address, UriKind.Absolute, out parsed) && parsed.Scheme=="https"
            && parsed.Host=="garticphone.com" && parsed.IsDefaultPort && parsed.UserInfo=="";
    }
    async void Init(object sender, EventArgs args) {
        try {
            var profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Oracle Kanwo Edition", "GarticProfile");
            var env = await CoreWebView2Environment.CreateAsync(null,profile,null);
            await web.EnsureCoreWebView2Async(env);
            var view=web.CoreWebView2;
            view.Settings.AreHostObjectsAllowed = false;
            view.Settings.IsWebMessageEnabled = false;
            view.NewWindowRequested += (s,e) => e.Handled=true;
            view.DownloadStarting += (s,e) => e.Cancel=true;
            view.NavigationStarting += (s,e) => {if (!Allowed(e.Uri)) e.Cancel=true;};
            view.NavigationCompleted += Loaded;
            var thread = new Thread(ReadCommands) { IsBackground = true };
            thread.Start();
        } catch { Console.WriteLine("ERROR"); Close(); }
    }
    void ReadCommands(){
        try{
            for(;;){
                string line=Console.ReadLine();
                if (line==null) break;
                BeginInvoke(new Action<string>(Visit),line);
            }
        } catch {}
        try {BeginInvoke(new Action(Close));} catch {}
    }
    bool host, busy, trial, sent;
    int ticks, generation;
    string room, nick;
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer {Interval=450};
    void Visit(string request) {
        var match=Regex.Match(request,@"\AJOIN ([a-zA-Z0-9_-]{5,64})(?: ([0-9]{1,3}))?\z");
        if(request!="HOME" && request!="HOST" && request!="TEST" && !match.Success){
            Console.WriteLine("ERROR");return;
        }
        try{
            timer.Stop();
            timer.Tick-=Check;
            timer.Tick+=Check;
            generation++;
            ticks=0;
            waiting=request=="HOME";
            trial=request=="TEST";
            sent=false;
            host=request=="HOST" || trial;
            room=match.Groups[1].Value;
            nick=match.Groups[2].Value;
            pending=match.Success ? Home+"/"+room : Home;
            info.Text=host ? "Выберите имя и нажмите «Начать». Когда появится лобби, Oracle пригласит учеников." :
                waiting ? "Подождите приглашения учителя." : "Входим в комнату учителя…";
            info.Visible=true;
            if(WindowState==FormWindowState.Minimized) WindowState=FormWindowState.Maximized;
            Activate();
            web.CoreWebView2.Navigate(pending);
        } catch {pending=null;Console.WriteLine("ERROR");}
    }
    void Loaded(object sender, CoreWebView2NavigationCompletedEventArgs args){
        if(pending==null || args.WebErrorStatus==CoreWebView2WebErrorStatus.OperationCanceled) return;
        bool ok=args.IsSuccess && Allowed(web.CoreWebView2.Source) && args.HttpStatusCode>=200 && args.HttpStatusCode<400;
        pending=null;
        if(!ok){info.Text="Не удалось загрузить игру. Проверьте подключение.";Console.WriteLine("ERROR");}
        else if(waiting) Console.WriteLine("HOME_OK");
        else timer.Start();
    }
    // Read only the invite produced synchronously by the lobby's own share button.
    // Restore both copy functions immediately. No access to the OS clipboard.
    const string HostScript=@"(()=>{
        if(location.origin!=='https://garticphone.com'||location.pathname!='/ru/lobby')return '';
        const btn=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='ПРИГЛАСИТЬ' && !x.disabled && x.offsetWidth);
        if(!btn||!(/ЧЕЛ\.\s*\d+\s*\/\s*\d+/i.test(document.body.innerText)))return '';
        if(window.oracleInviteTried)return '';
        window.oracleInviteTried=true;
        const cb=navigator.clipboard, exec=document.execCommand, write=cb?.writeText;
        let result='';
        function capture(v){const m=String(v).match(/^https:\/\/garticphone\.com\/(?:ru\/)?(?:\?c=)?([a-zA-Z0-9_-]{5,64})$/);if(m)result=m[1]}
        const copy=function(k,...a){if(k==='copy'){capture(document.getSelection());capture(document.activeElement?.value);return true}return exec.call(document,k,...a)};
        const save=async t=>capture(t);
        try{
            document.execCommand=copy;
            if(cb)cb.writeText=save;
            if(document.execCommand===copy&&(!cb||cb.writeText===save))btn.click();
        }finally{document.execCommand=exec;if(cb)cb.writeText=write}
        return result||'!';
    })()";
    const string JoinScript=@"(()=>{
        if(location.origin!=='https://garticphone.com')return '';
        const path=location.pathname;
        const text=document.body?.innerText||'';
        if(path==='/ru/lobby'){
            const n=text.match(/ЧЕЛ\.\s*(\d+)\s*\/\s*\d+/i);
            if(n && +n[1]>=2) return 'IN';
            return '';
        }
        if(path!='/ru/ROOMID' && path!='/ru/ROOMID/')return '';
        const button=t=>[...document.querySelectorAll('button')].find(b=>b.innerText.trim()===t&&!b.disabled&&b.offsetWidth);
        if(window.oracleEntered){
            if(text.includes('Реклама. Пожалуйста, подождите'))button('ПРОПУСТИТЬ >')?.click();
            return '';
        }
        let input=document.querySelector('input[type=text]'),start=button('ВОЙТИ');
        if(!input||!start||!text.includes('ПРИГЛАСИЛИ В КОМНАТУ'))return '';
        const name='DESK';
        if(name && input.value!=='ПК '+name){
            Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'ПК '+name);
            input.dispatchEvent(new Event('input',{bubbles:true}));
            return '';
        }
        window.oracleEntered=true;
        start.click();
        return '';
    })()";
    const string TrialScript=@"(()=>{
        if(location.origin!=='https://garticphone.com')return '';
        if(location.pathname==='/ru/lobby'){
            const n=document.body.innerText.match(/ЧЕЛ\.\s*(\d+)\s*\/\s*\d+/i);
            if(n && +n[1]>=2)return 'TWO';
        }
        if(location.pathname!='/ru')return '';
        const button=t=>[...document.querySelectorAll('button')].find(x=>x.innerText.trim()===t&&!x.disabled&&x.offsetWidth);
        if(window.oracleTrial){
            if(document.body.innerText.includes('Реклама. Пожалуйста, подождите'))button('ПРОПУСТИТЬ >')?.click();
            return '';
        }
        let input=document.querySelector('input[type=text]'),start=button('НАЧАТЬ');
        if(!input||!start||!document.body.innerText.includes('АНОНИМНО'))return '';
        if(input.value!=='Учитель'){
            Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'Учитель');
            input.dispatchEvent(new Event('input',{bubbles:true}));
            return '';
        }
        window.oracleTrial=true;
        start.click();
        return '';
    })()";
    async void Check(object sender, EventArgs e){
        if(busy)return;
        busy=true;
        int id=generation;
        try{
            var view=web.CoreWebView2;
            if(!Allowed(view.Source))return;
            if(trial && ticks>=3){
                string seen=await view.ExecuteScriptAsync(TrialScript);
                if(id!=generation || !timer.Enabled)return;
                if(sent && seen=="\"TWO\""){
                    timer.Stop();
                    info.Text="Проверка пройдена. В лобби два игрока.";
                    Console.WriteLine("TWO");
                    return;
                }
            }
            string result=await view.ExecuteScriptAsync(host?HostScript:JoinScript.Replace("DESK",nick).Replace("ROOMID",room));
            if(id!=generation || !timer.Enabled || !Allowed(view.Source))return;
            ticks++;
            if(host && Regex.IsMatch(result,"^\"[a-zA-Z0-9_-]{5,64}\"$")){
                if(!trial)timer.Stop();
                sent=true;
                Console.WriteLine("ROOM "+result.Trim('"'));
                info.Text="Приглашение передано в Oracle. Дождитесь учеников в списке игроков.";
            } else if(!host && result=="\"IN\""){
                timer.Stop();
                info.Visible=false;
                Console.WriteLine("JOIN_OK");
            } else if(result=="\"!\"" || ticks>(host?650:150)){
                timer.Stop();
                info.Text=host?"Воспользуйтесь «Пригласить» и вставьте ссылку в Oracle вручную.":"Автовход не подтверждён. Проверьте приглашение и войдите вручную.";
                Console.WriteLine("MANUAL");
            }
        } catch {timer.Stop();Console.WriteLine("MANUAL");}
        finally{busy=false;}
    }
}
