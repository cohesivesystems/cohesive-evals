using System.Collections.Immutable;
using System.Linq.Expressions;
using Cohesive.Model;

/// <summary>Test-only selector for two guard implementations on the same typed plan.</summary>
public static class FanoutProbe
{
    /// <summary>Zero keeps all original field delegates. One runs the compiled row predicate.</summary>
    public static int Trial;
    static int comparisons, accepted;

    /// <summary>Require the preflight before starting the operation clock.</summary>
    public static void Reset()
    {
        if (comparisons == 0) throw new InvalidOperationException("Missing guard preflight");
    }

    /// <summary>Keep the preflight verdict in the archive.</summary>
    public static object Report() => new { comparisons, accepted };

    // The factory already proved single cardinality and an exact scalar type match.
    // Only bypass the general predicate for known successes. It still decides every other case.
    internal static Expression Check(ParameterExpression row, int index, ScalarTypeKind kind,
        bool unconstrained, Func<ObservationValue[], bool> original)
    {
        var general = Expression.Invoke(Expression.Constant(original), row);
        if (!unconstrained) return general;
        var value = Expression.ArrayAccess(row, Expression.Constant(index));
        var tag = Expression.Property(value, nameof(ObservationValue.Kind));
        Expression ordinary = kind == ScalarTypeKind.String
            ? Expression.Equal(tag, Expression.Constant(ObservationValueKind.String))
            : Expression.Constant(false);
        if (kind == ScalarTypeKind.Int32)
        {
            var number = Expression.Variable(typeof(int));
            ordinary = Expression.Block([number], Expression.AndAlso(
                Expression.Equal(tag, Expression.Constant(ObservationValueKind.Int64)),
                Expression.Call(value, nameof(ObservationValue.TryGetInt32), Type.EmptyTypes, number)));
        }
        return Expression.OrElse(ordinary, general);
    }

    internal static void Verify(ShapeGraph graph)
    {
        if (comparisons != 0) return;
        ObservationValue[] cases = [
            ObservationValue.Undefined, ObservationValue.Null, ObservationValue.FromBool(true),
            ObservationValue.FromString(""), ObservationValue.FromString("x"), ObservationValue.FromString("abc"),
            ObservationValue.FromString("42"), ObservationValue.FromDateOnly(new DateOnly(2026, 1, 1)),
            ObservationValue.FromDateTimeOffset(DateTimeOffset.UnixEpoch), ObservationValue.FromTimeSpan(TimeSpan.Zero),
            ObservationValue.FromTimeOnly(TimeOnly.MinValue), ObservationValue.FromInt64(int.MinValue),
            ObservationValue.FromInt64(int.MaxValue), ObservationValue.FromInt64((long)int.MinValue - 1),
            ObservationValue.FromInt64((long)int.MaxValue + 1), ObservationValue.FromInt64(1),
            ObservationValue.FromInt64(-1), ObservationValue.FromDouble(2), ObservationValue.FromDouble(2.5),
            ObservationValue.FromDecimal(2m), ObservationValue.FromDecimal(2.5m), ObservationValue.FromDouble(double.NaN),
            ObservationValue.FromDouble(double.PositiveInfinity), ObservationValue.FromDouble(double.NegativeInfinity),
            ObservationValue.FromArray([]), ObservationValue.FromBytes(new byte[] { 1 })
        ];
        foreach (var kind in new[] { ScalarTypeKind.String, ScalarTypeKind.Int32 })
        foreach (var presence in new[] { FieldPresence.Required, FieldPresence.Optional })
        foreach (var nullable in new[] { FieldNullability.Nullable, FieldNullability.NonNullable })
        foreach (var constrained in new[] { false, true })
        {
            ImmutableArray<ShapeConstraint> limits = !constrained ? [] :
                kind == ScalarTypeKind.String ? [new MinLengthConstraint(2)] : [new RangeConstraint(0, 2)];
            var field = new FieldDefinition(new FieldName("Value"), new ScalarTypeRef(kind),
                presence: presence, nullability: nullable, constraints: limits);
            var item = new StructuralField(field.Name, field.Type, presence: presence,
                nullability: nullable, constraints: limits);
            Compare(row => ObservationValidator.ValidateProjectedField(row[1], field, graph));
            Compare(row => ObservationValidator.ValidateProjectedField(row[1], item, graph));

            void Compare(Func<ObservationValue[], bool> original)
            {
                var input = Expression.Parameter(typeof(ObservationValue[]));
                var compiled = Expression.Lambda<Func<ObservationValue[], bool>>(
                    Check(input, 1, kind, limits.IsEmpty, original), input).Compile();
                foreach (var value in cases)
                {
                    ObservationValue[] row = [ObservationValue.Null, value];
                    bool expected = original(row);
                    if (compiled(row) != expected)
                        throw new InvalidOperationException($"Guard mismatch for {kind}, {presence}, {nullable}, {value.Kind}");
                    if (expected) accepted++;
                    comparisons++;
                }
            }
        }
    }
}
