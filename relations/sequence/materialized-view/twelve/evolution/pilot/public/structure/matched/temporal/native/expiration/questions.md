Read the existing Search.cs and contract without editing or executing code. Reason about the actual existing application and then predict the proposed change below. Return only a JSON object with four arrays. Each name is a JSON string or null. Each owner set is a single sorted concatenation of distinct load letters, "" for none.

Catalog e currently has type name Live. Equipment g does not exist. History entries (equipment,market,start,name,proposed expiry) are
e W 10 Old null
e W 20 New 30
e W 40 "" 50
e E 20 East 26
g W 20 Ghost 25
The current implementation has no expiry column. Assignment probes (owner,equipment,market,time), in order, are
A e W 19
B e W 20
C e W 29
D e W 30
E e W 39
F e W 40
G e W 50
H e E 26
I g W 25
J e W null
K e W 32
K e E 23
L g W 24
M e W 45
N e W 55
O e W 60
P e W 41
Q e W 9
All loads exist. No other assignments or primary equipment. For each independent event below the listed timeline is CURRENT after the event. Predict all owners rewritten in Load Search, including unchanged documents.
1. Rename e W start 20, same expiry 30 on both images.
2. e W start 20 changed expiry from 35 to 30.
3. e W start 20 changed expiry from null to 30.
4. Delete e W start 25 with expiry 28.
5. Move e E start 22 expiry 24 to e W start 20 expiry 30.
6. Rename e W start 40, same expiry 50.
7. Change the current catalog type name for e.
8. Insert g W start 20 expiry 25.
9. Rename e E start 20, same expiry 26.
10. Change a DispatchName used only by Route Search.

Use keys "names" (18 current assignment displays), "owners" (10 current owner sets, ignoring expiry), "future" (18 proposed displays), "refresh" (10 proposed owner sets). Use the same probe order throughout. No explanation.
