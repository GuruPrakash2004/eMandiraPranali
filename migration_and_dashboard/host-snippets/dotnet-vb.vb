' Build a one-time sign-in link to the migration/dashboard module (VB.NET, .NET Framework 4.6+, e.g. WebForms).
'   Response.Redirect(ModuleLink.Make(CStr(Session("UserID")), CStr(Session("UserName")), {"ADMIN"}, "/transfer"))
' Put the contents of secrets/link-secret in Web.config <appSettings> as MdLinkSecret (Web.config is never served).
Imports System.Collections.Generic
Imports System.Security.Cryptography
Imports System.Text
Imports System.Web.Script.Serialization

Public NotInheritable Class ModuleLink
    Private Const BasePath As String = "/analytics"      ' base_path in config/settings.toml

    Private Shared Function B64(ByVal data As Byte()) As String
        Return Convert.ToBase64String(data).TrimEnd("="c).Replace("+"c, "-"c).Replace("/"c, "_"c)
    End Function

    Public Shared Function Make(ByVal userId As String, ByVal name As String, ByVal roles As String(),
                                Optional ByVal page As String = "/",
                                Optional ByVal theme As Dictionary(Of String, String) = Nothing) As String
        Dim secret = Encoding.ASCII.GetBytes(Configuration.ConfigurationManager.AppSettings("MdLinkSecret"))
        Dim jti(15) As Byte
        Using rng = RandomNumberGenerator.Create()
            rng.GetBytes(jti)
        End Using
        Dim payload As New Dictionary(Of String, Object) From {
            {"sub", userId}, {"name", name}, {"roles", roles},
            {"exp", DateTimeOffset.UtcNow.ToUnixTimeSeconds() + 120},
            {"jti", BitConverter.ToString(jti).Replace("-", "")}}
        If theme IsNot Nothing Then payload("theme") = theme
        Dim head = B64(Encoding.UTF8.GetBytes("{""alg"":""HS256"",""typ"":""JWT""}"))
        Dim body = B64(Encoding.UTF8.GetBytes(New JavaScriptSerializer().Serialize(payload)))
        Dim sig As String
        Using h As New HMACSHA256(secret)
            sig = B64(h.ComputeHash(Encoding.ASCII.GetBytes(head & "." & body)))
        End Using
        Return BasePath & "/auth?t=" & head & "." & body & "." & sig & "&next=" & Uri.EscapeDataString(BasePath & page)
    End Function
End Class
