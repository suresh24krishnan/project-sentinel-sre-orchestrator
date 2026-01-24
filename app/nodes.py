import os
import re
import platform
import subprocess
import shutil
import base64
import json
from atlassian import Jira
from dotenv import load_dotenv
from .state import AgentState

print("✅ LOADED app.nodes.py (STABLE PRODUCTION V15.6 - ATTEMPTED RISK ADDED TO REPORT + PAYLOAD) —", __file__)
load_dotenv()

print("🔥 NODES FINGERPRINT:", __file__, "LOG_PATH_WIN_ENV=", os.getenv("SENTINEL_LOG_PATH_WIN"))

# ============================================================
# JIRA CONFIG (SAFE DEFAULTS)
# ============================================================

def _to_int(x, default: int | None = None) -> int | None:
    if x is None:
        return default
    if isinstance(x, int):
        return x
    s = str(x).strip()
    return int(s) if s.isdigit() else default

# Transition IDs (set in .env / HF secrets as plain numbers)
JIRA_TRANSITION_START_ID   = _to_int(os.getenv("JIRA_TRANSITION_START_ID"), 9012)
JIRA_TRANSITION_DONE_ID    = _to_int(os.getenv("JIRA_TRANSITION_DONE_ID"),  9014)

# Optional (if you want a “blocked” close path / cancel path)
JIRA_TRANSITION_BLOCKED_ID = _to_int(os.getenv("JIRA_TRANSITION_BLOCKED_ID"), None)
JIRA_TRANSITION_CANCEL_ID  = _to_int(os.getenv("JIRA_TRANSITION_CANCEL_ID"),  None)

JIRA_RESOLUTION_NAME = (os.getenv("JIRA_RESOLUTION_NAME") or "Done").strip()
SENTINEL_JIRA_DIAG = str(os.getenv("SENTINEL_JIRA_DIAG") or "").strip().lower() in {"1", "true", "yes", "y", "on"}

def _jira_client() -> Jira:
    return Jira(
        url=os.getenv("JIRA_URL"),
        username=os.getenv("JIRA_EMAIL"),
        password=os.getenv("JIRA_API_TOKEN"),
        cloud=True
    )

# ============================================================
# OS HELPERS
# ============================================================

_RAW_CMD_PATTERN = re.compile(r"[|&;><`$]")

def _os_key() -> str:
    sys = platform.system().lower()
    if "windows" in sys:
        return "windows"
    if "darwin" in sys or "mac" in sys:
        return "darwin"
    return "linux"

def _windows_powershell_exe() -> str:
    pwsh = shutil.which("pwsh")
    return pwsh if pwsh else r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"

def _looks_like_command(text: str) -> bool:
    if not text:
        return False
    if _RAW_CMD_PATTERN.search(text):
        return True
    first = text.strip().split(" ", 1)[0].lower()
    starters = {
        "dir", "type", "ipconfig", "ping", "tasklist", "wmic", "route", "systeminfo", "nslookup",
        "powershell", "pwsh",
        "df", "free", "ps", "tail", "cat", "grep", "systemctl", "sudo", "curl", "ss", "journalctl",
        "docker", "kubectl", "netstat", "findstr", "whoami",
    }
    return first in starters

def _resolve_shell_command(cmd_text: str) -> str:
    """
    Make Windows system tools work even when PATH differs (Streamlit/Services).
    """
    if not cmd_text:
        return cmd_text

    system_tools = {"netstat", "findstr", "ipconfig", "ping", "tasklist", "sc", "df", "systeminfo", "whoami"}
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    words = cmd_text.split()
    new_words = []

    for word in words:
        clean = word.strip().strip('"').lower()
        if clean in system_tools and _os_key() == "windows":
            full_path = shutil.which(clean)
            if not full_path:
                for ext in ("", ".exe", ".com"):
                    p = os.path.join(windir, "System32", f"{clean}{ext}")
                    if os.path.exists(p):
                        full_path = p
                        break
            if full_path:
                new_words.append(f'"{full_path}"')
                continue
        new_words.append(word)

    return " ".join(new_words)

# ============================================================
# RAW COMMAND SAFETY GATE (FAIL-CLOSED, PROD)
# Only affects resolution_status == "RAW_COMMAND"
# ============================================================

