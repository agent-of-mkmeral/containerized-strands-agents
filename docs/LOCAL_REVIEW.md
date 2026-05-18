# Local Review Workflow

> "I have a remote review agent, but I don't want to do back-and-forth.
>  I want to review locally and fix before pushing."

This guide walks through using `containerized-strands-agents` to run review,
adversarial-testing, and quality skills **on your own machine** — exposed as an
MCP server so any MCP-aware editor (Kiro, Claude Code, Continue, Goose, etc.)
can drive them.

## Why local?

The remote review agent (`/strands review` in `strands-agents/devtools`) is great
for first-pass review on opened PRs. But when you're iterating, the round-trip is:

```
push → wait for CI → wait for agent → read comments → fix → push → ...
```

When you're in a "fix it now" loop, that's painful. Instead, with this repo:

```
review locally → see findings in your editor → fix → push (clean) → done
```

The same skills used by the remote agent run inside a container next to your
working tree. Your editor (via MCP) can chat with the container, ask it to
review the local diff, fetch a remote PR for review, or run adversarial tests —
all without round-tripping through GitHub Actions.

## How it works

```
┌────────────────────────┐        ┌──────────────────────┐
│  Editor (Kiro / Claude │   MCP  │  containerized-      │
│  Code / Continue …)    │ ─────► │  strands-agents      │
│                        │        │  (this repo, server) │
└────────────────────────┘        └──────────┬───────────┘
                                             │ Docker
                                             ▼
                                  ┌──────────────────────┐
                                  │ Container per agent  │
                                  │  • Strands Agent     │
                                  │  • skills/ (mounted) │
                                  │  • workspace/        │
                                  └──────────────────────┘
```

Skills (`skills/task-code-quality`, `skills/task-implementer`, …) come from the
same source as the remote `strands-coder` agent, so behaviour is consistent.

## Setup

### 1. Install

```bash
pip install -e .[webui]
# or just the MCP server:
pip install -e .
```

The Docker image is built on first use.

### 2. Configure your editor

#### Kiro / Cursor / Continue

Add to `~/.kiro/settings/mcp.json` (or your editor's MCP config):

```json
{
  "mcpServers": {
    "csa": {
      "command": "containerized-strands-agents-server",
      "env": {
        "CONTAINERIZED_AGENTS_GITHUB_TOKEN": "github_pat_xxxx",
        "CONTAINERIZED_AGENTS_SKILLS": "/path/to/your/skills",
        "AWS_PROFILE": "default"
      }
    }
  }
}
```

#### Claude Code / Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "csa": {
      "command": "containerized-strands-agents-server",
      "env": {
        "CONTAINERIZED_AGENTS_GITHUB_TOKEN": "github_pat_xxxx"
      }
    }
  }
}
```

`CONTAINERIZED_AGENTS_SKILLS` is optional — defaults to the bundled `skills/`
directory inside the package.

### 3. Drive it from your editor

In your editor's chat:

```
csa: send_message agent="reviewer" \
  message="Review https://github.com/strands-agents/sdk-python/pull/2042 \
           using task-code-quality. Write findings to ./REVIEW.md, \
           do NOT post to GitHub."
```

The agent will:

1. Activate the `task-code-quality` skill.
2. Clone the PR locally (in `data/agents/reviewer/workspace/`).
3. Read the diff, run adversarial tests, etc.
4. Write a structured review to `REVIEW.md`.

You read it, fix, push — no GitHub round trip.

## CLI shortcut: `csa review`

For one-shot reviews without Docker / MCP, use the CLI directly:

```bash
containerized-strands-agents review \
  https://github.com/strands-agents/sdk-python/pull/2042
```

With extra context:

```bash
containerized-strands-agents review \
  https://github.com/strands-agents/sdk-python/pull/2042 \
  --extra "Pay extra attention to the streaming code path"
```

The agent runs in your shell (no Docker), workspace defaults to
`./review-data/<owner>-<repo>-<num>/`, and the review is written to `REVIEW.md`
inside that workspace.

## Available skills

| Skill | Purpose |
|-------|---------|
| `task-code-quality` | Unified PR review — code review + adversarial testing + test critique |
| `task-implementer` | Implement issues with TDD |
| `task-research` | Codebase / issue / PR investigation, no code changes |
| `task-doc-writer` | Documentation updates |
| `task-long-form-writer` | Design docs, proposals, gist-style write-ups |
| `task-release-notes` | Release notes from merged PRs |

The container loads `skills/` (or whatever `CONTAINERIZED_AGENTS_SKILLS` points
at) every time the agent boots, so you can edit skills locally and the next agent
run picks up the change — no rebuild needed.

## Tips

- **Don't post to GitHub.** When reviewing locally, always include "do NOT post
  to GitHub" in your prompt. The skills default to posting; you want a local
  artifact (`REVIEW.md`) that you can edit / discard.

- **Reuse the agent.** Send follow-up messages to the same agent ID
  (`reviewer`) — it keeps session history, so "now adversarially test the
  `streaming.py` changes you flagged" works without context loss.

- **Bring your own skills.** Drop new `SKILL.md` files into your skills
  directory (or pass `CONTAINERIZED_AGENTS_SKILLS=/your/path`). The agent picks
  them up automatically.

- **Snapshot and share.** Use `csa snapshot` to zip a review workspace for
  another reviewer, or to attach to a PR comment as evidence.

## Bringing in new skills from `strands-coder`

Skills in this repo are kept in sync with the autonomous `strands-coder` agent
(GitHub Actions). To pull updated skills:

```bash
# clone strands-coder and sync skills/
git clone https://github.com/agent-of-mkmeral/strands-coder-private /tmp/sc
rsync -a --delete /tmp/sc/skills/ skills/
git add skills/ && git commit -m "chore: sync skills from strands-coder"
```

Or override at runtime:

```bash
export CONTAINERIZED_AGENTS_SKILLS=/path/to/strands-coder-private/skills
containerized-strands-agents-server
```
