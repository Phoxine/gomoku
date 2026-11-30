---
name: modern-web-guidance
description: Consult Google's Modern Web Guidance when implementing or reviewing Gomoku's browser UI, including HTML semantics, CSS layout, keyboard interaction, dialogs, accessibility, and browser compatibility.
---

# Modern Web Guidance

Use this skill for browser behavior and Web Platform choices. Backend-only game rules, database changes, and delivery tooling are outside its scope.

1. From the worktree root on a host with Node.js 22 or later, search for one generic Web Platform capability. Use a focused English query and omit repository details, identifiers, and secrets.

   ```sh
   DISABLE_TELEMETRY=1 npx --yes modern-web-guidance@1.0.2 search "restore modal dialog focus"
   ```

2. Select the relevant guide by its description and pass its ID to `retrieve`. Read the full guide, including the file reported by the CLI if output is written to a temporary file.

   ```sh
   DISABLE_TELEMETRY=1 npx --yes modern-web-guidance@1.0.2 retrieve dialog
   ```

3. Apply the relevant advice to the existing Django templates, CSS, and vanilla JavaScript. Honor explicit browser requirements and otherwise use Baseline Widely available. For newer features, check compatibility and preserve essential interactions through progressive enhancement or the guide's fallback. Keep changes within the requested scope.
4. Run the existing [Node interaction suite](../../../scripts/tests/game_web_interactions_test.js) for changed browser behavior. Verify native dialog, focus, or layout behavior using a real browser. In the handoff, name the guide used and the behavior verified.

The first CLI run may download the pinned package. If it is cached and network access is unavailable, add `--offline` after `npx`. If the CLI remains unavailable, consult the [official guide catalog](https://developer.chrome.com/docs/modern-web-guidance/guides) and disclose which path you used.
