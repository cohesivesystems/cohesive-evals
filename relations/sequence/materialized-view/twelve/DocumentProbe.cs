using System.Buffers;
using System.Text.Json;

/// <summary>One sequential diagnostic worker per process. No page overlaps another write.</summary>
public static class DocumentProbe
{
    public static bool Utf8;
    public static long Bytes, Payload, Pages, Rows;
    static long start;
    static ArrayBufferWriter<byte>? buffer;
    static Utf8JsonWriter? writer;

    public static void Reset()
    {
        Bytes = Payload = Pages = Rows = 0;
    }

    public static void Begin()
    {
        LinuxPhases.Enter("json");
        start = GC.GetAllocatedBytesForCurrentThread();
    }

    public static void End(int rows)
    {
        Bytes += GC.GetAllocatedBytesForCurrentThread() - start;
        Pages++;
        Rows += rows;
        LinuxPhases.Enter("write");
    }

    // Take slices only of completed values. Earlier slices keep their old backing
    // arrays alive if the buffer grows. Reset only after the prior batch completed.
    public static ReadOnlyMemory<byte>?[] Encode<T>(string[] roots, Dictionary<string, T> bodies)
    {
        if (buffer == null || buffer.Capacity > 128 * 1024)
        {
            writer?.Dispose();
            buffer = new(32 * 1024);
            writer = new(buffer);
        }
        buffer.ResetWrittenCount();
        var values = new ReadOnlyMemory<byte>?[roots.Length];
        for (var i = 0; i < roots.Length; i++)
        {
            if (!bodies.TryGetValue(roots[i], out var body)) continue;
            var offset = buffer.WrittenCount;
            writer!.Reset(buffer);
            JsonSerializer.Serialize(writer, body);
            writer.Flush();
            var value = buffer.WrittenMemory[offset..];
            if (!value.Span.SequenceEqual("null"u8)) values[i] = value;
        }
        Payload += buffer.WrittenCount;
        return values;
    }

    public static object Result() => new { Bytes, Payload, Pages, Rows, Utf8 };
}
