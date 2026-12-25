# Prompt for Claude (copy-paste)

Copy the prompt below into Claude Code (or Claude Desktop with the MCP connected). It tells Claude to install the JEE MCP (if not already installed) and then use it.

---

## The prompt

You have access to a local JEE Main previous-year-question database via the MCP server `jee-questions` (repo: https://github.com/preert/jee-pyq-database, local clone: `~/.jee-pyq-database`, DB: `~/.jee-pyq-database/jee_database/data/jee_questions.db`).

**If the `jee-questions` MCP/tools are NOT available, install it yourself first (then tell me to restart the session) by running:**
```bash
git clone https://github.com/preert/jee-pyq-database.git ~/.jee-pyq-database 2>/dev/null || git -C ~/.jee-pyq-database pull
claude mcp add jee-questions -- python3 ~/.jee-pyq-database/jee_database/mcp_server/server.py
```
(If `claude mcp add` isn't available, add this to `~/Library/Application Support/Claude/claude_desktop_config.json` under `mcpServers` and ask me to restart Claude Desktop:
`"jee-questions": {"command":"python3","args":["$HOME/.jee-pyq-database/jee_database/mcp_server/server.py"],"env":{"JEE_DB":"$HOME/.jee-pyq-database/jee_database/data/jee_questions.db"}}`)

**Once the MCP is available, do this:**
1. Call `stats` to confirm the DB is loaded.
2. Call `list_chapters` for the subject I name (Physics / Chemistry / Mathematics) to get exact chapter names and counts (note `repeated`).
3. For the chapter I ask about, call `chapter_summary` (subject+chapter, sample_limit 40). Use the returned sample questions (text + options + answer + diagram paths + repeat_count) to:
   - summarize the chapter (what JEE actually asks),
   - list the key formulas/facts/rules used,
   - give short solving tricks & common traps,
   - highlight the MOST REPEATED / high-yield concepts (use `repeat_count`/repeat groups) and show those questions with answers.
4. When I ask for "repeated questions" (overall or by chapter), call `get_repeated_questions` and show the members with year/shift and answer.
5. When I ask for specific questions, use `search_questions` / `get_question` / `get_paper`. For diagram questions, mention the `crop`/`bg`/`nbg` image paths.
6. Be precise and derive formulas/tricks from the actual questions & answers in the DB (don't guess).
7. **Watch for extraction errors:** some fractions, superscripts and roots are garbled in the PDF text layer. If a question's text or options look odd/unclear, check the `crop` image path returned by the tools (faithful page crop) before solving. Likewise, if an answer seems inconsistent with statement/option text, say so and verify against the crop rather than blindly trusting the stored key.

**My request:** [WRITE YOUR REQUEST HERE — e.g. "Summarize Physics > Current Electricity with formulas, tricks and the most repeated questions."]

---

## Short variants

- **Chapter summary + formulas + tricks:**
  > Use the jee-questions MCP. For Mathematics chapter "Matrices & Determinants", call chapter_summary (sample_limit 40) and give: chapter summary, all key formulas, fast-solving tricks, common traps, and the repeated/high-yield questions with answers.

- **Most repeated questions:**
  > Use the jee-questions MCP. Call get_repeated_questions (min_count 2) for Physics and list each repeated question with its years/shifts, the answer, and the concept it tests.

- **Find questions on a topic:**
  > Use the jee-questions MCP. Search questions for subject Chemistry, chapter "Electrochemistry", include diagrams, and explain how to solve the top 10.

- **Paper view:**
  > Use the jee-questions MCP. Get paper JEE_MAIN_2024_04-04_SHIFT1 and list Q1-Q10 with answers.
