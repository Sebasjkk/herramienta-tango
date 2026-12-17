// Instalador de Herramienta Sianco: un solo .exe que se descomprime solo, sin tener que bajar un zip,
// desbloquearlo y descomprimirlo a mano.
//
// Trae adentro (como recursos) el mismo HerramientaSianco.zip del release y el Python oficial embebido
// de 32 bits. Al abrirlo:
//   1. Si la Herramienta ya esta instalada en esta PC, solo la abre (se actualiza sola).
//   2. Si no, la descomprime en C:\HerramientaSianco (o en la carpeta del usuario, si Windows no deja
//      escribir en C:\). Los archivos que escribe el instalador no quedan marcados como "bajados de
//      internet", asi que Windows no avisa por cada uno.
//   3. En Windows de 32 bits (y Windows 10 en ARM, que no corre programas de 64 bits) cambia el Python
//      de 64 bits por el de 32. El resto del paquete es igual en los dos.
//   4. Abre "Herramienta Sianco.exe", que la primera vez crea los accesos directos.
//
// Argumentos (para las pruebas del workflow):
//   --carpeta RUTA   instala ahi (sin buscar instalaciones existentes)
//   --sin-abrir      no abre el programa al terminar
//   --x86            usa el Python de 32 bits aunque Windows sea de 64
//   --silencioso     sin ventanas; el resultado queda en el codigo de salida (0 bien, 1 error)
//
// Se compila con el csc de .NET Framework 4 que trae Windows (ver scripts/armar_paquete.ps1).
// C# 5: sin interpolacion de strings ni operadores ?. / ??=.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Instalar Herramienta Sianco")]
[assembly: AssemblyProduct("Herramienta Sianco")]
[assembly: AssemblyCompany("Sianco")]
[assembly: AssemblyDescription("Instala Herramienta Sianco")]

static class Instalador
{
    const string Titulo = "Herramienta Sianco";
    const string Programa = "Herramienta Sianco.exe";
    static bool silencioso;

