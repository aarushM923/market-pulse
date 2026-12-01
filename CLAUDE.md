# Project rules
- This project is Market Pulse. The full spec is in SPEC.md. Read it before doing anything and follow its section 0.
- Python 3.11 for the backend, TypeScript for the frontend. Type hints everywhere.
- Every calculation has a unit test with a hand-checked expected value.
- Tests never call the real FRED API, the Fed website, or an LLM. Use saved fixtures and fakes.
- Secrets live only in .env, which is in .gitignore. Commit .env.example with names and no values.
- Small commits with plain English messages. No emoji, no decorative symbols. Push after every commit.
- Never add Claude as a co-author, never add Co-Authored-By lines or "Generated with Claude Code", and never mention Claude in commit messages or pull requests.
- Ask me before anything that costs money beyond the LLM budget in SPEC.md section 12, and before deleting files.
- I am new to Python and the terminal. Explain each command in one line before running it, and comment non-obvious code. I need to explain every part of this project in an interview.
