using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

// Runs as the current Windows user. The only executable it can replace is
// the paired student executable beside this updater.
internal static class OracleUpdate
{
    private const string Magic = "ORCLUPD1";
    private const int HeaderSize = 56;
    private const int SignatureSize = 384;
    private const int MaximumPayload = 160 * 1024 * 1024;
    private const string StudentName = "OracleStudent.exe";
    private static readonly string Home = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);

    private static int Main(string[] args)
    {
        try
        {
            if (args.Length == 2 && args[0] == "verify")
            {
                using (var package = OpenPackage(args[1])) CheckPackage(package, 0, 0);
                return 0;
            }
            long current, requested;
            int owner;
            if (args.Length != 5 || args[0] != "apply" || !Regex.IsMatch(args[1], "\\A[0-9a-f]{32}\\z") ||
                !long.TryParse(args[2], out current) || !long.TryParse(args[3], out requested) ||
                !int.TryParse(args[4], out owner) || current < 1 || requested <= current) return 2;
            return Apply(args[1], current, requested, owner);
        }
        catch (Exception) { return 1; }
    }

    private static FileStream OpenPackage(string path)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Package is a link.");
        return new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
    }

    private static byte[] CheckPackage(Stream package, long current, long requested)
    {
        var reader = new BinaryReader(package, Encoding.ASCII, true);
        byte[] header = reader.ReadBytes(HeaderSize);
        if (header.Length != HeaderSize || Encoding.ASCII.GetString(header, 0, 8) != Magic)
            throw new InvalidDataException("Unknown update format.");
        long version = BitConverter.ToInt64(header, 8);
        long size = BitConverter.ToInt64(header, 16);
        if (version <= current || (requested != 0 && requested != version) || size < 1024 * 1024 ||
            size > MaximumPayload || package.Length != HeaderSize + SignatureSize + size)
            throw new InvalidDataException("Update version or length mismatch.");
        byte[] signature = reader.ReadBytes(SignatureSize);
        using (var rsa = new RSACryptoServiceProvider(new CspParameters(24)))
        using (var key = new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("update-public-key")))
        {
            rsa.PersistKeyInCsp = false;
            rsa.FromXmlString(key.ReadToEnd());
            if (!rsa.VerifyData(header, CryptoConfig.MapNameToOID("SHA256"), signature))
                throw new InvalidDataException("Update signature invalid.");
        }
        var expected = new byte[32];
        Array.Copy(header, 24, expected, 0, expected.Length);
        CheckContent(package, expected);
        package.Position = HeaderSize + SignatureSize;
        return expected;
    }

    private static void CheckContent(Stream file, byte[] expected)
    {
        using (var sha = SHA256.Create())
        {
            byte[] actual = sha.ComputeHash(file);
            int mismatch = 0;
            for (int i = 0; i < actual.Length; i++) mismatch |= actual[i] ^ expected[i];
            if (mismatch != 0) throw new InvalidDataException("Update content invalid.");
        }
    }

    private static void Record(string path, string value)
    {
        string temporary = path + ".tmp";
        File.WriteAllText(temporary, value, Encoding.ASCII);
        if (File.Exists(path)) File.Replace(temporary, path, null);
        else File.Move(temporary, path);
    }

    private static Process StartStudent(string path, string token, long version)
    {
        var start = new ProcessStartInfo(path) { UseShellExecute = false, WorkingDirectory = Home };
        var keys = new System.Collections.Generic.List<string>();
        foreach (string key in start.EnvironmentVariables.Keys)
            if (key.StartsWith("_PYI_", StringComparison.OrdinalIgnoreCase) || key == "_MEIPASS2") keys.Add(key);
        foreach (string key in keys) start.EnvironmentVariables.Remove(key);
        start.EnvironmentVariables.Remove("ORACLE_UPDATE_HEALTH");
        start.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"] = "1";
        if (token != null) start.EnvironmentVariables["ORACLE_UPDATE_HEALTH"] = token + ":" + version;
        return Process.Start(start);
    }

    private static void DeleteIfPresent(string path)
    {
        try { File.Delete(path); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    private static int Apply(string token, long current, long requested, int owner)
    {
        string student = Path.Combine(Home, StudentName);
        string inbox = Path.Combine(Home, "Updates");
        if ((File.GetAttributes(inbox) & FileAttributes.ReparsePoint) != 0 ||
            (File.GetAttributes(student) & FileAttributes.ReparsePoint) != 0) return 2;
        string basePath = Path.Combine(inbox, token);
        string package = basePath + ".oraupdate";
        string status = basePath + ".status";
        string staged = basePath + ".pending";
        string backup = basePath + ".backup";
        string health = basePath + ".health";
        string failed = basePath + ".failed";
        bool restart = false;
        bool replaced = false;
        byte[] expected = null;
        try
        {
            using (var agent = Process.GetProcessById(owner))
            {
                if (!String.Equals(agent.MainModule.FileName, student, StringComparison.OrdinalIgnoreCase)) return 2;
                using (var source = OpenPackage(package))
                {
                    expected = CheckPackage(source, current, requested);
                    using (var target = new FileStream(staged, FileMode.CreateNew, FileAccess.Write))
                    {
                        source.CopyTo(target);
                        target.Flush(true);
                    }
                }
                Record(status, "ready");
                if (!agent.WaitForExit(45000)) throw new IOException("Student did not exit.");
                restart = true;
            }

            // The one-file launcher can keep its executable open briefly after its child exits.
            for (int retry = 0; ; retry++)
            {
                try { File.Replace(staged, student, backup); break; }
                catch (IOException) { if (retry == 24) throw; Thread.Sleep(500); }
            }
            replaced = true;
            Process launched;
            using (var installed = OpenPackage(student))
            {
                CheckContent(installed, expected);
                launched = StartStudent(student, token, requested);
            }
            using (var next = launched)
            {
                for (int retry = 0; retry < 150; retry++)
                {
                    if (File.Exists(health) && File.ReadAllText(health) == requested.ToString())
                    {
                        Record(status, "installed");
                        DeleteIfPresent(backup);
                        return 0;
                    }
                    if (next.WaitForExit(500)) break;
                }
                if (!next.HasExited)
                {
                    // The launched copy owns the program files. Leave the backup intact.
                    Record(status, "unconfirmed");
                    return 3;
                }
            }
            throw new IOException("Updated agent exited before confirming startup.");
        }
        catch (Exception)
        {
            if (replaced)
            {
                try { File.Replace(backup, student, failed); }
                catch (Exception) { Record(status, "recovery"); return 4; }
            }
            if (restart)
            {
                try { using (StartStudent(student, null, 0)) { } }
                catch (Exception) { Record(status, "recovery"); return 4; }
            }
            Record(status, "failed");
            return 1;
        }
        finally
        {
            DeleteIfPresent(staged);
            DeleteIfPresent(package);
            DeleteIfPresent(health);
            DeleteIfPresent(failed);
        }
    }
}