SAFE_RAW_STARTERS = {
    "whoami", "hostname",
    "ipconfig", "ping", "tracert", "nslookup", "netstat", "ss",
    "tasklist", "ps",
    "dir", "type", "cat", "tail", "grep", "findstr",
    "docker",
}

DOCKER_SAFE_SUBCMDS = {"ps", "images", "stats", "info", "version", "logs"}

def is_safe_raw_command(cmd: str) -> bool:
    """
    Only allow RAW_COMMAND execution for a small read-only allowlist.
    Fail-closed if unsure.
    """
    cmd = (cmd or "").strip()
    if not cmd:
        return False

    if _RAW_CMD_PATTERN.search(cmd):
        return False

    parts = cmd.split()
    first = parts[0].lower()

    if first not in SAFE_RAW_STARTERS:
        return False

    if first == "docker":
        if len(parts) < 2:
            return False
        sub = parts[1].lower()
        return sub in DOCKER_SAFE_SUBCMDS

    return True

# ============================================================
# LOG PATHS (PORTABLE) — IMPORTANT FIX
# ============================================================

DEFAULT_WIN_LOG = r"C:\logs\app.log"
DEFAULT_NIX_LOG = "/home/user/app.log"

SENTINEL_LOG_PATH_WIN = (
    os.getenv("SENTINEL_LOG_PATH_WIN")
    or os.getenv("SENTINEL_LOG_PATH")
    or DEFAULT_WIN_LOG
)
SENTINEL_LOG_PATH_NIX = (
    os.getenv("SENTINEL_LOG_PATH_NIX")
    or os.getenv("SENTINEL_LOG_PATH")
    or DEFAULT_NIX_LOG
)

# ============================================================
# POWERSHELL ENCODED COMMAND BUILDERS (SAFE)
# ============================================================

def _ps_encoded(ps_script: str) -> str:
    enc = base64.b64encode(ps_script.encode("utf-16-le")).decode("utf-8")
    return f"{_windows_powershell_exe()} -NoProfile -EncodedCommand {enc}"

def _get_encoded_mem_cmd() -> str:
    ps_script = (
        '$ProgressPreference="SilentlyContinue"; '
        'Get-Process | Sort-Object WS -Descending | '
        'Select-Object -First 10 Name, @{Name="RAM(MB)";Expression={[math]::round($_.WS/1MB,2)}} | '
        'Out-String'
    )
    return _ps_encoded(ps_script)

def _get_encoded_large_files_cmd() -> str:
    ps_script = (
        '$ProgressPreference="SilentlyContinue"; '
        '(Get-ChildItem $home -Recurse -Depth 2 -File -ErrorAction SilentlyContinue | '
        'Sort-Object Length -Descending | '
        'Select-Object -First 5 Name, @{Name="Size(GB)";Expression={[math]::round($_.Length/1GB,2)}} | '
        'Out-String).Trim()'
    )
    return _ps_encoded(ps_script)

# ============================================================
# WINDOWS "CHECK LOGS" — GUARANTEED NO BRACES
# ============================================================

def _windows_check_logs_cmd() -> str:
    ps = _windows_powershell_exe()
    log_path = str(SENTINEL_LOG_PATH_WIN or "").strip() or DEFAULT_WIN_LOG
    safe_path = log_path.replace("'", "''")

    try:
        if os.path.isfile(log_path):
            return f'{ps} -NoProfile -Command "Get-Content -Path \'{safe_path}\' -Tail 200"'
    except Exception:
        pass

    return rf"""{ps} -NoProfile -Command "
$ProgressPreference='SilentlyContinue';
Write-Host 'Sentinel: Log file not found at: {safe_path}' -ForegroundColor Yellow;
Write-Host '--- Recent Windows SYSTEM events (last 50) ---';
Get-WinEvent -LogName System -MaxEvents 50 | Select-Object TimeCreated,Id,LevelDisplayName,ProviderName,Message | Format-Table -AutoSize;
Write-Host '--- Recent Windows APPLICATION events (last 50) ---';
Get-WinEvent -LogName Application -MaxEvents 50 | Select-Object TimeCreated,Id,LevelDisplayName,ProviderName,Message | Format-Table -AutoSize;
Write-Host '--- Remediation ---' -ForegroundColor Cyan;
Write-Host 'Set SENTINEL_LOG_PATH_WIN to your app log file (or create C:\logs\app.log).' -ForegroundColor Cyan;
" """

