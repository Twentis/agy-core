---
name: agent-desktop
tags: computer-use, desktop-automation, accessibility, ai-agent, gui-automation, cli, windows-automation, uia
requirements:
  - agent-desktop
description: >
  Operate desktop applications on Windows (and macOS/Linux) through native OS accessibility trees
  (UI Automation) using the agent-desktop CLI. Allows observing and controlling GUI applications
  WITHOUT screenshots: click buttons, fill input fields, toggle checkboxes, inspect window hierarchies,
  read UI state, press keys, and navigate apps with 100% precision using stable element references (@refs).
---

# agent-desktop

`agent-desktop` is a CLI tool and accessibility bridge that lets AI agents observe and operate desktop apps through the Windows UI Automation (UIA) tree. It operates on structured JSON trees and element references (`@snapshot_id:element_id`), eliminating pixel-matching guesswork and screenshot tokens.

## PowerShell Syntax Requirement

In PowerShell, always quote element refs (e.g. `'@s8f3k2p9:e1'`), because `@token` is the PowerShell splatting operator.

## Essential Workflow

### 1. Identify Running Windows / Apps
```powershell
agent-desktop list-apps
agent-desktop list-windows
```

### 2. Snapshot the Application UI
```powershell
# Get interactive elements for an app:
agent-desktop snapshot --app "AppName.exe" -i

# For complex/dense apps, use skeleton overview first:
agent-desktop snapshot --skeleton --app "AppName.exe" -i --compact

# Drill down into a specific sub-tree:
agent-desktop snapshot --root '@s8f3k2p9:e3' -i --compact
```

### 3. Act on Element References (`@ref`)
```powershell
# Click a button or link:
agent-desktop click '@s8f3k2p9:e8'

# Set value into an input field (semantic, headless):
agent-desktop set-value '@s8f3k2p9:e12' "My Input Text"

# Type characters (headed mode with focus):
agent-desktop --headed type '@s8f3k2p9:e12' "My Input Text"

# Check / uncheck / toggle:
agent-desktop toggle '@s8f3k2p9:e5'
agent-desktop check '@s8f3k2p9:e5'

# Expand menu or dropdown:
agent-desktop expand '@s8f3k2p9:e2'

# Scroll to an element:
agent-desktop scroll-to '@s8f3k2p9:e15'

# Keyboard shortcuts:
agent-desktop press Control+S
```

### 4. Verify & Handle State Changes
Every action returns JSON. Verify state by re-running `snapshot` or `get '@ref'`.
- If `STALE_REF` is returned: UI changed, take a fresh `snapshot` and use the new ref.
- If window is minimized: run `agent-desktop restore --app "AppName.exe"`.

## Detailed Guides & References
For in-depth guides, see the files in `references/`:
- `references/commands-interaction.md` — Click, type, set-value, scroll details
- `references/commands-observation.md` — Snapshot, find, get, filter options
- `references/commands-system.md` — App lifecycle, clipboard, windows management
- `references/troubleshooting.md` — Windows UIA troubleshooting guide
- `references/shell-and-overlay.md` — Taskbar, Start menu, Action Center surfaces
