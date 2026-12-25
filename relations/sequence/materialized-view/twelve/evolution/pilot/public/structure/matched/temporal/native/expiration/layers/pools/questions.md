Read the stage 22 application and contract without executing or editing
them. Predict the effect of the proposed stage 23 requirement below.
Return only a JSON object with six arrays, no explanation.

Only equipment e has a catalog row. Its current type is Live. No primary
equipment. All loads A through E exist. No other rows. Times are integers.
Each row below lists key(s), start, exclusive end, name. The token ""
is an empty string and null is absent.

EquipmentName
e W 10 20 ""

UnitName
e 15 30 Unit

MarketName
W 5 25 West

Proposed EquipmentPool
e 0 null Old
e 10 30 Red
e 40 null ""
g 5 null Red
f 10 25 red

Assignments in order (load, equipment, market, time)
A e W 15
A e W 20
A g W 20
A f W 20
B e W 30
B e W 40
B g E 30
C e E 10
C g W 25
D e null null
D f W 12

"names" gives the 11 current assignment TypeName values in order.
"pools" gives the 11 proposed Pool values in order. Use strings or null.
"summaries" gives five arrays, one for each load A through E in order.
Each contains the ordered proposed pool groups as JSON arrays
[Pool, Assignments, Units, NamedTypes, Unnamed].

For each event below, independently, the rows above are the state AFTER
the event. All unspecified fields are unchanged. Give three arrays of
ten strings, each string containing distinct load letters in sorted order,
with no separators and "" for none.
"owners" gives the loads refreshed by the existing application. New pool
events have no current owners.
"refresh" gives the loads that must refresh after stage 23.
"changed" gives the loads whose stage 23 EquipmentPools summary actually
differs between the before and after states. Ignore other document fields.

1. Rename pool e at 10 from Blue to Red.
2. Shorten pool e at 10 from end 35 to end 30.
3. Delete a pool row e at 25 with end 27 and name Temp.
4. Rename pool f at 10 from Red to red.
5. Rename pool g at 5 from Blue to Red.
6. Rename UnitName e at 15 from West to Unit.
7. Rename EquipmentName e W at 10 from Unit to "".
8. Rename MarketName W at 5 from Port to West.
9. Rename the current catalog type of e from Unit to Live.
10. Move the open pool row now at e 40 from f 35, keeping its empty name.
