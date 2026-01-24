from langgraph.graph import StateGraph, END, START
from .state import AgentState
from .nodes import (
    intent_resolver_node,
    auditor_node,
    jira_node,
    executor_node,
    efficiency_report_node
)

import app.nodes as nodes
print("✅ LOADED app.graph.py —", __file__)
print("✅ graph.py sees nodes at —", nodes.__file__)


workflow = StateGraph(AgentState)

# -----------------------------
# Define Nodes
# -----------------------------
workflow.add_node("resolver", intent_resolver_node)      # NL → approved command
workflow.add_node("auditor", auditor_node)               # Risk & severity analysis
workflow.add_node("jira", jira_node)                     # System-of-record enforcement
workflow.add_node("executor", executor_node)             # Gated execution
workflow.add_node("reporter", efficiency_report_node)    # Final report

# -----------------------------
# Define Execution Path
# START → RESOLVER → AUDITOR → JIRA → EXECUTOR → REPORTER → END
# -----------------------------
workflow.add_edge(START, "resolver")
workflow.add_edge("resolver", "auditor")
workflow.add_edge("auditor", "jira")
workflow.add_edge("jira", "executor")
workflow.add_edge("executor", "reporter")
workflow.add_edge("reporter", END)

# Compile application
app = workflow.compile()
