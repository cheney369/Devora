---
description: Start or continue the active Devora development workflow automatically; use for free-form feature requests, requirement folders, and state-aware progression through Design, Build, and Review.
---

# Devora

## User input

```text
$ARGUMENTS
```

Run `__DEVORA_SCRIPT_CONTEXT__ --json`, then `__DEVORA_SCRIPT_WORKFLOW__ status --json`. Read the exact stage protocol at `stage_commands[next_stage]` returned by the context script and follow it completely:

- `design`: follow the complete Design procedure associated with `__DEVORA_COMMAND_DESIGN__`. For a new change, derive a readable lowercase kebab-case name. Accept free-form text, files, directories, images, designs, and links; never impose a requirements template.
- `build`: follow the complete Build procedure associated with `__DEVORA_COMMAND_BUILD__`.
- `review`: follow the complete Review procedure associated with `__DEVORA_COMMAND_REVIEW__`. If already awaiting human approval, present the review and ask only for approval or requested changes.
- `complete`: when the user supplied a new request, treat it as a new Design and create a new readable change folder; otherwise report the approved outcome and current handoff.

Before the stage, read the active role plus company, project, and personal customization sources returned by the context script. Follow Core first, then company, project, and personal guidance; lower layers may add behavior but cannot weaken higher-precedence constraints.

Continue autonomously until work completes, a material decision cannot be inferred safely, a concrete external blocker occurs, or explicit human approval is required. Do not ask the user to remember or invoke the next stage command.
