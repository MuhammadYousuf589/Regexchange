# ASCII full-match dialect v1 — APPROVED 2026-11-14 normative contract (docs/APPROVAL.md)
Alphabet ASCII 0..127. Literal pattern characters printable ASCII 32..126; controls escaped.
Inputs may contain all ASCII but no Unicode. Case-sensitive whole-string match, no flags.
Whitespace in patterns is literal. Empty pattern/group/alternative denotes epsilon.

Grammar:
pattern := alternation
alternation := concatenation ("|" concatenation)*
concatenation := repetition*
repetition := atom quantifier?
atom := literal | escape | "." | class | "(" alternation ")"
quantifier := "*" | "+" | "?" | "{m}" | "{m,n}" | "{m,}"
Precedence: quantifier > concatenation > alternation.
m,n ASCII decimal integers 0..100, m<=n. Unbounded form m<=100.
Repeated quantifiers including lazy/possessive suffixes rejected, e.g. a*?, a++.
Metacharacters .[](){}*+?|^$ and backslash require escaping to denote literal text.
^/$ anchors and unknown escapes rejected; grouping captures nothing.

Escapes: backslash followed by a metacharacter or "-" quotes it; also \n \r \t \xHH,
\d=[0-9], \w=[A-Za-z0-9_], \s=ASCII space/tab/LF/CR/formfeed/vertical-tab.
\D \W \S complement respective sets within ASCII. Reject \b, numeric backreferences
and every unknown escape. Dot means all ASCII except LF.
Classes [abc], [a-z], [^a-z]; ^ only negates immediately after opening bracket.
Inside class ordinary metacharacters are literals except [ ] - and backslash; literal
brackets/hyphen require escaping. Unescaped hyphen is a range separator only.
Single-character ascending endpoints required; [\d-a] invalid. [] and [^] invalid.
Class escapes support character sets, but not as range endpoints.
No class intersection operator: [a&&b] contains a, &, b.

## Analysis semantics
Compile each side independently. Missing DFA transitions enter rejecting sink.
Canonical alphabet order 0..127. BFS tests initial acceptance before expansion.
Added witness: new-minus-old. Removed: old-minus-new. "" is a real witness; null is not.
Exhaust reachable product to prove no witness. Once both witnesses found, changed is proved.
If either necessary direction unresolved, top-level relation/equivalence/inclusion null and
status INCONCLUSIVE. Verified partial witness may be retained with completeness flags.
Minimization cannot alter language; source metadata kept separate from minimized states.

## Hard initial budgets
256 pattern characters/side; AST depth 32; repeat bound 100; NFA 5000 states/side;
DFA 2000 states/side; product 100000 pairs; algorithm deadline 2 seconds;
hard web worker timeout 5 seconds; concurrent workers 1; HTTP body 32 KiB before JSON;
trace input 4096 characters; case import/export <=100 cases and <=4096 chars/case;
diagram <=150 states and <=1000 edges.
Check budgets DURING allocation/expansion. Diagram limit only omits graph with explanation;
algorithm limit changes verdict to inconclusive. No request may raise defaults in v0.1.
These are operational guardrails, not a formal memory safety or performance proof.

Examples:
a|b and [ab] equivalent.
a* -> a+ removes "".
a -> b changes both ways.
Reject (?=a), (a)\1, (?i)a, ^a$, non-ASCII literal, descending range, malformed bound.
