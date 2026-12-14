Check("exact", Solution.TryPick(new(8), 8) == ("picked", 0));
Check("partial", Solution.TryPick(new(13), 4) == ("picked", 9));
Check("negative", Solution.TryPick(new(4), -1) == ("invalid", 4));
Check("zero", Solution.TryPick(new(4), 0) == ("invalid", 4));
Check("over", Solution.TryPick(new(4), 5) == ("short", 4));
