Check("partial", Solution.Reserve(12, 5) == ("reserved", 7));
Check("exact", Solution.Reserve(7, 7) == ("reserved", 0));
Check("over", Solution.Reserve(2, 4) == ("short", 2));
Check("zero", Solution.Reserve(6, 0) == ("invalid", 6));
Check("negative", Solution.Reserve(1, -4) == ("invalid", 1));
