using System.Text.Json;
using System.Text.Json.Serialization;

namespace LoadSearch.Application;

static partial class Bridge
{
    // The reference DTO uses [] for an empty collection. Its record equality
    // compares collection references, so preserve the shared empty array.
    static Bridge() => Options.Converters.Add(new StopArrays());

    sealed class StopArrays : JsonConverter<IReadOnlyList<LoadSearchStop>>
    {
        public override IReadOnlyList<LoadSearchStop> Read(
            ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options)
        {
            var rows = JsonSerializer.Deserialize<LoadSearchStop[]>(ref reader, options)
                ?? throw new JsonException("Expected an array.");
            return rows.Length == 0 ? Array.Empty<LoadSearchStop>() : rows;
        }

        public override void Write(
            Utf8JsonWriter writer, IReadOnlyList<LoadSearchStop> value, JsonSerializerOptions options) =>
            JsonSerializer.Serialize(writer, value.ToArray(), options);
    }
}
