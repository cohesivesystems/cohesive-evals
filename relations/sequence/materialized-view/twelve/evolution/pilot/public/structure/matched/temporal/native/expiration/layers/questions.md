Read the existing Search.cs and Contract.cs without executing or editing. Return only JSON with four arrays. "names" and "future" are current and proposed assignment names in probe order (strings or null). "owners" and "refresh" are current and proposed owner sets for the events in order, each a sorted string of distinct load letters, "" for none. New history events have no current owners.

Only equipment e exists with current type Live. No primary units. Entries are key, start, exclusive end, name.
Existing EquipmentName
e W 10 20 Pair
e W 40 null ""
Proposed UnitName
e 5 null Early
e 15 25 Unit
e 35 38 Late
g 8 12 Ghost
Proposed MarketName
W 5 30 West
W 45 null Again
E 10 null East

Assignment probes (owner, equipment, market, time)
A e W 9
B e W 15
C e W 20
D e W 25
E e W 30
F e W 35
G e W 38
H e W 45
I g W 10
J g W 12
K e E 27
L e null 23
M e W null
N g E 23
O g W 31
P e W 24
P e E 26
Q g null 11

All loads exist. For each independent event the timelines above are current after the change.
1. Rename EquipmentName e W at 10, keeping end 20.
2. Rename UnitName e at 15, keeping end 25.
3. Shorten UnitName e at 15 from end 31 to 25.
4. Delete UnitName e at 22 with end 24.
5. Rename MarketName W at 5, keeping end 30.
6. Insert MarketName W at 5 with end 30.
7. Move MarketName E at 12 with end 15 to W at 45 with open end.
8. Change current catalog type for e.
9. Rename UnitName g at 8, keeping end 12.
10. Rename EquipmentName e W at 40 with open end.
