-- 0005_voice_latency: voice-to-voice latency per turn, the PRD's headline metric (Section 11).
-- Measured from the customer's end of speech to the agent's first audio. The stage columns
-- (eou_ms, stt_ms, llm_ttft_ms, tts_ttfb_ms) explain where the time went; this is the total.

alter table transcripts add column v2v_ms int check (v2v_ms is null or v2v_ms >= 0);