# ============================================================
# NL CATALOG (DETERMINISTIC / ALLOWLISTED)
# ============================================================

NL_CATALOG = [
    {
        "category": "SRE",
        "name": "Tail logs (200 lines)",
        "nl": ["check logs", "show logs", "tail logs", "tail app log"],
        "windows": _windows_check_logs_cmd,
        "linux": lambda: (
            f'test -f "{SENTINEL_LOG_PATH_NIX}" && '
            f'tail -n 200 "{SENTINEL_LOG_PATH_NIX}" || '
            f'echo "Log file not found at {SENTINEL_LOG_PATH_NIX}. Set SENTINEL_LOG_PATH_NIX."'
        ),
        "darwin": lambda: (
            f'test -f "{SENTINEL_LOG_PATH_NIX}" && '
            f'tail -n 200 "{SENTINEL_LOG_PATH_NIX}" || '
            f'echo "Log file not found at {SENTINEL_LOG_PATH_NIX}. Set SENTINEL_LOG_PATH_NIX."'
        ),
    },
    {
        "category": "Networking",
        "name": "Audit: Network Ports",
        "nl": ["any ports open", "check ports", "open ports", "listening ports"],
        "windows": 'netstat -ano | findstr LISTENING',
        "linux": "ss -tulpn",
        "darwin": "lsof -i -P -n | head -n 50",
    },
    {
        "category": "Resources",
        "name": "Audit: Memory Usage",
        "nl": ["ram", "memory", "top memory"],
        "windows": _get_encoded_mem_cmd,
        "linux": "ps aux --sort=-%mem | head -n 10",
        "darwin": "ps aux | head -n 10",
    },
    {
        "category": "Resources",
        "name": "Audit: Largest Files (home depth 2)",
        "nl": ["largest files", "big files"],
        "windows": _get_encoded_large_files_cmd,
        "linux": 'du -ah "$HOME" 2>/dev/null | sort -hr | head -n 10',
        "darwin": 'du -ah "$HOME" 2>/dev/null | sort -hr | head -n 10',
    },
]

def _resolve_cmd(entry: dict, osk: str) -> str | None:
    cmd = entry.get(osk)
    return cmd() if callable(cmd) else cmd

# ============================================================
# REAL-TIME INTENT SUGGESTIONS (UI TYPEAHEAD)
# ============================================================

def suggest_intents(user_text: str, limit: int = 8) -> list[dict]:
    t = (user_text or "").strip().lower()
    if not t:
        return []
    hits = []
    for entry in NL_CATALOG:
        triggers = entry.get("nl", [])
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
            hits.append({
                "intent": entry.get("name"),
                "category": entry.get("category", "SRE"),
                "score": score,
                "examples": triggers[:4],
            })
    hits.sort(key=lambda x: x["score"], reverse=True)
    return hits[:limit]

# ============================================================
# PROD BLOCKLIST POLICY (CENTRALIZED)
# ============================================================

BLOCKED_PATTERNS = [
    r"\brm\s+-rf\b", r"\brm\b", r"\bdel\b", r"\bdelete\b", r"\berase\b",
    r"\bformat\b", r"\bmkfs\b", r"\bdd\b",
    r"\bshutdown\b", r"\breboot\b",
    r"\bsc\s+stop\b", r"\bsc\s+config\b", r"\bnet\s+stop\b",
    r"\btaskkill\b", r"\bkill\b",
    r"\bschtasks\b", r"\breg\s+add\b", r"\bcrontab\b",
    r"\binvoke-expression\b", r"\biex\b", r"\bdownloadstring\b",
    r"\bcurl\b.*\|\s*sh\b", r"\bwget\b.*\|\s*sh\b",
]

# ============================================================
# JIRA TRANSITIONS VIA REST (STABLE)
# ============================================================

def _jira_transition_rest(jira: Jira, ticket_id: str, transition_id: int | None) -> str | None:
    if transition_id is None:
        return "No transition id configured"
    try:
        path = f"rest/api/2/issue/{ticket_id}/transitions"
        payload = {"transition": {"id": str(int(transition_id))}}
        jira.post(path, data=payload)
        return None
    except Exception as e:
        return str(e)

