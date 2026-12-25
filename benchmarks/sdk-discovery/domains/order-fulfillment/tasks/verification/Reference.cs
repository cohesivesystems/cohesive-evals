using Cohesive.Transitions.Assurance;

public static class Solution
{
    public static (string Result, int Remaining) TryPick(Stock before, int units)
    {
        var result = TransitionAssurance.Prepare(Domain.Operation).Execute(before, new(units), new("pick"));
        return (result.Outcome, result.State.Quantity);
    }
}
