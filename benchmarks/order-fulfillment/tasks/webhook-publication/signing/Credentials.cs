using System.Text.Json;

namespace Fulfillment.Application;

// Both .NET hosts read the operator's credential file once during startup.
static class Credentials
{
    public static void Bind(IConfiguration config, Subscriber[] subscribers, Action<Subscriber, string, byte[]> bind)
    {
        if (config["WEBHOOK_SIGNING_FILE"] is not { } file) return;
        using var keys = JsonDocument.Parse(File.ReadAllBytes(file));
        foreach (var subscriber in subscribers)
        {
            var credential = keys.RootElement.GetProperty(subscriber.Id);
            var keyId = credential.GetProperty("keyId").GetString()
                ?? throw new InvalidOperationException("Missing signing key ID.");
            bind(subscriber, keyId, credential.GetProperty("secret").GetBytesFromBase64());
        }
    }
}
