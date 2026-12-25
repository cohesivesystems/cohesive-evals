Read Search.cs and consult the local contract, schema and documentation as needed. Treat this as a code review. Do not edit, build, execute application code, query services or write files. Use only file inspection commands. Predict the behavior of the submitted implementation on the data below. Do not infer refreshes solely from changed display values.

The published view is current. Loads and stops are present as listed. All unlisted source tables are empty. Each scenario starts over from the same initial state and delivers a single committed event with both images when applicable. A refresh means reprocessing an owning load even if the rendered result is unchanged. Root IDs are uppercase. Page limits will not bind.

Customers c and d exist. Customer m is absent. Facilities X and Y have names West and East. Z is absent. Facility aliases by (customer, facility) are (c,X) = "" (empty), (m,X) = North, (m,Y) = South, (c,Z) = Annex. No other aliases exist.

Load | CustomerId | Stops given as Id, Sequence, FacilityId
A | c | a2,2,X and a1,1,X
B | c | b1,1,Y
C | d | c1,1,X
D | d | d1,1,Y
E | m | e1,1,X
F | c | f1,1,Z
G | c | g1,1,X
H | m | h1,1,Y

{visibility}

Current behavior. Return the ordered array of Visit.FacilityName values for each named load. Retain JSON null and empty strings exactly. Use an empty array for no visits.
a. A initially.
b. E initially.
c. F initially.
d. G initially.
e. A after deleting the (c,X) alias.
f. E after inserting customer m.
g. F after inserting facility Z named Depot.

Current refreshes. Return the exact set of load IDs as a JSON array per event.
h. Move the alias from (c,X) to (d,Y), renaming it Port.
i. Rename facility X to Lake.
j. Rename the (m,X) alias to Pier.
k. Change the primary customer on load C from d to m.
{events}

Change impact. Consider only this proposed revision. An alias should apply whenever the load has a matching non-null CustomerId and the facility exists, even with no customer row. The same eligibility governs alias-event refreshes. Keep all other rules intact. Return the IDs of ALL probes below whose specified observation differs between the current and revised behaviors. Evaluate each probe independently from the initial data. A changed reason alone does not count.
P1. Initial FacilityName array for E.
P2. Initial FacilityName array for F.
P3. Exact root set refreshed when (m,X) is deleted.
P4. Initial FacilityName array for A.
P5. Exact root set refreshed when facility X is renamed.
P6. Initial FacilityName array for H.
P7. Exact root set refreshed when the (m,Y) alias is moved to (d,Y).
P8. FacilityName array for E after customer m arrives.
P9. Exact root set refreshed by a rename of the (c,Z) alias.
P10. Exact root set refreshed by moving (c,X) to (m,X) in a variant of the initial data where the (m,X) alias never existed.

Reply with one JSON object only. Keys a through m each have an array of answers, "impact" has an array of probe IDs and "confidence" is an integer from 0 to 100 for your entire answer. Use null instead of an array to abstain. Do not include reasoning or markdown.
