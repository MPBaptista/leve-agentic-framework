# leve-agentic-framework

This repository provides a "high-autonomy" agentic framework for Pi.dev + Ollama, tailored for advanced orchestration.

## 📋 Prerequisites

Before running the framework, ensure the following are configured:
* **llama-server**: Must be installed and available in your system `PATH`.
* **Model Directory**: Your `.gguf` models should be located in `~/models` (or as configured during setup).

## 🚀 The "Zero-Friction" Setup

Instead of manually managing sub-agents, this framework uses a **Magnetic Orchestrator Skill** designed to be automatically triggered by your model.

### 1. One-Click Launch (Recommended)

This is the "True One-Click" experience. It handles setup, starts your models, and launches Pi.

```bash
cd .
./start-framework.command
```

**What this does:**
- Checks if your models are mapped. If not, it runs the setup.
- Starts `llama.cpp` with multi-model support.
- Launches `pi`.
- Cleans up everything when you exit.

### 2. Global Installation (Manual)

If you want to install the skills and templates globally without the full launcher:

```bash
cd .
./setup.sh --global
```

**Pro Tip: True Autonomy**
To make Pi start in Orchestrator mode *automatically* without even typing `/go`, add this alias to your `.zshrc` or `.bashrc`:
`alias pi-pro='pi /skill:orchestrator'`

---

## 🛠️ Capabilities

### 🧠 The Orchestrator
The core "brain" that uses **Plan-Act-Verify** to manage tasks. It automatically delegates to:
*   `test-engineer`: For debugging and testing.
*   `doc-architect`: For documentation.

### ⚡ Quick Commands
*   `/go <goal>`: The "Emergency Button" to force Orchestrator mode.
*   `/refactor <file>`: Clean up code immediately.
