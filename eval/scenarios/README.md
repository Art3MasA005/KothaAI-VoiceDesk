# M6 customer scenarios

`build_catalog.py` is the source for the 50 individual YAML scenarios. Regenerate them with
`python eval/scenarios/build_catalog.py`; review the YAML diff before committing. The catalog has
20 order, 15 FAQ, 10 COD and 5 handoff cases in Bangla, English and Banglish.

Each scenario has a persona and a goal written from the customer's side, the scripted opening
line(s) in `turns`, optional `facts` the customer may use (for example a new address), and
`max_turns` (default 4, at most 8). The assertions say what the shop must do: `required_tools`,
`forbidden_tools`, `expect_card`, `confirm_action` and `expected_order_status`.

`python eval/run_eval.py --validate` checks the catalog offline. The normal command runs the real
agent against a disposable, seeded PostgreSQL database (one reset per scenario). After the
opening line, a simulated customer model (`EVAL_CUSTOMER_MODEL`) plays the persona until its goal
is met, a read-back card appears or `max_turns` is reached. For `confirm_action` cases the runner
presses the chat Confirm button; it never confirms by itself otherwise. A judge model
(`EVAL_JUDGE_MODEL`) rates language match, politeness and brevity only; tool calls and order
state are asserted from the database and the audit log.

- `--only OR01,FQ01` limits a trial run.
- `--scripted` sends only the scripted lines, with no customer model and no judge.

Reports go to `eval/results/<date>-customer-scenarios[-scripted][-ids].md` with the gate
(task completion ≥ 85%), unauthorized state changes (real writes only; refused attempts are
listed as task failures), judge results, per-scenario rows, every conversation and the
OpenRouter spend. No OTP email or background notification is delivered. Twelve cases use the
shared agent's voice-text path and the others use chat. This catalog does not measure
microphone input, audio latency or speech quality.
