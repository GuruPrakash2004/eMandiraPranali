// Build a one-time sign-in link to the migration/dashboard module (C#, .NET 6+).
//   return Redirect(ModuleLink.Make(user.Id, user.Name, new[] { "ADMIN" }, "/transfer"));
using System;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

public static class ModuleLink
{
    const string BasePath = "/analytics";   // base_path in config/settings.toml

    static string B64(byte[] data) => Convert.ToBase64String(data).TrimEnd('=').Replace('+', '-').Replace('/', '_');

    public static string Make(string userId, string name, string[] roles, string page = "/", Dictionary<string, string>? theme = null)
    {
        // the contents of secrets/link-secret, from the host's server-side settings
        var secret = Encoding.ASCII.GetBytes(Environment.GetEnvironmentVariable("MD_LINK_SECRET")!);
        var payload = new Dictionary<string, object>
        {
            ["sub"] = userId, ["name"] = name, ["roles"] = roles,
            ["exp"] = DateTimeOffset.UtcNow.ToUnixTimeSeconds() + 120,
            ["jti"] = Convert.ToHexString(RandomNumberGenerator.GetBytes(16)),
        };
        if (theme != null) payload["theme"] = theme;
        var head = B64(Encoding.UTF8.GetBytes("{\"alg\":\"HS256\",\"typ\":\"JWT\"}"));
        var body = B64(JsonSerializer.SerializeToUtf8Bytes(payload));
        using var h = new HMACSHA256(secret);
        var sig = B64(h.ComputeHash(Encoding.ASCII.GetBytes(head + "." + body)));
        return BasePath + "/auth?t=" + head + "." + body + "." + sig + "&next=" + Uri.EscapeDataString(BasePath + page);
    }
}
