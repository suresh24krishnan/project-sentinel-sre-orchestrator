import os, subprocess
from atlassian import Jira
from dotenv import load_dotenv
from .state import AgentState

load_dotenv()

def auditor_node(state: AgentState):
    """Audits input for risk keywords to set severity levels."""
    user_input = state.get("input", "")
    risky_keys = ["reboot", "delete", "rm ", "stop", "restart", "format", "shutdown"]
    is_risky = any(k in user_input.lower() for k in risky_keys)
    severity = "HIGH" if is_risky else "LOW"
    return {"is_safe": severity == "LOW", "severity": severity, "audit_report": f"Audit: {severity}"}

def jira_node(state: AgentState):
    """Creates the ticket and triggers initial Lead notifications."""
    try:
        jira = Jira(url=os.getenv("JIRA_URL"), username=os.getenv("JIRA_EMAIL"), 
                    password=os.getenv("JIRA_API_TOKEN"), cloud=True)
        issue = jira.issue_create(fields={
            'project': {'key': os.getenv("JIRA_PROJECT_KEY")},
            'summary': f"Sentinel Alert: {state['severity']} Severity Incident",
            'description': state.get("audit_report"),
            'issuetype': {'id': '10009'} 
        })
        return {"jira_ticket": issue['key']}
    except Exception as e:
        return {"jira_ticket": f"LOCAL_LOG: {str(e)[:20]}"}

def executor_node(state: AgentState):
    """Handles Self-Healing attempts or Escalations on failure."""
    if not state.get("is_safe"):
        return {"execution_output": "Blocked: High Risk.", "execution_status": "BLOCKED"}

    cmd = state.get("input", "")
    ticket_id = state.get("jira_ticket")
    jira = Jira(url=os.getenv("JIRA_URL"), username=os.getenv("JIRA_EMAIL"), 
                password=os.getenv("JIRA_API_TOKEN"), cloud=True)
    
    try:
        proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=12)
        output = (proc.stdout + proc.stderr).strip() or "(Success)"
        status = "SUCCESS" if proc.returncode == 0 else "FAILED"
        
        if status == "SUCCESS" and ticket_id and "SEN-" in ticket_id:
            try:
                # SELF-HEALING: Multi-step transition attempt
                jira.issue_transition(ticket_id, "9012") # Step 1: Start Work
                jira.issue_transition(ticket_id, "9014") # Step 2: Resolve
                ticket_id = f"{ticket_id} (RESOLVED ✅)"
            except:
                ticket_id = f"{ticket_id} (TRANSITION-FAIL)"
        
        elif status == "FAILED" and ticket_id and "SEN-" in ticket_id:
            # ESCALATION: Notifies lead via Jira comment alert
            try:
                jira.issue_add_comment(ticket_id, f"🚨 Escalation: Command failed.\nOutput: {output}")
                ticket_id = f"{ticket_id} (ESCALATED 📢)"
            except: pass

        return {"execution_output": output, "execution_status": status, "jira_ticket": ticket_id}
    except Exception as e:
        return {"execution_output": str(e), "execution_status": "ERROR"}

def efficiency_report_node(state: AgentState):
    """Renders the final Elite report in Streamlit."""
    report = (f"### 🛡️ Sentinel Elite Report\n"
              f"**Status:** {state.get('execution_status', 'PENDING')}\n"
              f"**Jira:** {state.get('jira_ticket', 'N/A')}\n\n"
              f"**Console Output:**\n```bash\n{state.get('execution_output', 'N/A')}\n```")
    return {"response": report}