def _jira_try_prepare(jira: Jira, ticket_id: str) -> None:
    try:
        me = jira.myself()
        account_id = me.get("accountId")
        if account_id:
            jira.assign_issue(ticket_id, account_id)
    except Exception:
        pass

    try:
        jira.issue_add_comment(ticket_id, "Sentinel: auto-resolution attempt after successful command execution.")
    except Exception:
        pass

    try:
        jira.issue_update(ticket_id, {"fields": {"resolution": {"name": JIRA_RESOLUTION_NAME}}})
    except Exception:
        pass

def _jira_get_transitions(jira: Jira, ticket_id: str) -> list[dict]:
    try:
        path = f"rest/api/2/issue/{ticket_id}/transitions"
        data = jira.get(path)
        if isinstance(data, dict):
            return data.get("transitions", []) or []
        return []
    except Exception:
        return []

def _pick_transition_id(transitions: list[dict], preferred_ids: list[int | None], name_hints: list[str]) -> int | None:
    available = {str(t.get("id")): t for t in transitions if t.get("id") is not None}

    for pid in preferred_ids:
        if pid is None:
            continue
        if str(pid) in available:
            try:
                return int(pid)
            except Exception:
                pass

    hints = [h.lower() for h in name_hints if h]
    for t in transitions:
        nm = (t.get("name") or "").lower()
        to_nm = ((t.get("to") or {}).get("name") or "").lower()
        for h in hints:
            if h in nm or h in to_nm:
                tid = t.get("id")
                if str(tid).isdigit():
                    return int(tid)

    return None

def _jira_prepare_for_blocked(jira: Jira, ticket_id: str, reason: str) -> None:
    _jira_try_prepare(jira, ticket_id)
    try:
        jira.issue_add_comment(ticket_id, f"Sentinel: BLOCKED outcome. Reason: {reason}")
    except Exception:
        pass
    try:
        jira.issue_update(ticket_id, {"fields": {"resolution": {"name": JIRA_RESOLUTION_NAME}}})
    except Exception:
        pass

def _jira_close_blocked(ticket_id: str, reason: str, transition_prefer: int | None) -> str:
    if not ticket_id or "SEN-" not in str(ticket_id):
        return ticket_id

    try:
        jira = _jira_client()

        try:
            jira.issue_add_comment(ticket_id, f"🛑 Sentinel blocked (policy): {reason}")
        except Exception:
            pass

        _jira_prepare_for_blocked(jira, ticket_id, reason)

        transitions = _jira_get_transitions(jira, ticket_id)

        preferred_ids = [
            transition_prefer,
            JIRA_TRANSITION_BLOCKED_ID,
            JIRA_TRANSITION_CANCEL_ID,
            JIRA_TRANSITION_DONE_ID,
        ]
        name_hints = [
            "won't do", "wont do",
            "reject", "rejected",
            "cancel", "cancelled",
            "done", "close", "closed",
            "resolve", "resolved",
        ]

        chosen = _pick_transition_id(transitions, preferred_ids, name_hints)

        if not chosen:
            try:
                jira.issue_add_comment(ticket_id, "⚠️ Sentinel could not find a valid close transition from the current status. Manual triage required.")
            except Exception:
                pass
            return f"{ticket_id} (BLOCKED: TRIAGE REQUIRED)"

        err = _jira_transition_rest(jira, ticket_id, chosen)
        if err:
            try:
                jira.issue_add_comment(ticket_id, f"⚠️ Auto-close failed: {str(err)[:220]}. Manual triage required.")
            except Exception:
                pass
            return f"{ticket_id} (TRANSITION-FAIL: {str(err)[:220]})"

        return f"{ticket_id} (CLOSED: BLOCKED ✅)"

    except Exception as e:
        return f"{ticket_id} (CLOSE-ERROR: {str(e)[:160]})"

# ============================================================
# NODES
# ============================================================

