// Lector de la base SQL de Tango para Herramienta Sianco. SOLO LECTURA.
//
// Reemplaza al PowerShell que hacia las consultas: queda abierto, recibe una consulta SELECT por
// stdin y devuelve las filas en JSON por stdout. Asi no se paga el arranque de PowerShell ni su
// conversion a JSON fila por fila, que era lo lento.
//
// Protocolo (lineas UTF-8):
//   al arrancar   ###LISTO###                       conectado
//                 ###NOCONEXION###<detalle>         no pudo conectarse (y termina)
//   consulta      <SQL en una o mas lineas>
//                 ###FIN###
//   respuesta     ###OK###[{"COL":valor,...},...]    las filas
//                 ###ERR###<mensaje>                la consulta fallo (columna o tabla que no existe...)
//
// Las filas salen como las armaba el PowerShell: textos sin espacios a los costados, fechas
// aaaa-mm-dd, binarios y NULL como null, y los nombres de columna repetidos como los nombra
// DataTable (COL, COL1, COL2...). Solo acepta SELECT/WITH; la Herramienta ademas filtra antes.
//
// Se compila en GitHub Actions con el csc de .NET Framework (ver scripts/armar_paquete.ps1):
// C# 5, sin dependencias. Es /target:winexe: no tiene consola, nunca abre una ventana.
using System;
using System.Collections.Generic;
using System.Data;
using System.Data.SqlClient;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

[assembly: System.Reflection.AssemblyTitle("Herramienta Sianco - consultas")]
[assembly: System.Reflection.AssemblyProduct("Herramienta Sianco")]
[assembly: System.Reflection.AssemblyCompany("Sianco")]
[assembly: System.Reflection.AssemblyDescription("Lee la base de Tango (solo lectura) para Herramienta Sianco")]

static class ConsultasSql
{
    const string FIN = "###FIN###";

    static int Main(string[] args)
    {
        string servidor = "", instancia = "AXSQLEXPRESS", baseDatos = "SIANCO_SA";
        int espera = 180;
        for (int i = 0; i + 1 < args.Length; i += 2)
        {
            if (args[i] == "--servidor") servidor = args[i + 1];
            else if (args[i] == "--instancia") instancia = args[i + 1];
            else if (args[i] == "--base") baseDatos = args[i + 1];
            else if (args[i] == "--espera") int.TryParse(args[i + 1], out espera);
        }

        UTF8Encoding utf8 = new UTF8Encoding(false);
        StreamReader entrada = new StreamReader(Console.OpenStandardInput(), utf8);
        StreamWriter salida = new StreamWriter(Console.OpenStandardOutput(), utf8);
        salida.NewLine = "\n";

        string errores;
        string cadena = Conectar(servidor, instancia, baseDatos, out errores);
        if (cadena == null)
        {
            salida.WriteLine("###NOCONEXION###" + errores);
            salida.Flush();
            return 3;
        }
        salida.WriteLine("###LISTO###");
        salida.Flush();

        while (true)
        {
            StringBuilder sql = new StringBuilder();
            while (true)
            {
                string linea = entrada.ReadLine();
                if (linea == null) return 0;
                if (linea == FIN) break;
                sql.Append(linea).Append('\n');
            }
            string respuesta;
            try
            {
                respuesta = "###OK###" + Consultar(cadena, sql.ToString(), espera);
            }
            catch (Exception e)
            {
                respuesta = "###ERR###" + Mensaje(e, 0);
            }
            salida.WriteLine(respuesta);
            salida.Flush();
        }
    }

    // Mismo orden que el PowerShell de antes: el servidor configurado, memoria compartida, nombre del
    // equipo, localhost y el puerto TCP que figura en el registro para la instancia.
    static string Conectar(string servidor, string instancia, string baseDatos, out string errores)
    {
        List<string> candidatos = new List<string>();
        if (servidor.Length > 0) candidatos.Add(servidor);
        string equipo = Environment.MachineName;
        candidatos.Add("lpc:" + equipo + "\\" + instancia);
        candidatos.Add(equipo + "\\" + instancia);
        candidatos.Add("localhost\\" + instancia);
        string puerto = PuertoTcp(instancia);
        if (puerto != null) candidatos.Add("tcp:127.0.0.1," + puerto);

        List<string> fallas = new List<string>();
        foreach (string srv in candidatos)
        {
            string prueba = "Server=" + srv + ";Database=" + baseDatos +
                            ";Integrated Security=True;Connect Timeout=5;ApplicationIntent=ReadOnly;Application Name=Herramienta Sianco";
            try
            {
                using (SqlConnection cn = new SqlConnection(prueba)) { cn.Open(); }
                errores = "";
                return prueba;
            }
            catch (Exception e)
            {
                fallas.Add(srv + " -> " + Mensaje(e.InnerException ?? e, 160));
            }
        }
        errores = string.Join(" | ", fallas.ToArray());
        return null;
    }

