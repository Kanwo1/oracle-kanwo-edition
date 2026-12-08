using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Security.Principal;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Oracle · Kanwo Edition")]
[assembly: AssemblyDescription("Установщик Oracle для школьного компьютерного класса")]
[assembly: AssemblyProduct("Oracle Kanwo Edition")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.4.17.0")]
[assembly: AssemblyInformationalVersion("1.4.17")]

internal static class OracleSetup
{
    internal const string Name = "Oracle · Kanwo Edition";
    internal const string LinkName = "Oracle - Kanwo Edition.lnk";
    internal const string IconName = "Oracle Kanwo Edition.ico";
    internal const string GuideName = "Инструкция Oracle Kanwo Edition.html";

    private static readonly Assembly Package = Assembly.GetExecutingAssembly();
    private static readonly string InstallFolder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Programs", "Oracle Kanwo Edition");

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--check-package") return CheckPackage();
        if (args.Length == 2 && args[0] == "--check-extract")
        {
            string testFolder = Path.GetFullPath(args[1]);
            Directory.CreateDirectory(testFolder);
            WriteResource("teacher", Path.Combine(testFolder, "check-teacher.exe"));
            WriteResource("student", Path.Combine(testFolder, "check-student.exe"));
            return 0;
        }
        if (args.Length == 2 && args[0] == "--enable-network")
        {
            try
            {
                var principal = new WindowsPrincipal(WindowsIdentity.GetCurrent());
                if (!principal.IsInRole(WindowsBuiltInRole.Administrator)) return 1;
                var dir = OracleNetwork.ProtectedFolder;
                var helper = Path.Combine(dir, "OracleNetwork.exe");
                Directory.CreateDirectory(dir);
                if ((File.GetAttributes(dir) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Папка сетевого управления является ссылкой.");
                if (File.Exists(helper) && (File.GetAttributes(helper) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Файл сетевого управления является ссылкой.");
                WriteResource("network", helper);
                OracleNetwork.RegisterTasks(args[1], helper);
                return 0;
            }
            catch (Exception error) { MessageBox.Show(error.Message, Name); return 1; }
        }
        if (args.Length == 2 && args[0] == "--teacher-firewall")
        {
            try
            {
                var principal = new WindowsPrincipal(WindowsIdentity.GetCurrent());
                if (!principal.IsInRole(WindowsBuiltInRole.Administrator)) return 1;
                string application = Path.GetFullPath(args[1]);
                if (!File.Exists(application) || Path.GetFileName(application) != "OracleTeacher.exe")
                    return 1;
                OracleNetwork.ConfigureTeacher(application);
                return 0;
            }
            catch (Exception error) { MessageBox.Show(error.Message, Name); return 1; }
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        var window = new InstallerForm();
        if (args.Length == 2 && args[0] == "--check-layout")
        {
            window.Show();
            Application.DoEvents();
            using (var bitmap = new Bitmap(window.Width, window.Height))
            {
                window.DrawToBitmap(bitmap, window.Bounds.Size == bitmap.Size
                    ? new Rectangle(Point.Empty, bitmap.Size) : window.ClientRectangle);
                bitmap.Save(args[1]);
            }
            return 0;
        }
        Application.Run(window);
        return 0;
    }

    private static int CheckPackage()
    {
        foreach (string id in new[] { "teacher", "student", "network", "update", "icon", "graphic", "guide" })
        {
            using (Stream resource = Package.GetManifestResourceStream(id))
                if (resource == null || resource.Length < 100) return 2;
        }
        return 0;
    }

    internal static Icon LoadIcon()
    {
        using (var icon = Package.GetManifestResourceStream("icon"))
        using (var loaded = new Icon(icon))
            return (Icon)loaded.Clone();
    }

    internal static Bitmap LoadGraphic()
    {
        using (var resource = Package.GetManifestResourceStream("graphic"))
        using (var image = Image.FromStream(resource))
            return new Bitmap(image);
    }

    internal static void WriteResource(string id, string path)
    {
        string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (Stream input = Package.GetManifestResourceStream(id))
            {
                if (input == null) throw new IOException("Компонент установки отсутствует.");
                using (FileStream output = File.Create(temp)) input.CopyTo(output);
            }
            if (File.Exists(path)) File.Replace(temp, path, null);
            else File.Move(temp, path);
        }
        finally { if (File.Exists(temp)) File.Delete(temp); }
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "") + "\"";
    }

    private static bool RunElevated(string verb, string argument)
    {
        try
        {
            using (var child = Process.Start(new ProcessStartInfo
            {
                FileName = Application.ExecutablePath,
                UseShellExecute = true,
                Verb = "runas",
                Arguments = verb + " " + Quote(argument),
            }))
            {
                child.WaitForExit();
                return child.ExitCode == 0;
            }
        }
        catch (System.ComponentModel.Win32Exception) { return false; }
    }

    private static void Shortcut(string folder, string path, string icon)
    {
        Directory.CreateDirectory(folder);
        dynamic shell = OracleNetwork.Com("WScript.Shell");
        dynamic link = shell.CreateShortcut(Path.Combine(folder, LinkName));
        link.TargetPath = path;
        link.WorkingDirectory = Path.GetDirectoryName(path);
        link.IconLocation = icon + ",0";
        link.Description = Name;
        link.Save();
    }

    private static int RetireOldStartupLinks(string role)
    {
        var folder = Environment.GetFolderPath(Environment.SpecialFolder.Startup);
        if (!Directory.Exists(folder)) return 0;
        var prefix = role == "teacher" ? "ClassroomTeacher" : "ClassroomStudent";
        dynamic shell = OracleNetwork.Com("WScript.Shell");
        var count = 0;
        foreach (string path in Directory.GetFiles(folder, "*.lnk"))
        {
            string target = shell.CreateShortcut(path).TargetPath;
            string leaf = Path.GetFileName(target);
            if (!leaf.Equals(prefix + ".exe", StringComparison.OrdinalIgnoreCase) &&
                !(leaf.StartsWith(prefix + " (", StringComparison.OrdinalIgnoreCase) &&
                  leaf.EndsWith(").exe", StringComparison.OrdinalIgnoreCase))) continue;
            var archive = Path.Combine(InstallFolder, "StartupBackups");
            Directory.CreateDirectory(archive);
            if ((File.GetAttributes(archive) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Папка резервных копий является ссылкой.");
            var name = Path.GetFileName(path) + ".before-oracle.bak";
            var backup = Path.Combine(archive, name);
            if (File.Exists(backup)) backup = Path.Combine(archive, Guid.NewGuid().ToString("N") + "-" + name);
            File.Move(path, backup);
            count++;
        }
        return count;
    }

    private static bool IsOpen(string role)
    {
        string suffix = role == "teacher" ? "Teacher" : "Student";
        foreach (var process in Process.GetProcesses())
        {
            using (process)
            {
                string name = process.ProcessName;
                if (name.StartsWith("Classroom" + suffix, StringComparison.OrdinalIgnoreCase) ||
                    name.Equals("Oracle" + suffix, StringComparison.OrdinalIgnoreCase)) return true;
            }
        }
        return false;
    }

    internal static string Install(bool forTeacher, bool autostart, bool network, bool launch)
    {
        string role = forTeacher ? "teacher" : "student";
        Directory.CreateDirectory(InstallFolder);
        string fullPath = Path.Combine(InstallFolder, forTeacher ? "OracleTeacher.exe" : "OracleStudent.exe");
        if (File.Exists(fullPath) && IsOpen(role))
            return "Эта роль уже запущена. Закройте Oracle, затем снова откройте установщик.";
        string icon = Path.Combine(InstallFolder, IconName);
        string guide = Path.Combine(InstallFolder, GuideName);
        WriteResource("update", Path.Combine(InstallFolder, "OracleUpdate.exe"));
        WriteResource(role, fullPath);
        WriteResource("icon", icon);
        WriteResource("guide", guide);
        Shortcut(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), fullPath, icon);
        Shortcut(Environment.GetFolderPath(Environment.SpecialFolder.Programs), fullPath, icon);
        using (var key = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run"))
        {
            if (autostart) key.SetValue("OracleKanwoEdition", Quote(fullPath));
            else key.DeleteValue("OracleKanwoEdition", false);
        }
        var result = "Установлено. Ярлык Oracle - Kanwo Edition добавлен на рабочий стол.";
        if (RetireOldStartupLinks(role) > 0)
            result += "\n\nСтарый ярлык Classroom Manager перенесён из автозагрузки в папку StartupBackups рядом с программой.";
        if (network)
        {
            string mode = forTeacher ? "--teacher-firewall" : "--enable-network";
            string argument = forTeacher ? fullPath : WindowsIdentity.GetCurrent().User.Value;
            if (!RunElevated(mode, argument))
                result += "\n\nДополнительная настройка сети не завершилась. Её можно включить повторным запуском установщика.";
        }
        if (launch)
        {
            if (IsOpen(role))
                result += "\n\nОткрыта другая копия этой роли. Закройте её и запустите Oracle с рабочего стола.";
            else Process.Start(new ProcessStartInfo(fullPath) { WorkingDirectory = InstallFolder, UseShellExecute = true });
        }
        return result;
    }

    internal static void OpenGuide()
    {
        string folder = Path.Combine(Path.GetTempPath(), "Oracle Kanwo Guide");
        Directory.CreateDirectory(folder);
        string path = Path.Combine(folder, GuideName);
        WriteResource("guide", path);
        Process.Start(new ProcessStartInfo(path) { UseShellExecute = true });
    }
}

internal sealed class InstallerForm : Form
{
    private readonly RadioButton teacher;
    private readonly RadioButton student;
    private readonly CheckBox autostart;
    private readonly CheckBox network;
    private readonly CheckBox launch;
    private readonly Button install;
    private static readonly Color Canvas = Color.FromArgb(20, 18, 31);
    private static readonly Color Ink = Color.FromArgb(242, 237, 252);
    private static readonly Color Muted = Color.FromArgb(185, 177, 204);
    private static readonly Color Accent = Color.FromArgb(160, 131, 255);

    private Label Label(string text, int y, int size, Color ink)
    {
        var label = new Label { Text = text, Location = new Point(30, y), Size = new Size(476, 50),
            Font = new Font("Segoe UI", size), ForeColor = ink, BackColor = Canvas };
        Controls.Add(label);
        return label;
    }

    public InstallerForm()
    {
        Text = OracleSetup.Name;
        Icon = OracleSetup.LoadIcon();
        BackColor = Canvas;
        ForeColor = Ink;
        Font = new Font("Segoe UI", 10f);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        ClientSize = new Size(536, 455);
        var graphic = new PictureBox { Image = OracleSetup.LoadGraphic(), SizeMode = PictureBoxSizeMode.Zoom,
            Location = new Point(421, 25), Size = new Size(82, 82) };
        Controls.Add(graphic);
        Label("Oracle", 23, 30, Ink).Size = new Size(300, 55);
        Label("KANWO EDITION", 78, 11, Accent).Size = new Size(300, 27);
        Label("Какую роль будет выполнять этот компьютер?", 129, 12, Ink).Height = 31;
        teacher = new RadioButton { Text = "Учитель   ·   управление кабинетом", Location = new Point(32, 171),
            Size = new Size(475, 30), TabIndex = 0 };
        student = new RadioButton { Text = "Ученик   ·   подключение к учителю", Location = new Point(32, 204),
            Size = new Size(475, 30), TabIndex = 1 };
        teacher.CheckedChanged += delegate { UpdateRole(); };
        student.CheckedChanged += delegate { UpdateRole(); };
        Controls.Add(teacher);
        Controls.Add(student);
        autostart = NewCheck("Запускать Oracle при входе в Windows", 256, true);
        network = NewCheck("Дополнительная настройка сети", 291, false);
        launch = NewCheck("Запустить Oracle после установки", 326, true);
        var guide = new LinkLabel { Text = "Открыть инструкцию", LinkColor = Accent,
            Location = new Point(31, 400), Size = new Size(210, 35), TabIndex = 6 };
        guide.LinkClicked += delegate { try { OracleSetup.OpenGuide(); } catch (Exception error) { MessageBox.Show(error.Message); } };
        Controls.Add(guide);
        install = new Button { Text = "Установить", Location = new Point(343, 391), Size = new Size(160, 42),
            FlatStyle = FlatStyle.Flat, BackColor = Accent, ForeColor = Canvas, Cursor = Cursors.Hand, TabIndex = 5 };
        install.FlatAppearance.BorderSize = 0;
        install.Click += delegate { InstallClick(); };
        Controls.Add(install);
        AcceptButton = install;
        network.Enabled = false;
        network.Visible = false;
        install.Enabled = false;
        install.BackColor = Color.FromArgb(61, 51, 80);
        ActiveControl = guide;
    }

    private CheckBox NewCheck(string name, int top, bool value)
    {
        var box = new CheckBox { Text = name, Checked = value, Location = new Point(32, top),
            Size = new Size(475, 30), ForeColor = Muted };
        Controls.Add(box);
        return box;
    }

    private void UpdateRole()
    {
        if (network == null || install == null) return;
        bool selected = teacher.Checked || student.Checked;
        install.Enabled = selected;
        install.BackColor = selected ? Accent : Color.FromArgb(61, 51, 80);
        network.Enabled = selected;
        network.Visible = selected;
        network.Checked = false;
        network.Text = teacher.Checked
            ? "Разрешить подключение в локальном брандмауэре · админ"
            : "Разрешить паузу интернета с панели учителя · админ";
    }

    private void InstallClick()
    {
        if (!teacher.Checked && !student.Checked) return;
        install.Enabled = false;
        Cursor = Cursors.WaitCursor;
        try
        {
            string result = OracleSetup.Install(teacher.Checked, autostart.Checked, network.Checked, launch.Checked);
            MessageBox.Show(this, result, OracleSetup.Name, MessageBoxButtons.OK, MessageBoxIcon.Information);
            Close();
        }
        catch (Exception error)
        {
            MessageBox.Show(this, error.Message, OracleSetup.Name, MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
        finally { Cursor = Cursors.Default; if (!IsDisposed) install.Enabled = true; }
    }
}
