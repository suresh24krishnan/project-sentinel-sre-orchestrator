from typing import TypedDict, Optional, Any, Dict

class AgentState(TypedDict, total=False):
    # Raw user input (can be NL or a command)
    input: str

    # (Optional) passthrough metadata (harmless if unused)
    env: Optional[str]                 # e.g., "PROD" | "NON-PROD"
    selected_model: Optional[str]      # for future model routing
    total_cost: Optional[float]        # for future cost accounting
    retry_count: Optional[int]         # for future healing loops

    # --- NL → Command Resolution Layer ---
    intent: Optional[str]              # e.g., "Disk usage", "Tail app log", or "RAW_COMMAND"
    category: Optional[str]            # e.g., "SRE" | "Networking" | "Resources"
    resolved_command: Optional[str]    # the exact command that will be executed
    resolution_status: Optional[str]   # "RESOLVED" | "UNRESOLVED" | "RAW_COMMAND"

    # --- Governance / Audit ---
    is_safe: bool
    severity: str                      # execution risk severity (LOW/HIGH)
    risk_score: int                    # ✅ FIX: numeric command risk (0-10)
    audit_report: str
    jira_ticket: Optional[str]

    # --- Policy / Enforcement (derived or direct) ---
    policy_severity: Optional[str]     # e.g., "HIGH" | "CRITICAL"
    policy_reason: Optional[str]       # short human reason
    attempted_risk: Optional[str]      # e.g., "HIGH" | "LOW" (intent-based)

    # --- Execution ---
    execution_output: Optional[str]
    execution_status: Optional[str]    # "SUCCESS" | "FAILED" | "BLOCKED" | "ERROR"

    # --- Final UI response ---
    response: str

    # --- UI/Telemetry payload ---
    operator_payload: Optional[Dict[str, Any]]
