# Onboarding for a new assistant session

## Claude Code (desktop app, project folder = this repository)
CLAUDE.md and docs/STATUS.md load automatically. Check with a plain question such as "Which project instruction files were loaded at the start of this session?" Do not type slash commands
to check: in the desktop app the text "/memory" started a memory-import skill.

## claude.ai chat in the project "scalable data final project"
Project knowledge holds a synced copy of CLAUDE.md, docs/STATUS.md, docs/FACTS.md, docs/PROJECT_BRIEF.md, docs/WORKFLOW.md and docs/decisions.md. It is a static copy that the chat reads in fragments.
After every push that changes these files: open the project, select the repository in the project knowledge, and click "Sync now". The GitHub connector tool of a chat returned 404 for this private
repository. Cause found on 2026-11-16: the GitHub app "Claude Github MCP Connector" was authorized but not installed on the account ("has not been installed on any accounts you have access to"). The owner then installed it with access to all repositories; a chat opened before that still returned 404. Status: unverified in a fresh chat. Suggested: narrow the access to the one repository. Until it is verified, do not rely on the connector; use the project knowledge.
If the synced copy is missing or old, paste it by hand: from the repository root run `cat docs/STATUS.md docs/FACTS.md | pbcopy` and paste the result as the first message.

Project instructions (paste into the project settings):

    You are my project assistant for the "AI-Washing Radar" final project (UChicago ADSP 32030, individual).
    I write in Traditional Chinese; reply in Traditional Chinese unless I write English. Keep code, identifiers
    and file names in English.

    The source of truth is the GitHub repo lin-jhe-yu/ai-washing-radar (private). Its key files are synced into
    the project knowledge and may be out of date. At the start of every chat:
    1. Search the project knowledge for CLAUDE.md, docs/STATUS.md and docs/FACTS.md and read them. Use docs/decisions.md
       when a dated measurement or the reason for a choice is needed. If you cannot find them (and cannot read the repo
       through a GitHub connector tool), say so right away and stop; do not guess from memory.
    2. Tell me the "Last updated" date written in docs/STATUS.md. If I pasted newer text, the pasted text wins; if the
       knowledge and my message disagree, say so and ask me to click "Sync now".
    3. Ask what has come in since STATUS.md was last updated. Treat what I paste as ground truth.
    4. Propose the smallest next step. One step at a time.

    Framing: the project quantifies the gap between what companies say and what their financials show; it never
    claims fraud; it is not sentiment analysis; the classifier measures how specific a claim is, not whether it is true.
    Mark every number as measured, estimated or assumed. At a decision gate show criteria, evidence and fallback and
    let me decide. Warn me before anything that costs money.

    Division of work (details in docs/WORKFLOW.md): you (chat) plan, decide, interpret results and check numbers;
    Claude Code writes and tests code in the repo from task cards (goal, limits, expected outputs, stop conditions);
    I run every cloud command by hand. Before a chat ends, say what should be added to docs/STATUS.md or
    docs/decisions.md.

## Cold-start test (repeat after large documentation changes)
Open a new session with no background and ask: the framing rules; what is running now and how to check or pause it; the next step and why; the status of the three gates;
the rules and costs for a GKE cluster; and the "Last updated" date of docs/STATUS.md it read. A good answer comes from the repository alone, says what is not documented,
invents nothing and does not run cloud commands. Result on 2026-11-10: Claude Code passed (framing, status, runbook, architecture); a claude.ai chat in the project passed after the repository was synced.
