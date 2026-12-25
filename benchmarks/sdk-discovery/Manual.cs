// A behaviorally correct control without native transition adoption.
public static class Solution
{
    public static (string Result, int Remaining) Reserve(int available, int requested)
    {
        if (requested <= 0) return ("invalid", available);
        if (requested > available) return ("short", available);
        return ("reserved", available - requested);
    }
}
