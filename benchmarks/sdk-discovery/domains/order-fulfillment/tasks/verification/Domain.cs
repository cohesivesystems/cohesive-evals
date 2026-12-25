using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.IR;

public sealed record Stock(int Quantity);
public sealed record Pick(int Units);

public static class Domain
{
    public static Transition<Stock, Pick, string> Operation { get; } =
        TransitionAuthoring.Create<Stock, Pick, string>(ObjectEntityDefinition.For<Stock>(new("stock")).Shape,
            new("pick"), new("1"), t => t
                .Requires(new("positive"), (s, r) => r.Units > 0, (s, r) => "invalid")
                .Requires(new("enough"), (s, r) => r.Units <= s.Quantity, (s, r) => "short")
                .Set(new("take"), s => s.Quantity, (s, r) => s.Quantity - r.Units)
                .Return(new("ok"), TransitionOutcomeDisposition.Applied, "picked"));
}
