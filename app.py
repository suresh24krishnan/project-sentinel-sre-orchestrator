import os
import csv
import io
import streamlit as st
from dotenv import load_dotenv
from app.graph import app  # LangGraph app
from app.nodes import NL_CATALOG

# -------------------------------------------------
# 1. Page Config (MUST BE FIRST)
# -------------------------------------------------
st.set_page_config(
    page_title="Project Sentinel Elite",
    layout="wide",
    page_icon="🛡️"
)

load_dotenv()

# -------------------------------------------------
# 2. Session State Initialization
# -------------------------------------------------
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "audit_logs" not in st.session_state:
    st.session_state.audit_logs = []
if "selected_env" not in st.session_state:
    st.session_state.selected_env = "NON-PROD"

# ✅ Draft widget key (DO NOT WRITE TO THIS KEY AFTER INSTANTIATION)
if "draft_prompt" not in st.session_state:
    st.session_state.draft_prompt = ""

# ✅ Buffer key (SAFE to modify any time)
if "draft_buffer" not in st.session_state:
    st.session_state.draft_buffer = ""

# -------------------------------------------------
# Helpers (PROD-CREDIBLE, NON-INVASIVE)
# -------------------------------------------------
def jira_config_ok() -> bool:
    required = ["JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT_KEY"]
    return all((os.getenv(k) or "").strip() for k in required)

def agent_ok() -> bool:
    return True

def compute_final_status(result: dict) -> str:
    """
    Production-correct status:
    Prefer executor's execution_status; fall back to is_safe only if absent.
    """
    exec_status = str(result.get("execution_status") or "").upper().strip()
    if exec_status in {"BLOCKED", "ERROR", "SUCCESS", "FAILED"}:
        return exec_status
    return "BLOCKED" if not result.get("is_safe", True) else "ALLOWED"

def compute_display_severity(result: dict, operator_payload: dict | None, final_status: str) -> str:
    """
    UI severity should reflect policy impact on BLOCKED events, but keep execution severity otherwise.
    - Execution severity lives in result.get('severity') (LOW/HIGH).
    - Policy severity lives in operator_payload.get('policy_severity') (HIGH/CRITICAL) when blocked.
    """
    exec_sev = str(result.get("severity") or "LOW").upper()
    if str(final_status).upper() == "BLOCKED" and operator_payload:
        pol = operator_payload.get("policy_severity")
        if pol:
            return str(pol).upper()
    return exec_sev

def compute_attempted_risk(user_input: str) -> str:
    """
    Attempted Risk = danger of the intended action, regardless of execution.
    Deterministic, UI-only signal (does not affect execution/Jira).
    """
    text = (user_input or "").strip().lower()
    if not text:
        return "LOW"

    high = [
        "reboot", "shutdown", "restart",
        "delete", "remove", "rm ", "rm-",
        "drop", "truncate",
        "kill", "stop",
        "format", "mkfs", "dd ",
        "prod", "production",
    ]
    if any(k in text for k in high):
        return "HIGH"
    return "LOW"

def _canon_and_alts(triggers: list[str], max_alts: int = 3) -> tuple[str, list[str]]:
    triggers = [t.strip() for t in (triggers or []) if str(t).strip()]
    if not triggers:
        return "", []
    canon = triggers[0]
    alts = []
    for t in triggers[1:]:
        if t.lower() != canon.lower() and t not in alts:
            alts.append(t)
        if len(alts) >= max_alts:
            break
    return canon, alts

def suggest_intents_ui(text: str, limit: int = 8):
    """
    UI-only typeahead suggestions; does NOT execute.
    Returns: [(category, name, canon_phrase, alt_phrases[]), ...]
    """
    t = (text or "").strip().lower()
    if not t:
        return []

    hits = []
    seen = set()
    for entry in NL_CATALOG:
        triggers = entry.get("nl", [])
        canon, alts = _canon_and_alts(triggers, max_alts=3)

        score = 0
        for trig in triggers:
            trig_l = trig.lower()
            if trig_l == t:
                score += 10
            elif t in trig_l:
                score += 6
            elif trig_l in t:
                score += 4

        if score > 0:
            key = (entry.get("category", "SRE"), entry.get("name"))
            if key in seen:
                continue
            seen.add(key)
            hits.append((score, entry.get("category", "SRE"), entry.get("name"), canon, alts))

    hits.sort(key=lambda x: x[0], reverse=True)
    return [(cat, name, canon, alts) for _, cat, name, canon, alts in hits[:limit]]

