# Wiring the retrieval tool into the research node: a measured regression

Committed before the wiring as `evals/agent_eval_before_search_rules.json`, measured after on
the same four cases, the same model and the same machine.

## What changed

`search_rules` (BM25 over the clause corpus) was added to the research node's tool list, and
the prompt asked the model to search first and then look up the rule:

```
Call search_rules with the case question to retrieve the clause that answers it,
then call lookup_rule with the rail. Both in this turn if you can.
```

Nothing else changed: the same six tools everywhere else, the same graph, the same guard.

## Result

Graph cases: 4 of 4 before, 1 of 4 after. Tool cases, reply cases, model reply cases and the
held-out reply set are unchanged (5/5, 4/4, 4/4, 5/6 in both runs), so the regression is the
wiring and not the machine.

| Case | Before | After |
| --- | --- | --- |
| graph-transfer | 84.6 s, lookup_rule, compute_compensation, 2/2 citations, pass | 88.8 s, search_rules, compute_compensation, 0/1 citations, fail |
| graph-merchant | 70.6 s, lookup_rule, compute_compensation, 1/1 citations, pass | 67.3 s, search_rules, compute_compensation, 0/0 citations, fail |
| graph-not-late | 74.7 s, lookup_rule, compute_compensation, 2/2 citations, pass | 60.5 s, search_rules, compute_compensation, 0/0 citations, fail |
| graph-one-day-late | 81.3 s, lookup_rule, compute_compensation, 2/2 citations, pass | 86.2 s, search_rules, compute_compensation, 2/2 citations, fail |

## What actually happened

Given two retrieval-shaped tools, the model called the reading tool and skipped the deciding
one. Every after-run trace is `search_rules` followed by `compute_compensation`, with
`lookup_rule` never called, so no rule id and no annex row reached the draft. Two cases then
claimed nothing ("the bank has not yet acknowledged the issue"), and one invented citations
to fill the gap - "Annex Row: 1, Rule ID: 456" - which the citation guard caught.

No citation was gained anywhere: the drafts that passed before already resolved every
citation they made, because `lookup_rule` returns the rule id and annex row. What the wiring
cost was not a tool call but the tool that decides the case.

## The conclusion this supports

The division of labour that holds elsewhere in this project holds here too, in the opposite
direction from where it was tried. When the model may choose between reading and deciding, it
prefers reading, and the decision is what the case needs. Retrieval therefore belongs in code:
call the retriever deterministically and hand the clause text to the model as evidence, rather
than adding a retriever to the list the model picks from. That variant has not been run, so it
is stated as the next experiment and not as a claim.

## The change, for the record

```diff
diff --git a/wapsi/agent/graph.py b/wapsi/agent/graph.py
index f29dbd5..d16abdc 100644
--- a/wapsi/agent/graph.py
+++ b/wapsi/agent/graph.py
@@ -14,6 +14,7 @@ from typing import Any, TypedDict
 from langgraph.graph import END, START, StateGraph
 
 from wapsi.agent import guard
+from wapsi.agent.retrieval_tool import search_rules
 from wapsi.agent.tools import TOOLS
 
 SYSTEM = (
@@ -106,6 +107,14 @@ def build_graph(model, tools=None, max_attempts: int = 2):
     """Compile the case graph around a LangChain chat model."""
     tools = tools or TOOLS
     by_name = {tool.name: tool for tool in tools}
+    # The research node is the one place a clause has to be read, not just
+    # identified: lookup_rule says which rule and which annex row, and
+    # search_rules returns the text of the clause behind it. Everything else
+    # keeps the six-tool list, so the retrieval tool cannot leak into a node
+    # that has no business reading the circular.
+    research_tools = list(tools)
+    if search_rules.name not in by_name:
+        research_tools.append(search_rules)
 
     def ingest(state: CaseState) -> CaseState:
         _record(state, "ingest", f"question={state.get('question', '')[:120]}")
@@ -121,10 +130,10 @@ def build_graph(model, tools=None, max_attempts: int = 2):
         messages = [
             ("system", SYSTEM),
             ("user", f"Case question: {state['question']}\nAs of {state['as_of']}. "
-                     "Call lookup_rule with the rail, then call compute_compensation with the same rail, "
-                     "the transaction date and the as-of date. Both in this turn if you can."),
+                     "Call search_rules with the case question to retrieve the clause that answers it, "
+                     "then call lookup_rule with the rail. Both in this turn if you can."),
         ]
-        results = _require_tools(model, messages, tools, "research", state)
+        results = _require_tools(model, messages, research_tools, "research", state)
         state.setdefault("evidence", []).extend(results)
         _record(state, "research", f"tool results={len(results)}")
         return state
```
