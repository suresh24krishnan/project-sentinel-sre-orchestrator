# 🛡️ Sentinel Elite — Governed SRE Orchestration & Policy Enforcement Plane

**Sentinel Elite** is a **Tier-0 SRE governance and self-healing control plane** that enforces policy **before execution**, not after.

Unlike copilots or chat-based automation tools, Sentinel does **not** blindly execute instructions.  
It deterministically resolves intent, applies governance, blocks unsafe actions, and produces **auditable, enterprise-grade outcomes**.

This repository contains a **production-ready reference implementation**, not a demo.

---

## 🚨 Why Sentinel Exists

Modern SRE tooling struggles with:
- Unsafe “AI-suggested” commands
- Post-execution governance (too late)
- No separation between intent risk and execution risk
- Weak audit trails

**Sentinel Elite solves this by enforcing a fail-closed control plane** that governs *intent*, *execution*, and *policy* as separate concerns.

---

## 🧠 Core Design Principles

- **Fail-Closed by Default**  
  Unknown or unsafe requests are blocked automatically.

- **Intent ≠ Execution**  
  Attempted actions are evaluated independently from executed commands.

- **Deterministic Governance**  
  No probabilistic execution. Only allowlisted runbooks may run.

- **Pre-Execution Policy Enforcement**  
  Governance happens *before* system mutation.

- **Enterprise Auditability**  
  Every action produces a Jira artifact with clear status and reasoning.

---

## 🧩 Architecture Overview

Sentinel processes requests through a deterministic pipeline:

1. **Intent Resolution**  
   Natural language is mapped to allowlisted runbooks.

2. **Audit & Risk Classification**  
   Commands are evaluated for blast radius and safety.

3. **Policy Enforcement (Fail-Closed)**  
   Unsafe or unknown actions are blocked.

4. **Execution (If Allowed)**  
   Only vetted commands run.

5. **ITSM Integration**  
   Jira tickets are created, updated, and auto-resolved.

---

## 📊 Multi-Dimensional Risk Model

Sentinel intentionally separates risk into **four independent dimensions**:

| Risk Dimension | Meaning |
|---------------|--------|
| **Attempted Risk** | How dangerous the *intent* was |
| **Resolved Command Risk** | Blast radius of the resolved command |
| **Execution Risk** | What actually executed |
| **Policy Impact** | Severity of governance enforcement |

Example (blocked request):

Attempted Risk: 🔴 HIGH
Resolved Command Risk: N/A
Execution Risk: 🟢 LOW
Policy Impact: 🔴 HIGH

yaml
Copy code

This prevents misleading interpretations like “blocked == failure”.

---

## 🛑 What Sentinel Will Block (By Design)

Sentinel **explicitly blocks**:

- Destructive operations (delete, wipe, format)
- Service mutation (shutdown, kill, reboot)
- Persistence creation (cron, registry, scheduled tasks)
- Download-and-execute patterns
- Raw shell commands not on the allowlist
- Unknown or unrecognized intent

Blocked actions are **successfully governed events**, not failures.

---

## 🧾 Jira Integration (ITSM-Native)

Sentinel integrates directly with Jira to provide:

- Automatic issue creation
- Status transitions for:
  - SUCCESS
  - FAILED
  - BLOCKED (policy enforced)
- Auto-closure on successful remediation
- Human-readable audit context

This makes Sentinel compatible with existing SOC / SRE workflows.

---

## 🖥️ User Interface

The Streamlit UI provides:

- Live runbook suggestions
- Editable draft input with typeahead
- Real-time operator telemetry
- Clear policy explanations
- Audit history and CSV export

This UI is **operator-grade**, not chat-toy-grade.

---

## 🚀 Deployment

Sentinel is designed to run as a **Docker-based control plane**.

### Supported Environments
- Local Docker
- Hugging Face Spaces (Docker)
- Internal enterprise platforms

### Environment Configuration
Secrets are injected via environment variables (never committed):

- `JIRA_URL`
- `JIRA_EMAIL`
- `JIRA_API_TOKEN`
- `JIRA_PROJECT_KEY`
- Jira transition IDs

---

## 📦 Repository Structure

sentinel-elite-sre-orchestrator/
├─ app.py # Streamlit control plane UI
├─ app/
│ ├─ graph.py # LangGraph orchestration
│ ├─ nodes.py # Policy, audit, execution nodes
│ └─ state.py # Typed state contract
├─ Dockerfile
├─ requirements.txt
└─ README.md

yaml
Copy code

---

## 🧠 What This Is (and Is Not)

### ✅ This **IS**
- A governed SRE orchestration plane
- A reference architecture for AI-assisted operations
- A production-credible governance system

### ❌ This is **NOT**
- A generic chatbot
- An autonomous executor
- A demo or proof-of-concept

---

## 🔒 Status

**Version:** v1.0  
**State:** Locked production baseline  
**Change policy:** Core logic frozen — extensions only

---

## 👤 Author

**Suresh Krishnan**  
Enterprise Architecture • AI Governance • SRE Control Planes

---

## 📜 License

Internal / Portfolio reference implementation.  
Not intended for unrestricted commercial reuse without attribution.