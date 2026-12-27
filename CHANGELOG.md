# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.3] - 2026-12-27

### Changed

- The dropdown is now a lightweight host popover so the menu stays compact (Queue / Steer / Interrupt labels only) and Interrupt carries its hint as a hover tooltip instead of widening the menu.

## [1.1.2] - 2026-12-27

### Changed

- Refined the Interrupt menu hint to `stop the turn · discard unfinished reply`, matching OpenCode's plain verb-first wording and stating the actual behavior (stop the current turn, discard its unfinished reply).

## [1.1.1] - 2026-12-27

### Added

- Hover tooltip on the composer trigger (`Per-chat delivery`) so the per-conversation scope is visible before opening the menu.
- A short muted hint on the Interrupt row inside the dropdown (`stop · hide partial output`); Queue and Steer stay unannotated.

## [1.1.0] - 2026-12-27

### Added

- **Live global follow-up layer:** while a turn is running, the window half reads Desktop's **Settings › General › Follow-up behavior** (`steer` or `queue`) through `Composer.Delivery()` and reports it to the server half with the `setFollowup` RPC. Untouched conversations and new conversations follow this global value, and the dropdown label shows the effective mode.
- **Per-conversation override:** picking Queue, Steer, or Interrupt in the composer dropdown stores an explicit choice for that conversation only. It stays pinned when the global setting changes, while untouched conversations keep following the global default.
- `tests/gui.test.cjs`: window-half unit tests for live global follow-up sync, explicit picks, optimistic rollback, signal subscriptions, and polling lifecycle.

### Changed

- Keyboard behavior is derived from the live global value, so Enter and Ctrl+Enter keep their preset meaning under both global `steer` and global `queue`:
  - **Queue:** Enter queues, Ctrl+Enter steers once.
  - **Steer:** Enter steers, Ctrl+Enter queues once.
  - **Interrupt:** Enter interrupts and keeps the turn's AI output out of model context, Ctrl+Enter steers once without interrupting or discarding.
- `options.followup` was removed. No plugin configuration is needed, and nothing has to be kept in sync with Desktop Settings.
- README split into `README.md` (English) and `README.zh-CN.md` (简体中文). Both lead with the two core values: a true Interrupt third mode, and per-conversation delivery choice.
- The isolated E2E suite was expanded to 20 checks, including global `queue` behavior for all three modes, pinned versus untouched sessions, and restart persistence.

### Fixed

- Untouched conversations no longer display a hardcoded default when the global setting is `queue`.
- Changing Desktop's global follow-up setting no longer inverts Enter and Ctrl+Enter in conversations with an explicit mode.

## [1.0.0] - 2026-12-27

### Added

- Initial release.
- Composer toolbar dropdown (`composer.toolbar`) with Queue, Steer, and Interrupt, styled after the native Build picker trigger.
- True Interrupt mode: stops the running turn immediately with `ctx.session.interrupt({ resume: false })` and filters that turn's AI output (text, reasoning, tool calls and results) out of the model context while keeping user messages, chat history, and files on disk.
- Ctrl+Enter one-off alternate delivery without changing the dropdown; Esc/Stop followed by Enter in Interrupt mode also hides the aborted turn's output.
- Per-session storage in server KV, cross-directory support, `session.move` support, and an isolated wire-level E2E suite.

[1.1.3]: https://github.com/samueliuu/opencode-interrupt/releases/tag/v1.1.3
[1.1.2]: https://github.com/samueliuu/opencode-interrupt/releases/tag/v1.1.2
[1.1.1]: https://github.com/samueliuu/opencode-interrupt/releases/tag/v1.1.1
[1.1.0]: https://github.com/samueliuu/opencode-interrupt/releases/tag/v1.1.0
[1.0.0]: https://github.com/samueliuu/opencode-interrupt/releases/tag/v1.0.0
