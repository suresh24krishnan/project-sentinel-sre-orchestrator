from typing import TypedDict, Optional

class AgentState(TypedDict):
    input: str
    is_safe: bool
    severity: str
    audit_report: str
    jira_ticket: Optional[str]
    execution_output: Optional[str] # <--- Ensure this is here!
    execution_status: Optional[str]
    response: str