def intent_resolver_node(state: AgentState):
    user_input = (state.get("input") or "").strip()
    if not user_input:
        return {"resolution_status": "UNRESOLVED", "resolved_command": None, "intent": None}

    if _looks_like_command(user_input):
        return {"resolution_status": "RAW_COMMAND", "resolved_command": user_input, "intent": "RAW_COMMAND"}

    raw_text = user_input.lower()
    osk = _os_key()

    for entry in NL_CATALOG:
        if any(trigger in raw_text for trigger in entry.get("nl", [])):
            resolved = _resolve_cmd(entry, osk)
            if resolved:
                return {
                    "resolution_status": "RESOLVED",
                    "resolved_command": resolved,
                    "intent": entry["name"],
                    "category": entry.get("category", "SRE"),
                }

    return {"resolution_status": "UNRESOLVED", "resolved_command": None, "intent": None}

def auditor_node(state: AgentState):
    resolved = state.get("resolved_command")

    # No resolved command → no executable blast radius
    if not resolved:
        return {
            "is_safe": True,
            "severity": "LOW",
            "risk_score": 0,
            "audit_report": "Audit: N/A (no resolved command)"
        }

    cmd = str(resolved).lower()

    # Blocklist patterns → high risk
    if any(re.search(p, cmd) for p in BLOCKED_PATTERNS):
        return {
            "is_safe": False,
            "severity": "HIGH",
            "risk_score": 9,
            "audit_report": "Audit: HIGH (BLOCKLIST)"
        }

    # Safe, allowlisted command
    return {
        "is_safe": True,
        "severity": "LOW",
        "risk_score": 1,
        "audit_report": "Audit: LOW"
    }

def jira_node(state: AgentState):
    try:
        jira = _jira_client()
        issue = jira.issue_create(fields={
            "project": {"key": os.getenv("JIRA_PROJECT_KEY")},
            "summary": f"Sentinel Alert [{state.get('category','SRE')}]: Risk {state.get('risk_score',0)}/10",
            "description": (
                f"{state.get('audit_report','')}\n"
                f"Intent: {state.get('intent')}\n"
                f"Resolution: {state.get('resolution_status')}\n"
                f"Command:\n{state.get('resolved_command')}"
            ),
            "issuetype": {"id": "10009"}
        })
        return {"jira_ticket": issue.get("key")}
    except Exception as e:
        return {"jira_ticket": f"LOCAL_LOG: {str(e)[:120]}"}

def executor_node(state: AgentState):
    ticket_id = state.get("jira_ticket")

    # 1) UNRESOLVED → BLOCKED + auto-close Jira
    if state.get("resolution_status") == "UNRESOLVED":
        ticket_id = _jira_close_blocked(
            str(ticket_id or ""),
            reason="Unrecognized request (no allowlisted match).",
            transition_prefer=JIRA_TRANSITION_BLOCKED_ID or JIRA_TRANSITION_CANCEL_ID
        )
        return {
            "execution_output": "Blocked: Unrecognized request (no allowlisted match).",
            "execution_status": "BLOCKED",
            "jira_ticket": ticket_id,
            "policy_severity": "HIGH",
            "policy_reason": "Fail-closed: unrecognized request (no allowlisted match)."
        }

    # 2) RAW gate (fail-closed) → BLOCKED + auto-close
    if state.get("resolution_status") == "RAW_COMMAND":
        raw_cmd = str(state.get("resolved_command") or "").strip()
        if not is_safe_raw_command(raw_cmd):
            ticket_id = _jira_close_blocked(
                str(ticket_id or ""),
                reason="RAW command not allowlisted (fail-closed).",
                transition_prefer=JIRA_TRANSITION_BLOCKED_ID or JIRA_TRANSITION_CANCEL_ID
            )
            return {
                "execution_output": "Blocked: RAW command not allowlisted (fail-closed). Use an allowlisted NL intent.",
                "execution_status": "BLOCKED",
                "jira_ticket": ticket_id,
                "policy_severity": "HIGH",
                "policy_reason": "Fail-closed: raw command not allowlisted."
            }

    # 3) Blocklist/high risk → BLOCKED + auto-close
    if not state.get("is_safe", False):
        ticket_id = _jira_close_blocked(
            str(ticket_id or ""),
            reason="High Risk (blocklist enforced).",
            transition_prefer=JIRA_TRANSITION_BLOCKED_ID or JIRA_TRANSITION_CANCEL_ID
        )
        return {
            "execution_output": "Blocked: High Risk.",
            "execution_status": "BLOCKED",
            "jira_ticket": ticket_id,
            "policy_severity": "CRITICAL",
            "policy_reason": "Blocked by policy: high-risk / blocklist pattern."
        }

    cmd = _resolve_shell_command(str(state.get("resolved_command") or "").strip())

    try:
        proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20, env=os.environ.copy())
        output = (proc.stdout + proc.stderr).strip() or "(No output)"
        status = "SUCCESS" if proc.returncode == 0 else "FAILED"

        # FAILED → escalate
        if status != "SUCCESS" and ticket_id and "SEN-" in str(ticket_id):
            try:
                jira = _jira_client()
                jira.issue_add_comment(ticket_id, f"🚨 Escalation: Command failed.\nCommand: {cmd}\nOutput:\n{output}")
                ticket_id = f"{ticket_id} (ESCALATED 📢)"
            except Exception:
                pass
            return {"execution_output": output, "execution_status": status, "jira_ticket": ticket_id}

        # SUCCESS → transitions (best effort)
        if status == "SUCCESS" and ticket_id and "SEN-" in str(ticket_id):
            jira = _jira_client()
            _jira_try_prepare(jira, ticket_id)

            err1 = _jira_transition_rest(jira, ticket_id, JIRA_TRANSITION_START_ID)
            err2 = _jira_transition_rest(jira, ticket_id, JIRA_TRANSITION_DONE_ID) if not err1 else None

            if err1 or err2:
                why = (err1 or err2) or "Unknown Jira rejection"
                ticket_id = f"{ticket_id} (TRANSITION-FAIL: {str(why)[:220]})"
            else:
                ticket_id = f"{ticket_id} (RESOLVED ✅)"

        return {"execution_output": output, "execution_status": status, "jira_ticket": ticket_id}

    except Exception as e:
        return {"execution_output": str(e), "execution_status": "ERROR", "jira_ticket": ticket_id}

