import json, pathlib
from wapsi.agent import eval_set
from wapsi.agent.config import ModelConfig
from wapsi.agent.graph import build_graph
from wapsi.agent.tools import TOOLS

case = eval_set.GRAPH_CASES[3]
model = ModelConfig.from_env().chat()
graph = build_graph(model, tools=TOOLS)
state = graph.invoke({"question": case["question"], "as_of": case["as_of"]})

trace = state.get("trace", [])
total = sum(int(entry.get("ms", 0)) for entry in trace)
payload = {
    "case": case,
    "question": case["question"],
    "as_of": case["as_of"],
    "trace": [{"node": e.get("node"), "ms": int(e.get("ms", 0)), "detail": e.get("detail", "")} for e in trace],
    "tools_called": state.get("tools_called", []),
    "draft": state.get("draft", ""),
    "critique": (state.get("critique") or "")[:300],
    "evidence": [str(item)[:400] for item in state.get("evidence", [])],
    "total_ms": total,
    "failed": state.get("failed", False),
    "failure": state.get("failure", ""),
}
pathlib.Path(__file__).with_name("agentic_demo_trace.json").write_text(json.dumps(payload, indent=2))
print("captured", len(trace), "nodes", total, "ms")
