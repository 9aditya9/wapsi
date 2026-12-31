"""Run against intentionally synthetic files only."""
import argparse
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path

from .detectors import Tariff, detect, pending
from .fixtures import generate
from .statement import LayoutError, load_statement, parse_text


def policy_from(casebook):
    return (tuple(Tariff(t["code"], date.fromisoformat(t["start"]), date.fromisoformat(t["end"]), t["allowed_paise"])
                  for t in casebook["tariffs"]),
            {key: date.fromisoformat(day) for key, day in casebook["unwanted"].items()})


def demo(destination: Path | None = None) -> None:
    """One command, no arguments, deterministic output: the whole spine on fresh fixtures."""
    from tempfile import TemporaryDirectory
    from .evaluate import evaluate

    with TemporaryDirectory(prefix="wapsi-demo-") as root:
        directory = Path(destination) if destination else Path(root) / "fixtures"
        generate(directory)
        metrics, view = evaluate(directory)
    found = sum(row["tp"] for row in metrics["by_issue"].values())
    planted = sum(row["tp"] + row["fn"] for row in metrics["by_issue"].values())
    print("Wapsi demo, all numbers from freshly generated fixtures")
    print(f"  statements generated: {metrics['statements']}")
    print(f"  planted issues found: {found} of {planted}")
    print(f"  alerts on clean statements: {metrics['clean']['alerts']} across {metrics['clean']['statements']}")
    print(f"  identifiers absent from output: {metrics['redaction']['markers_absent_after_parse']} of {metrics['redaction']['markers_planted']}")
    print(f"  payments inside their deadline, no reversal yet: {metrics['pending_claims']}")
    totals = view["totals"]
    print(f"  money found: {totals['found_paise'] / 100:.2f}")
    print(f"  money recovered: {totals['recovered_paise'] / 100:.2f}")
    print(f"  compensation unpaid: {totals['delay_paise'] / 100:.2f}")
    print(f"  open cases: {totals['open_cases']}")
    # Show a case where money actually came back: a walk-through of a recovery is what the tool
    # is for, and a duplicate with no deadline is a poor illustration. Pinned to a case with a
    # posted reversal rather than "whichever case scores highest", so adding a fixture elsewhere
    # cannot silently change which case this prints. Ties break on compensation, then on id.
    recovered = [case for case in view["cases"]
                 if any("reversal posted" in event["label"].lower() for event in case["timeline"])]
    first = max(recovered or view["cases"],
                key=lambda case: (case["illustrative_delay_paise"], case["found_paise"], case["id"]))
    print("  one case, end to end:")
    print(f"    {first['id']} {first['kind']}, deadline {first['reversal_deadline']}, "
          f"found {first['found_paise'] / 100:.2f}, compensation unpaid {first['illustrative_delay_paise'] / 100:.2f}")
    for event in first["timeline"]:
        print(f"      {event['date']} {event['label']} ({event['row']})")
    # The agent's own next step, from the same export the dashboard renders. Without this the
    # demo - the first thing anyone runs - showed a detector and a timeline and nothing agentic.
    agent = first.get("agent")
    if agent:
        print("  the agent on that case:")
        if agent["action"] == "escalate":
            print(f"    files now: the window closed on {agent['waiting_until']}")
        elif agent["action"] == "wait":
            print(f"    waiting until {agent['waiting_until']}; files on {agent['draft_at']}")
        else:
            print(f"    {agent['action']}: {agent['reason']}")
        if agent.get("draft"):
            print(f"    letter ({agent['draft']['kind']}), guard "
                  f"{'passed' if agent['draft']['safe'] else 'refused'}:")
            for line in agent["draft"]["text"].splitlines()[:4]:
                print(f"      {line}")
            if agent["action"] == "wait":
                # Two dates, two figures: the case above is measured at the cutoff, the letter is
                # dated the day it would be filed, so its days-late and compensation are larger.
                # Saying so here stops the difference reading as a mistake.
                print(f"    the case figures above are at the {view['as_of']} cutoff; the letter "
                      f"is dated {agent['draft_at']}, so its days late and compensation are larger")


