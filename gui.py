import streamlit as st
import csv, io
from app.graph import app

st.set_page_config(page_title="Project Sentinel Elite", layout="wide", page_icon="🛡️")

# 1. Initialize State
if "chat_history" not in st.session_state: st.session_state.chat_history = []
if "total_cost" not in st.session_state: st.session_state.total_cost = 0.0
if "audit_logs" not in st.session_state: st.session_state.audit_logs = []
if "last_result" not in st.session_state: st.session_state.last_result = None

st.title("🛡️ Project Sentinel: Elite Orchestrator")

# 2. Sidebar: ROI & Lifecycle Analytics
with st.sidebar:
    st.header("📊 ROI Analytics")
    
    # Calculate savings: $20 for every ticket that was AUTO-RESOLVED or BLOCKED
    savings = sum(20.00 for log in st.session_state.audit_logs 
                 if "AUTO-RESOLVED" in str(log['Ticket']) or log['Status'] == "BLOCKED")
    
    st.metric("SRE Labor Savings", f"${savings:.2f}", delta=f"${savings/20:.0f} Events")
    
    st.subheader("🛠️ Self-Healing Logs")
    if res := st.session_state.last_result:
        if res.get("retry_count", 0) > 0:
            st.warning(f"Healed: Issue Type adjusted (Attempt {res['retry_count']})")
        
        ticket_id = str(res.get("jira_ticket", ""))
        if "FAILED" in ticket_id:
            st.error(f"Escalation Required: {ticket_id}")
        elif "AUTO-RESOLVED" in ticket_id:
            st.success(f"Self-Healed: {ticket_id}")
    
    st.divider()
    st.subheader("Infrastructure Health")
    st.success("Self-Healing: ACTIVE")
    st.info(f"Total Session Cost: ${st.session_state.total_cost:.4f}")
    
    # Export Audit Log
    if st.session_state.audit_logs:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["Command", "Severity", "Status", "Model", "Ticket"])
        writer.writeheader()
        writer.writerows(st.session_state.audit_logs)
        st.download_button(
            label="📥 Export Audit Log (CSV)",
            data=output.getvalue(),
            file_name="sentinel_audit_report.csv",
            mime="text/csv"
        )

# 3. Display Chat History
for msg in st.session_state.chat_history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# 4. Command Input & Execution
if prompt := st.chat_input("Enter SRE Command (e.g., 'Reboot DB' or 'Check logs')..."):
    st.session_state.chat_history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    
    with st.spinner("Sentinel analyzing risk and routing..."):
        # Invoke Graph
        res = app.invoke({
            "input": prompt, 
            "total_cost": st.session_state.total_cost, 
            "retry_count": 0,
            "messages": []
        })
    
    # Update Session State
    st.session_state.last_result = res
    st.session_state.total_cost = res.get("total_cost", 0.0)
    
    ticket_info = res.get("jira_ticket", "N/A")
    
    # UI Notification for Auto-Resolution
    if "AUTO-RESOLVED" in str(ticket_info):
        st.toast(f"Ticket {ticket_info} closed automatically!", icon="✅")
    
    # Log to Audit
    st.session_state.audit_logs.append({
        "Command": prompt,
        "Severity": res.get("severity", "LOW"),
        "Status": "BLOCKED" if not res.get("is_safe") else "ALLOWED",
        "Model": res.get("selected_model", "gpt-4o-mini"),
        "Ticket": ticket_info
    })
    
    # Display Assistant Response
    ans = res.get("response", "No response generated.")
    st.session_state.chat_history.append({"role": "assistant", "content": ans})
    with st.chat_message("assistant"):
        st.markdown(ans)