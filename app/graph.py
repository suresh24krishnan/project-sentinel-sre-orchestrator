from langgraph.graph import StateGraph, END, START
from .state import AgentState
from .nodes import auditor_node, jira_node, executor_node, efficiency_report_node

workflow = StateGraph(AgentState)

# Define Nodes
workflow.add_node("auditor", auditor_node)
workflow.add_node("jira", jira_node)
workflow.add_node("executor", executor_node)
workflow.add_node("reporter", efficiency_report_node)

# Define Path: START -> AUDIT -> JIRA -> EXECUTOR -> REPORTER -> END
workflow.add_edge(START, "auditor")
workflow.add_edge("auditor", "jira")
workflow.add_edge("jira", "executor")
workflow.add_edge("executor", "reporter")
workflow.add_edge("reporter", END)

app = workflow.compile()