def reply_tour(args) -> None:
    """The reply path, from the command line: read one reply and show what the case does.

    This is the entry point the agent layer was missing: before it, nothing outside the
    tests imported the graph, so the LangGraph path was a library the eval harness called
    and the product did not. The reader is the stub, so it needs no model, no key and no
    network; the gate is the real one, and nothing is applied until it answers approve.
    """
    from datetime import date as _date

    from langgraph.types import Command

    from . import cases
    from .agent.graph import case_config
    from .agent.reply_graph import build_reply_graph, initial_state
    from .agent.reply_reader import Step, StubReplyReader, apply_outcome, facts_for

    started = _date.fromisoformat(args.transaction_date)
    as_of = _date.fromisoformat(args.as_of)
    case = cases.Case(id=f"case-demo-{args.row}", kind=args.rail, row_id=args.row,
                      amount_paise=int(round(args.amount * 100)),
                      deadline=cases.deadline_for(args.rail, started))
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        case.apply(event, actor=actor, at=started)
    facts = facts_for(case, as_of, [f"complaint sent on {started.isoformat()}"])
    reader = StubReplyReader()
    if getattr(args, "model", False):
        from .agent import transport
        from .agent.reply_reader import ModelReplyReader

        chat, note = transport.resolve()
        print(f"model: {note}")
        if chat is not None:
            reader = ModelReplyReader(chat, name=getattr(chat, "name", "model"))
    graph = build_reply_graph(reader)
    config = case_config(f"reply-cli-{args.row}")
    state = graph.invoke(initial_state(facts, args.reply), config)
    print(f"case {case.id} ({case.state.value}), reversal deadline {case.deadline.isoformat()}")
    print(f"  read   {state['reading']['kind']}")
    print(f"  decide {state['step']['action']}: {state['step']['reason']}")
    draft = state.get("draft") or {}
    print(f"  draft  {draft.get('kind')}, safe={not draft.get('failed')}"
          + (f", failure={draft['failure']}" if draft.get("failed") else ""))
    for line in (draft.get("text") or "").splitlines():
        print(f"    | {line}")
    if "__interrupt__" in state:
        print("waiting at the approval gate: nothing applied, nothing sent")
        if not args.approve:
            return
        state = graph.invoke(Command(resume="approve"), config)
    step = state["step"]
    applied, refused = apply_outcome(case, Step(action=step["action"],
                                                events=tuple(step["events"]),
                                                reason=step["reason"],
                                                reader=step["reader"]), as_of)
    print(f"  applied {applied or 'nothing'}"
          + (f", refused {refused}" if refused else "") + f"; case is now {case.state.value}")
    for line in getattr(reader, "fallbacks", []):
        print(f"  fallback {line}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    seed = commands.add_parser("generate", help="write fixtures and planted labels to a new directory")
    seed.add_argument("dir", type=Path)
    tour = commands.add_parser("demo", help="run the whole thing on freshly generated fixtures")
    tour.add_argument("--keep", type=Path, help="write the generated fixtures here instead of a temp directory")
    tour_reply = commands.add_parser("reply", help="read one bank reply and show what the case does next")
    tour_reply.add_argument("--rail", default="upi_transfer", choices=("upi_transfer", "upi_merchant"))
    tour_reply.add_argument("--row", default="R0001")
    tour_reply.add_argument("--amount", type=float, required=True, help="the failed payment, in rupees")
    tour_reply.add_argument("--transaction-date", required=True, help="YYYY-MM-DD")
    tour_reply.add_argument("--as-of", required=True, help="YYYY-MM-DD")
    tour_reply.add_argument("--reply", required=True, help="the bank's reply, copied verbatim")
    tour_reply.add_argument("--approve", action="store_true", help="answer the approval gate with approve")
    tour_reply.add_argument("--model", action="store_true",
                            help="read this reply with a model when one is reachable (an OpenAI "
                                 "key, or OpenCode's own local service); the stub answers otherwise")
    run = commands.add_parser("detect", help="show synthetic evidence leads as JSON")
    run.add_argument("statement", type=Path)
    run.add_argument("--policy", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "reply":
            reply_tour(args)
            return
        if args.action == "demo":
            demo(args.keep)
            return
        if args.action == "generate":
            print(generate(args.dir))
            return
        casebook = json.loads(args.policy.read_text())
        tariffs, unwanted = policy_from(casebook)
        leads = detect(load_statement(args.statement), date.fromisoformat(casebook["as_of"]),
                       tariffs=tariffs, unwanted=unwanted)
        print(json.dumps([asdict(lead) for lead in leads], indent=2, default=str))
    except (LayoutError, FileExistsError) as e:
        parser.exit(2, f"Synthetic input not processed: {e}\n")


if __name__ == "__main__":
    main()
