using System.Diagnostics.Tracing;
using System.Runtime.CompilerServices;

// Grader instrumentation only. The disconnected host can still attempt loopback calls.
internal sealed class HttpWitness : EventListener
{
    [ModuleInitializer]
    internal static void Start() => _ = new HttpWitness();

    protected override void OnEventSourceCreated(EventSource source)
    {
        if (source.Name == "System.Net.Http")
            EnableEvents(source, EventLevel.Informational);
    }

    protected override void OnEventWritten(EventWrittenEventArgs e)
    {
        if (e.EventName == "RequestStart") File.WriteAllText("/tmp/preview-http", "called");
    }
}