    static string PuertoTcp(string instancia)
    {
        try
        {
            using (RegistryKey raiz = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Microsoft SQL Server"))
            {
                if (raiz == null) return null;
                foreach (string nombre in raiz.GetSubKeyNames())
                {
                    if (!nombre.StartsWith("MSSQL", StringComparison.OrdinalIgnoreCase) ||
                        !nombre.EndsWith("." + instancia, StringComparison.OrdinalIgnoreCase)) continue;
                    using (RegistryKey tcp = raiz.OpenSubKey(nombre + @"\MSSQLServer\SuperSocketNetLib\Tcp\IPAll"))
                    {
                        if (tcp == null) return null;
                        string p = Convert.ToString(tcp.GetValue("TcpPort"));
                        if (string.IsNullOrEmpty(p)) p = Convert.ToString(tcp.GetValue("TcpDynamicPorts"));
                        return string.IsNullOrEmpty(p) ? null : p.Trim();
                    }
                }
            }
        }
        catch (Exception) { }
        return null;
    }

    static readonly Regex SoloLectura = new Regex(@"^\s*(SELECT|WITH)\b", RegexOptions.IgnoreCase);

    static string Consultar(string cadena, string sql, int espera)
    {
        if (!SoloLectura.IsMatch(sql)) throw new InvalidOperationException("Solo se permiten consultas SELECT.");
        DataTable tabla = new DataTable();
        tabla.Locale = CultureInfo.InvariantCulture;
        using (SqlConnection cn = new SqlConnection(cadena))
        using (SqlCommand cmd = new SqlCommand(sql, cn))
        using (SqlDataAdapter adaptador = new SqlDataAdapter(cmd))
        {
            cmd.CommandTimeout = espera;
            adaptador.Fill(tabla);
        }
        return Json(tabla);
    }

    static string Json(DataTable tabla)
    {
        StringBuilder sb = new StringBuilder(64 + tabla.Rows.Count * 64);
        sb.Append('[');
        bool primeraFila = true;
        foreach (DataRow fila in tabla.Rows)
        {
            if (!primeraFila) sb.Append(',');
            primeraFila = false;
            sb.Append('{');
            bool primeraColumna = true;
            foreach (DataColumn col in tabla.Columns)
            {
                if (!primeraColumna) sb.Append(',');
                primeraColumna = false;
                Texto(sb, col.ColumnName);
                sb.Append(':');
                Valor(sb, fila[col]);
            }
            sb.Append('}');
        }
        sb.Append(']');
        return sb.ToString();
    }

    static void Valor(StringBuilder sb, object v)
    {
        if (v == null || v is DBNull || v is byte[]) { sb.Append("null"); return; }
        if (v is string) { Texto(sb, ((string)v).Trim()); return; }
        if (v is bool) { sb.Append((bool)v ? "true" : "false"); return; }
        if (v is DateTime) { Texto(sb, ((DateTime)v).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)); return; }
        if (v is DateTimeOffset) { Texto(sb, ((DateTimeOffset)v).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)); return; }
        if (v is decimal) { sb.Append(((decimal)v).ToString(CultureInfo.InvariantCulture)); return; }
        if (v is double || v is float)
        {
            double d = Convert.ToDouble(v, CultureInfo.InvariantCulture);
            if (double.IsNaN(d) || double.IsInfinity(d)) sb.Append("null");
            else sb.Append(d.ToString("R", CultureInfo.InvariantCulture));
            return;
        }
        if (v is int || v is long || v is short || v is byte || v is sbyte || v is uint || v is ulong || v is ushort)
        {
            sb.Append(Convert.ToString(v, CultureInfo.InvariantCulture));
            return;
        }
        Texto(sb, Convert.ToString(v, CultureInfo.InvariantCulture).Trim());
    }

    static void Texto(StringBuilder sb, string s)
    {
        sb.Append('"');
        foreach (char c in s)
        {
            switch (c)
            {
                case '"': sb.Append("\\\""); break;
                case '\\': sb.Append("\\\\"); break;
                case '\n': sb.Append("\\n"); break;
                case '\r': sb.Append("\\r"); break;
                case '\t': sb.Append("\\t"); break;
                default:
                    if (c < ' ' || c == (char)0x2028 || c == (char)0x2029) sb.Append("\\u").Append(((int)c).ToString("x4"));
                    else sb.Append(c);
                    break;
            }
        }
        sb.Append('"');
    }

    static string Mensaje(Exception e, int largo)
    {
        string m = Regex.Replace(e.Message ?? "", @"\s+", " ").Trim();
        if (largo > 0 && m.Length > largo) m = m.Substring(0, largo) + "...";
        return m;
    }
}