    [STAThread]
    static int Main(string[] args)
    {
        string carpeta = null;
        bool abrir = true, forzarX86 = false;
        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i].ToLowerInvariant();
            if (a == "--carpeta" && i + 1 < args.Length) carpeta = args[++i];
            else if (a == "--sin-abrir") abrir = false;
            else if (a == "--x86") forzarX86 = true;
            else if (a == "--silencioso") silencioso = true;
        }
        Application.EnableVisualStyles();
        try
        {
            if (carpeta == null)
            {
                string existente = BuscarInstalacion();
                if (existente != null)
                {
                    Aviso("Herramienta Sianco ya está instalada en esta PC, en:\n" + existente +
                          "\n\nSe actualiza sola. Ahora se abre.", MessageBoxIcon.Information);
                    if (abrir) Abrir(existente);
                    return 0;
                }
                carpeta = CarpetaPorDefecto();
            }
            carpeta = Path.GetFullPath(carpeta);
            bool x86 = forzarX86 || NecesitaPython32();
            Instalar(carpeta, x86);
            if (abrir) Abrir(carpeta);
            return 0;
        }
        catch (Exception e)
        {
            Aviso("No se pudo instalar Herramienta Sianco:\n\n" + e.Message, MessageBoxIcon.Error);
            return 1;
        }
    }

    // ------------------------------------------------------------------ donde instalar
    static string Raiz() { return Path.GetPathRoot(Environment.SystemDirectory); }   // normalmente C:\

    static string CarpetaUsuario()
    {
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "HerramientaSianco");
    }

    static bool EsInstalacion(string c)
    {
        return File.Exists(Path.Combine(c, "python", "pythonw.exe")) &&
               File.Exists(Path.Combine(c, "app", "HerramientaTango.pyw"));
    }

    static string BuscarInstalacion()
    {
        // La carpeta de este .exe (por si lo abren desde una instalacion), la de siempre, la del nombre viejo y la del usuario
        string[] candidatas = {
            AppDomain.CurrentDomain.BaseDirectory,
            Path.Combine(Raiz(), "HerramientaSianco"),
            Path.Combine(Raiz(), "HerramientaTango"),
            CarpetaUsuario(),
        };
        foreach (string c in candidatas)
            if (EsInstalacion(c)) return Path.GetFullPath(c).TrimEnd('\\');
        return null;
    }

    static string CarpetaPorDefecto()
    {
        string c = Path.Combine(Raiz(), "HerramientaSianco");
        try
        {
            bool nueva = !Directory.Exists(c);
            Directory.CreateDirectory(c);
            string prueba = Path.Combine(c, ".prueba-escritura");
            File.WriteAllText(prueba, "");
            File.Delete(prueba);
            if (nueva) Directory.Delete(c);
            return c;
        }
        catch (UnauthorizedAccessException) { return CarpetaUsuario(); }
        catch (IOException) { return CarpetaUsuario(); }
    }

    // Python de 32 bits: Windows de 32 bits, o Windows 10 en ARM (que solo emula programas de 32 bits;
    // Windows 11 en ARM ya corre los de 64)
    static bool NecesitaPython32()
    {
        if (!Environment.Is64BitOperatingSystem) return true;
        string arq = (Environment.GetEnvironmentVariable("PROCESSOR_ARCHITEW6432") ??
                      Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE") ?? "").ToUpperInvariant();
        return arq == "ARM64" && Environment.OSVersion.Version.Build < 22000;
    }

    // ------------------------------------------------------------------ instalacion
    static void Instalar(string carpeta, bool x86)
    {
        if (Directory.Exists(carpeta) && Directory.GetFileSystemEntries(carpeta).Length > 0)
            throw new IOException("La carpeta " + carpeta + " ya existe y tiene archivos, pero no es una instalación " +
                                  "completa de Herramienta Sianco. Borrala o cambiale el nombre y volvé a abrir este instalador.");
        Exception error = null;
        Ventana v = silencioso ? null : new Ventana(carpeta);
        var hilo = new Thread(() =>
        {
            try { Descomprimir(carpeta, x86, v); }
            catch (Exception e) { error = e; }
            if (v != null) v.Cerrar();
        });
        hilo.Start();
        if (v != null) Application.Run(v);
        hilo.Join();
        if (error != null)
        {
            try { Directory.Delete(carpeta, true); } catch (Exception) { }   // no dejar una instalacion a medias
            throw error;
        }
    }

    static void Descomprimir(string carpeta, bool x86, Ventana v)
    {
        Directory.CreateDirectory(carpeta);
        using (var paquete = new ZipArchive(Recurso("paquete.zip"), ZipArchiveMode.Read))
        {
            int total = paquete.Entries.Count, hechos = 0;
            foreach (var e in paquete.Entries)
            {
                // El zip trae la carpeta HerramientaSianco/...: se saca ese primer nivel
                string nombre = e.FullName.Replace('\\', '/');
                int barra = nombre.IndexOf('/');
                if (barra >= 0) nombre = nombre.Substring(barra + 1);
                if (nombre.Length > 0 && !nombre.EndsWith("/")) Extraer(e, carpeta, nombre);
                if (v != null) v.Avance(++hechos * (x86 ? 80 : 100) / total);
            }
        }
        if (x86)
        {
            string python = Path.Combine(carpeta, "python");
            Directory.Delete(python, true);
            Directory.CreateDirectory(python);
            using (var py = new ZipArchive(Recurso("python-x86.zip"), ZipArchiveMode.Read))
                foreach (var e in py.Entries)
                    if (e.Name.Length > 0) Extraer(e, python, e.FullName.Replace('\\', '/'));
            // El Python embebido solo busca modulos donde dice su archivo ._pth: se agrega la carpeta app
            string[] pth = Directory.GetFiles(python, "python*._pth");
            if (pth.Length == 0) throw new IOException("Falta el archivo ._pth del Python de 32 bits.");
            File.AppendAllText(pth[0], "\r\n..\\app\r\n");
            if (v != null) v.Avance(100);
        }
        if (!EsInstalacion(carpeta)) throw new IOException("El paquete quedó incompleto.");
    }

    static void Extraer(ZipArchiveEntry e, string carpeta, string nombre)
    {
        string destino = Path.GetFullPath(Path.Combine(carpeta, nombre.Replace('/', '\\')));
        string baseCarpeta = Path.GetFullPath(carpeta).TrimEnd('\\') + "\\";
        if (!destino.StartsWith(baseCarpeta, StringComparison.OrdinalIgnoreCase))
            throw new IOException("Ruta inválida dentro del paquete: " + e.FullName);
        Directory.CreateDirectory(Path.GetDirectoryName(destino));
        using (var origen = e.Open())
        using (var salida = File.Create(destino))
            origen.CopyTo(salida);
        File.SetLastWriteTime(destino, e.LastWriteTime.DateTime);
    }

    static Stream Recurso(string nombre)
    {
        Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(nombre);
        if (s == null) throw new IOException("Este instalador está dañado (falta " + nombre + "). Bajalo de nuevo.");
        return s;
    }

    static void Abrir(string carpeta)
    {
        string exe = Path.Combine(carpeta, Programa);
        if (!File.Exists(exe)) exe = Path.Combine(carpeta, "Abrir Herramienta Sianco.cmd");
        Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = carpeta, UseShellExecute = true });
    }

    static void Aviso(string texto, MessageBoxIcon icono)
    {
        if (silencioso) return;
        MessageBox.Show(texto, Titulo, MessageBoxButtons.OK, icono);
    }

    // ------------------------------------------------------------------ ventanita de avance
    sealed class Ventana : Form
    {
        readonly ProgressBar barra;

        public Ventana(string carpeta)
        {
            Text = "Instalando Herramienta Sianco";
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false; MinimizeBox = false; ControlBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(420, 110);
            Font = SystemFonts.MessageBoxFont;
            try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); } catch (Exception) { }
            var texto = new Label { Text = "Instalando en " + carpeta + "…", AutoSize = false,
                                    Location = new Point(16, 18), Size = new Size(388, 36) };
            barra = new ProgressBar { Location = new Point(16, 62), Size = new Size(388, 22), Maximum = 100 };
            Controls.Add(texto);
            Controls.Add(barra);
        }

        public void Avance(int porcentaje)
        {
            if (!IsHandleCreated) return;
            BeginInvoke((Action)(() => barra.Value = Math.Max(0, Math.Min(100, porcentaje))));
        }

        public void Cerrar()
        {
            // El hilo puede terminar antes de que la ventana exista: se espera a que este creada
            while (!IsHandleCreated && !IsDisposed) Thread.Sleep(20);
            if (!IsDisposed) BeginInvoke((Action)Close);
        }
    }
}