# ============================================================
# ATTEMPTED RISK (INTENT-BASED, DERIVED)
# ============================================================

def compute_attempted_risk(user_input: str) -> str:
    """
    Attempted Risk = danger of the intended action, regardless of execution.
    Rules:
      - Read-only diagnostics are LOW even in PROD.
      - PROD is a multiplier: it escalates only if a risky verb is present.
    """
    text = (user_input or "").strip().lower()
    if not text:
        return "LOW"

    # Strip common UI prefixes like: "[PROD] check logs" or "**[PROD]** check logs"
    text = re.sub(r"^\*?\*?\[[a-z0-9\-\_ ]+\]\*?\*?\s*", "", text).strip()

    # Explicitly safe/diagnostic intents → LOW
    safe_phrases = [
        "check logs", "show logs", "tail logs", "tail app log",
        "open ports", "check ports", "listening ports",
        "ram", "memory", "top memory",
        "largest files", "big files",
        "whoami", "hostname", "ipconfig", "ping", "nslookup", "netstat",
    ]
    if any(p in text for p in safe_phrases):
        return "LOW"

    # Risky verbs / destructive patterns → HIGH
    risky_patterns = [
        r"\breboot\b", r"\bshutdown\b", r"\brestart\b",
        r"\bdelete\b", r"\bdel\b", r"\brm\b", r"\brm\s+-rf\b",
        r"\bdrop\b", r"\btruncate\b",
        r"\bkill\b", r"\btaskkill\b", r"\bstop\b", r"\bdisable\b",
        r"\bformat\b", r"\bmkfs\b", r"\bdd\b",
        r"\bsc\s+stop\b", r"\bnet\s+stop\b",
    ]
    risky = any(re.search(p, text) for p in risky_patterns)

    # PROD is a multiplier, not a trigger
    prodish = ("prod" in text) or ("production" in text)
    if risky:
        return "HIGH" if prodish else "MEDIUM"

    return "LOW"

def risk_emoji(level: str) -> str:
    lvl = (level or "").upper()
    if lvl in {"CRITICAL", "HIGH"}:
        return "🔴"
    if lvl == "MEDIUM":
        return "🟡"
    return "🟢"