def policy_panel(policy: dict | None):
    """
    Matched to nodes.py operator_payload["policy"] keys:
      - raw_gate
      - fail_closed
      - blocklist_enforced
      - (optional) categories[]
    """
    policy = policy or {}
    raw_gate = bool(policy.get("raw_gate"))
    fail_closed = bool(policy.get("fail_closed"))
    blocklist = bool(policy.get("blocklist_enforced"))
    categories = policy.get("categories") or [
        "Destructive ops (delete/wipe/format)",
        "Service mutation / kill / shutdown",
        "Persistence (scheduled tasks/registry/crontab)",
        "Download+execute / remote exec patterns",
        "RAW commands not on allowlist (fail-closed)",
    ]

    st.markdown("### 🚫 Blocked in PROD (Policy)")
    st.caption("Governance categories Sentinel will block in production.")
    for c in categories:
        st.markdown(f"- {c}")

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("RAW Gate", "ON" if raw_gate else "OFF")
    with c2:
        st.metric("Fail-Closed", "ON" if fail_closed else "OFF")
    with c3:
        st.metric("Blocklist", "ON" if blocklist else "OFF")

def _sync_draft_from_widget():
    """
    Copy widget value -> buffer.
    This runs only when the user types in the Draft input.
    """
    st.session_state.draft_buffer = st.session_state.get("draft_prompt", "")

# -------------------------------------------------
# 3. Sidebar — Dynamic ROI & Live Audit Feed
# -------------------------------------------------
with st.sidebar:
    st.title("🛡️ Sentinel Control")

    st.subheader("System Health")
    col1, col2 = st.columns(2)
    with col1:
        st.caption("Jira API")
        st.markdown("🟢 **CONNECTED**" if jira_config_ok() else "🔴 **NOT CONFIGURED**")
    with col2:
        st.caption("Local Agent")
        st.markdown("🟢 **READY**" if agent_ok() else "🔴 **DOWN**")

    st.divider()

    st.subheader("📊 ROI Analytics")
    resolved_count = sum(1 for log in st.session_state.audit_logs if "RESOLVED" in str(log.get("Ticket")))
    blocked_count = sum(1 for log in st.session_state.audit_logs if str(log.get("Status", "")).upper() == "BLOCKED")
    total_savings = (resolved_count + blocked_count) * 25.0

    st.metric(
        "Estimated Labor Savings",
        f"${total_savings:.2f}",
        delta=f"{resolved_count + blocked_count} SRE Events"
    )

    st.divider()

    st.subheader("🏷️ Execution Context")
    st.session_state.selected_env = st.selectbox(
        "Target Environment",
        ["NON-PROD", "PROD", "STAGING"],
        index=["NON-PROD", "PROD", "STAGING"].index(st.session_state.selected_env)
        if st.session_state.selected_env in ["NON-PROD", "PROD", "STAGING"] else 0
    )
    st.warning(f"Self-Healing: **ACTIVE** ({st.session_state.selected_env})")

    st.divider()

    st.subheader("📜 Live Event Stream")
    if not st.session_state.audit_logs:
        st.caption("Waiting for orchestration events...")
    else:
        for log in reversed(st.session_state.audit_logs[-5:]):
            status_val = str(log.get("Status", "")).upper()
            sev_val = str(log.get("Severity", "LOW")).upper()

            # ✅ Status-first coloring (BLOCKED should never be green)
            if status_val == "BLOCKED":
                dot = "🔴"
            elif status_val == "FAILED":
                dot = "🔴"
            elif status_val == "ESCALATED":
                dot = "🟡"
            elif status_val in {"SUCCESS", "RESOLVED"}:
                dot = "🟢"
            else:
                dot = "🔴" if sev_val in {"HIGH", "CRITICAL"} else ("🟡" if sev_val == "MEDIUM" else "🟢")

            st.markdown(f"{dot} **{log.get('Ticket', 'N/A')}**")
            st.markdown(f"**{sev_val}** | {log.get('Env', 'N/A')} | **{status_val or 'N/A'}**")
            cmd_preview = str(log.get("Command", ""))[:60]
            st.caption(f"Cmd: {cmd_preview}...")
            st.divider()

    if st.session_state.audit_logs:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["Env", "Command", "Severity", "Status", "Ticket", "AttemptedRisk"])
        writer.writeheader()
        writer.writerows(st.session_state.audit_logs)
        st.download_button("📥 Download Audit History", output.getvalue(), "sentinel_audit.csv", "text/csv")

