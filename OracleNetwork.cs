using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Threading;

internal static class OracleNetwork
{
    internal const string PauseTask = "Oracle Kanwo - Pause Internet";
    internal const string ResumeTask = "Oracle Kanwo - Resume Internet";
    internal const string RuleName = "Oracle Kanwo - Temporary internet pause";
    internal const string PublicNetworks =
        "1.0.0.0-9.255.255.255,11.0.0.0-100.63.255.255,100.128.0.0-126.255.255.255," +
        "128.0.0.0-169.253.255.255,169.255.0.0-172.15.255.255,172.32.0.0-192.167.255.255," +
        "192.169.0.0-223.255.255.255,2000::/3";

    internal static dynamic Com(string name)
    {
        return Activator.CreateInstance(Type.GetTypeFromProgID(name, true));
    }

    internal static string ProtectedFolder
    {
        get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Oracle Kanwo Network"); }
    }

    private static void RemoveRule()
    {
        dynamic policy = Com("HNetCfg.FwPolicy2");
        policy.Rules.Remove(RuleName);
    }

    private static void State(string value)
    {
        File.WriteAllText(Path.Combine(ProtectedFolder, "status.txt"), value, System.Text.Encoding.ASCII);
    }

    internal static dynamic TaskFolder(out dynamic scheduler)
    {
        scheduler = Com("Schedule.Service");
        scheduler.Connect();
        return scheduler.GetFolder(@"\");
    }

    internal static void RegisterTasks(string accountSid, string application)
    {
        var sid = new SecurityIdentifier(accountSid).Value;
        dynamic scheduler;
        dynamic folder = TaskFolder(out scheduler);
        string sddl = "D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;GRGX;;;" + sid + ")";
        for (int index = 0; index < 2; index++)
        {
            bool pause = index == 0;
            dynamic task = scheduler.NewTask(0);
            task.RegistrationInfo.Author = "Oracle · Kanwo Edition";
            task.RegistrationInfo.Description = pause ? "Пауза интернета на 10 минут" : "Снятие паузы интернета Oracle";
            task.Principal.UserId = "SYSTEM";
            task.Principal.LogonType = 5;
            task.Principal.RunLevel = 1;
            task.Settings.DisallowStartIfOnBatteries = false;
            task.Settings.StopIfGoingOnBatteries = false;
            task.Settings.ExecutionTimeLimit = pause ? "PT12M" : "PT1M";
            task.Settings.MultipleInstances = 2;
            task.Settings.AllowDemandStart = true;
            task.Settings.Hidden = false;
            dynamic action = task.Actions.Create(0);
            action.Path = application;
            action.Arguments = pause ? "pause" : "resume";
            action.WorkingDirectory = ProtectedFolder;
            if (!pause) task.Triggers.Create(8);
            folder.RegisterTaskDefinition(pause ? PauseTask : ResumeTask, task, 6, "SYSTEM", null, 5, sddl);
        }
        RemoveRule();
        State("ready");
    }

    internal static void ConfigureTeacher(string application)
    {
        dynamic policy = Com("HNetCfg.FwPolicy2");
        foreach (var port in new[] { 45454, 45455 })
        {
            string name = "Oracle Kanwo Teacher LAN " + port;
            policy.Rules.Remove(name);
            dynamic rule = Com("HNetCfg.FWRule");
            rule.Name = name;
            rule.Description = "Подключение Oracle из локальной сети в доверенном профиле Windows";
            rule.ApplicationName = application;
            rule.Direction = 1;
            rule.Action = 1;
            rule.Profiles = 3;
            rule.RemoteAddresses = "LocalSubnet";
            rule.Protocol = port == 45454 ? 17 : 6;
            rule.LocalPorts = port.ToString();
            rule.Enabled = true;
            policy.Rules.Add(rule);
        }
    }

    private static void Resume()
    {
        dynamic scheduler;
        dynamic folder = TaskFolder(out scheduler);
        try { folder.GetTask(PauseTask).Stop(0); }
        catch (COMException) { }
        RemoveRule();
        State("ready");
    }

    private static dynamic PauseRule()
    {
        dynamic rule = Com("HNetCfg.FWRule");
        rule.Name = RuleName;
        rule.Description = "Временная пауза публичного интернета. Локальная сеть остаётся доступна.";
        rule.Direction = 2;
        rule.Action = 0;
        rule.Profiles = 7;
        rule.Protocol = 256;
        rule.RemoteAddresses = PublicNetworks;
        rule.Enabled = true;
        return rule;
    }

    private static int Main(string[] args)
    {
        if (args.Length != 1) return 1;
        if (args[0] == "check")
        {
            string ranges = PauseRule().RemoteAddresses;
            return ranges.Contains("2000::/3") ? 0 : 1;
        }
        var identity = WindowsIdentity.GetCurrent();
        if (identity.User == null || identity.User.Value != "S-1-5-18") return 1;
        try
        {
            if (args[0] == "resume") { Resume(); return 0; }
            if (args[0] != "pause") return 1;
            dynamic policy = Com("HNetCfg.FwPolicy2");
            RemoveRule();
            State("starting");
            try
            {
                policy.Rules.Add(PauseRule());
                State("paused");
                Thread.Sleep(TimeSpan.FromMinutes(10));
            }
            finally
            {
                RemoveRule();
                State("ready");
            }
            return 0;
        }
        catch (Exception)
        {
            try { RemoveRule(); State("error"); } catch { }
            return 2;
        }
    }
}
