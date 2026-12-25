import time
from wapsi.agent.config import ModelConfig
from wapsi.agent.graph import build_graph
from wapsi.agent.tools import TOOLS

Q = ("A UPI transfer to a beneficiary failed on 2026-11-18 and was never reversed. "
     "As of 2026-11-30, what does the bank owe and by when was it due?")
graph = build_graph(ModelConfig.from_env().chat(), tools=TOOLS)
t0 = time.monotonic()
state = graph.invoke({"question": Q, "as_of": "2026-11-30"})
total = time.monotonic() - t0
print(f"total {total:.1f}s failed={state.get('failed')}", flush=True)
for entry in state.get("trace", []):
    print(f"  {entry['node']:<9} {entry.get('ms', 0):>6} ms  {entry['detail'][:70]}", flush=True)
print("evidence:", flush=True)
for item in state.get("evidence", []):
    print("  ", item[:200], flush=True)
print("draft:", (state.get("draft") or "")[:300].replace("\n", " "), flush=True)
