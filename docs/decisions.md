# Decisions and deviations from the PRD

Each entry says what changed, why, and what evidence it rests on. Numbers come from
`eval/results/`; nothing here is estimated.

## 2026-10-29 · Voice: Gemini Live speech-to-speech is the default (`VOICE_MODE=gemini_live`)

**PRD said:** a cascaded pipeline (STT, then LLM, then TTS); speech-to-speech models were rejected
as "Bangla quality uncertain, harder to debug".

**Changed because:** in human test calls the cascaded pipeline failed at the one thing
verification depends on: numbers. Callers say order numbers as English words inside Bangla
sentences ("ওয়ান জিরো টু ফোর ওয়ান"); Deepgram (Bangla mode) dropped or merged digits, and its
multilingual mode leaks Hindi script. On the same clips Gemini Live heard every number exactly
(`eval/results/2026-10-29-voice-tuning.md`), and the project owner confirmed it in live calls.

**What stays the same:** the backend decides everything. Tools, verification, two-step commit,
audit log and session scoping are unchanged; both sides of the conversation are still stored as
text, so transcripts and debugging work as before.

**Costs and risks:**
- Gemini Live answers only in audio, so the Sarvam voice is not used in this mode.
- Customer speech reaches the model as audio, so it cannot be wrapped as untrusted text; prompt
  injection defence rests on the backend (as the PRD intends), and M3's red-team suite must cover
  this mode.
- Google free-tier limits and data terms apply; the models are labelled preview.
- Tool calls block the model until they return, and no filler line can be spoken.

**Way back:** `VOICE_MODE=pipeline` restores Deepgram + OpenRouter LLM + Sarvam, fully supported.

## 2026-10-29 · STT: Deepgram instead of Soniox (pipeline mode)

Soniox (the PRD's primary) has no free credit left on the account (HTTP 402), so the
Soniox-vs-Deepgram benchmark was not run. Deepgram nova-3 is the pipeline STT.

## 2026-10-29 · TTS: Sarvam bulbul:v3, speaker `shubh` (pipeline mode)

Chosen by ear from a listening page of 15 voices (`eval/tts_samples.py`) over edge-tts and other
Sarvam voices.

## 2026-10-29 · Typed numbers during voice calls

The voice page can send typed text to the agent (LiveKit `lk.chat`), a reliable path for order
numbers when speech recognition fails. Typed text is capped at 200 characters and treated as
untrusted customer input, like speech.

## 2026-10-29 · Smaller deviations

- Prompts live in `agent_core/prompts/` (CLAUDE.md rule 13), not `agent/prompts/` as the PRD tree shows.
- The verification lockout (S10) was built in M1, not M3.
- `transcripts.v2v_ms` was added: the PRD's headline metric deserved its own column.
- LLM: `google/gemini-3.1-flash-lite` via OpenRouter, chosen by benchmark
  (`eval/results/2026-10-29-llm-benchmark.md`); used by chat and by pipeline-mode voice.
