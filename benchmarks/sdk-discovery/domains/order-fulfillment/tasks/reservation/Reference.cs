using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Assurance;
using Cohesive.Transitions.IR;

public static class Solution
{
    public sealed record Stock(int Available);
    public sealed record Request(int Units);

    public static (string Result, int Remaining) Reserve(int available, int requested)
    {
        var model = TransitionAuthoring.Create<Stock, Request, string>(
            ObjectEntityDefinition.For<Stock>(new("stock")).Shape, new("reserve"), new("1"), t => t
                .Requires(new("positive"), (s, r) => r.Units > 0, (s, r) => "invalid")
                .Requires(new("enough"), (s, r) => r.Units <= s.Available, (s, r) => "short")
                .Set(new("take"), s => s.Available, (s, r) => s.Available - r.Units)
                .Return(new("ok"), TransitionOutcomeDisposition.Applied, "reserved"));
        var result = TransitionAssurance.Prepare(model).Execute(new(available), new(requested), new("attempt"));
        return (result.Outcome, result.State.Available);
    }
}