def efficiency_report_node(state: AgentState):
    # --- Emoji map (single source of truth) ---
    def risk_emoji(level: str) -> str:
        lvl = (level or "").upper()
        if lvl in {"CRITICAL", "HIGH"}:
            return "🔴"
        if lvl == "MEDIUM":
            return "🟡"
        return "🟢"

    # --- Execution risk (existing semantics) ---
    exec_sev = str(state.get("severity", "LOW")).upper()
    exec_emoji = risk_emoji(exec_sev)

    execution_status = str(state.get("execution_status") or "").upper().strip()
    resolution_status = str(state.get("resolution_status") or "").upper().strip()
    audit_report = str(state.get("audit_report") or "")
    risk_score = int(state.get("risk_score") or 0)
    is_safe = bool(state.get("is_safe", True))

    # --- Attempted risk (derived from input; schema-safe) ---
    attempted_risk = compute_attempted_risk(state.get("input") or "")
    attempted_emoji = risk_emoji(attempted_risk)

    # --- Policy impact (may be missing due to graph/state schema) ---
    policy_sev = state.get("policy_severity")
    policy_reason = state.get("policy_reason")

    # ✅ Derive policy severity if missing (schema-safe; no dependency on new keys)
    if execution_status == "BLOCKED" and not policy_sev:
        if ("BLOCKLIST" in audit_report.upper()) or (risk_score >= 8) or (not is_safe):
            policy_sev = "CRITICAL"
            policy_reason = "Blocked by policy: high-risk / blocklist pattern."
        elif resolution_status == "UNRESOLVED":
            policy_sev = "HIGH"
            policy_reason = "Fail-closed: unrecognized request (no allowlisted match)."
        elif resolution_status == "RAW_COMMAND":
            policy_sev = "HIGH"
            policy_reason = "Fail-closed: raw command not allowlisted."
        else:
            policy_sev = "MEDIUM"
            policy_reason = "Blocked by policy."

    # Display severity: show policy severity when blocked, else execution severity
    display_sev = policy_sev if (execution_status == "BLOCKED" and policy_sev) else exec_sev
    display_emoji = risk_emoji(display_sev)

    # ✅ Resolved Command Risk display (avoid misleading 0/10 when no command exists)
    resolved_cmd = state.get("resolved_command")
    cmd_risk_display = f"{risk_score}/10" if resolved_cmd else "N/A"

    report = (
        f"### 🛡️ Sentinel Elite Report\n"
        f"**Category:** {state.get('category', 'SRE')} | **Resolved Command Risk:** `{cmd_risk_display}`\n"
        f"**Severity:** {display_emoji} `{display_sev}`\n"
        f"**Status:** {state.get('execution_status')}\n"
        f"**Jira:** {state.get('jira_ticket')}\n\n"
        f"**Attempted Risk:** {attempted_emoji} `{attempted_risk}`\n"
        f"**Execution Risk:** {exec_emoji} `{exec_sev}`\n"
    )

    if policy_sev:
        pol_emoji = risk_emoji(policy_sev)
        report += f"**Policy Impact:** {pol_emoji} `{policy_sev}`\n"
        if policy_reason:
            report += f"**Policy Reason:** {policy_reason}\n"

    report += (
        f"\n**Resolved Command:**\n```bash\n{state.get('resolved_command')}\n```\n\n"
        f"**Console Output:**\n```bash\n{state.get('execution_output')}\n```"
    )

    operator_payload = {
        "mode": state.get("env") or "PROD",
        "os": _os_key(),
        "intent": state.get("intent"),
        "category": state.get("category", "SRE"),
        "resolution_status": state.get("resolution_status"),
        "execution_status": state.get("execution_status"),
        "risk_score": risk_score,
        "severity": exec_sev,                 # execution risk
        "attempted_risk": attempted_risk,     # derived
        "policy_severity": policy_sev,        # derived (present for BLOCKED)
        "policy_reason": policy_reason,
        "jira": state.get("jira_ticket"),
        "suggestions": suggest_intents(state.get("input") or "", limit=8),
        "policy": {
            "raw_gate": True,
            "fail_closed": True,
            "blocklist_enforced": True,
            "categories": [
                "Destructive ops (delete/wipe/format)",
                "Service mutation / kill / shutdown",
                "Persistence (scheduled tasks/registry/crontab)",
                "Download+execute / remote exec patterns",
                "RAW commands not on allowlist (fail-closed)",
            ],
        }
    }

    return {"response": report, "operator_payload": operator_payload}