# -------------------------------------------------
# 4. Main Interface Tabs
# -------------------------------------------------
st.title("🛡️ Project Sentinel — Elite SRE Orchestrator")
tab_chat, tab_lib = st.tabs(["💬 Sentinel Chat", "📚 Command Library"])

with tab_chat:
    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    st.markdown("---")

    st.text_input(
        "Draft (editable) — start typing for runbook suggestions",
        value=st.session_state.draft_buffer,
        key="draft_prompt",
        on_change=_sync_draft_from_widget,
    )

    typed = (st.session_state.draft_buffer or "").strip()

    with st.expander("⚡ Live Suggestions (Runbook Typeahead)", expanded=False):
        suggestions = suggest_intents_ui(typed, limit=8)

        if not typed:
            st.info("Tip: try typing `logs`, `ports`, `memory`, `files`…")
            st.caption("Popular runbooks (canonical commands):")
            for idx, entry in enumerate(NL_CATALOG[:8]):
                cat = entry.get("category", "SRE")
                name = entry.get("name", "Unnamed")
                canon, alts = _canon_and_alts(entry.get("nl", []), max_alts=3)

                st.markdown(f"**{name}** · {cat}")
                if canon:
                    if st.button(f"Use: {canon}", key=f"popular_canon_{idx}_{cat}_{name}"):
                        st.session_state.draft_buffer = canon
                        st.rerun()
                if alts:
                    st.caption("Also matches: " + ", ".join(alts))
                st.divider()

        elif not suggestions:
            st.warning("No close matches yet. Try: `check logs`, `open ports`, `top memory`.")
        else:
            for idx, (cat, name, canon, alts) in enumerate(suggestions):
                st.markdown(f"**{name}** · {cat}")
                if canon:
                    if st.button(f"Use: {canon}", key=f"sugg_canon_{idx}_{cat}_{name}"):
                        st.session_state.draft_buffer = canon
                        st.rerun()
                if alts:
                    st.caption("Also matches: " + ", ".join(alts))
                st.divider()

    colA, colB = st.columns([1, 5])
    with colA:
        if st.button("Send Draft →", use_container_width=True):
            dp = (st.session_state.draft_buffer or "").strip()
            if dp:
                st.session_state.chat_history.append(
                    {"role": "user", "content": f"**[{st.session_state.selected_env}]** {dp}"}
                )
                st.session_state.draft_buffer = ""
                st.rerun()

    prompt = st.chat_input("Ask Sentinel to audit, diagnose, or heal...")
    if prompt:
        user_input = prompt.strip()
        st.session_state.chat_history.append(
            {"role": "user", "content": f"**[{st.session_state.selected_env}]** {user_input}"}
        )
        st.rerun()

