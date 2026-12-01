-- 0006_tool_call_result_summary: the audit log keeps each call's result.
-- Only a whitelisted summary per tool is stored (e.g. which KB documents were used, whether
-- verification passed), never addresses or other customer data: viewers can read this table.

alter table tool_calls add column result_summary jsonb;