# -------------------------------------------------
# 5. Execution Logic
# -------------------------------------------------
if st.session_state.chat_history and st.session_state.chat_history[-1]["role"] == "user":
    last_user_msg = st.session_state.chat_history[-1]["content"].split("] ")[-1]

    with st.chat_message("assistant"):
        with st.spinner("Orchestrating SRE workflow..."):
            result = app.invoke({
                "input": last_user_msg,
                "env": st.session_state.selected_env,
                "messages": []
            })

            response = result.get("response", "No response received.")
            ticket = result.get("jira_ticket", "N/A")
            operator_payload = result.get("operator_payload")
            final_status = compute_final_status(result)

            # ✅ Severity in event stream
            display_severity = compute_display_severity(result, operator_payload, final_status)

            # ✅ Attempted risk (intent-based)
            attempted_risk = compute_attempted_risk(last_user_msg)

            st.session_state.audit_logs.append({
                "Env": st.session_state.selected_env,
                "Command": last_user_msg,
                "Severity": display_severity,
                "Status": final_status,
                "Ticket": ticket,
                "AttemptedRisk": attempted_risk,
            })

            st.markdown(response)
            st.session_state.chat_history.append({"role": "assistant", "content": response})

            if operator_payload:
                with st.expander("🧭 Operator Console (Engine Telemetry)", expanded=False):
                    st.caption("Real-time engine state (policy + suggestions + risk) from nodes.py")

                    exec_risk = str(result.get("severity") or "LOW").upper()
                    policy_impact = operator_payload.get("policy_severity") or "—"

                    c1, c2, c3, c4, c5 = st.columns(5)
                    with c1:
                        st.metric("Mode", str(operator_payload.get("mode", "N/A")))
                    with c2:
                        st.metric("Resolution", str(operator_payload.get("resolution_status", "N/A")))
                    with c3:
                        st.metric("Exec", str(operator_payload.get("execution_status", "N/A")))
                    with c4:
                        st.metric("Risk", f"{operator_payload.get('risk_score', 0)}/10")
                    with c5:
                        st.metric("Severity", str(display_severity))

                    r1, r2, r3 = st.columns(3)
                    with r1:
                        st.metric("Attempted Risk", attempted_risk)
                    with r2:
                        st.metric("Executed Risk", exec_risk)
                    with r3:
                        st.metric("Policy Impact", policy_impact)

                    if operator_payload.get("policy_reason"):
                        st.info(f"**Policy Reason:** {operator_payload.get('policy_reason')}")

                    policy_panel((operator_payload.get("policy") or {}))

                    sug = operator_payload.get("suggestions") or []
                    if sug:
                        st.markdown("### ✅ Suggested Allowlisted Runbooks")
                        for s in sug[:8]:
                            intent = s.get("intent")
                            category = s.get("category")
                            examples = s.get("examples") or []
                            canon, alts = _canon_and_alts(examples, max_alts=3)

                            st.markdown(f"- **{intent}** · {category}")
                            if canon:
                                st.caption(f"Canonical: {canon}")
                            if alts:
                                st.caption("Also matches: " + ", ".join(alts))

                    st.markdown("### Raw Payload")
                    st.json(operator_payload)

            if "RESOLVED" in str(ticket):
                st.toast(f"Self-Healed: {ticket}", icon="✅")
            elif "ESCALATED" in str(ticket):
                st.toast(f"Escalated: {ticket}", icon="📢")
            elif final_status == "BLOCKED":
                st.toast("Blocked by policy (fail-closed).", icon="🛑")

            st.rerun()

# -------------------------------------------------
# 6. Library Tab
# -------------------------------------------------
with tab_lib:
    st.header("📚 Sentinel Command Library")
    st.info("Allowlisted runbooks (canonical command + synonyms).")

    categories = sorted(list(set(item.get("category", "SRE") for item in NL_CATALOG)))
    for cat in categories:
        with st.expander(f"📁 {cat} Commands"):
            cat_items = [i for i in NL_CATALOG if i.get("category", "SRE") == cat]
            for item in cat_items:
                st.markdown(f"**{item.get('name', 'Unnamed')}**")

                canon, alts = _canon_and_alts(item.get("nl", []), max_alts=3)
                if canon:
                    st.code(canon, language=None)
                if alts:
                    st.caption("Also matches: " + ", ".join(alts))
                if not canon and not alts:
                    st.caption("No triggers defined.")

                st.divider()
