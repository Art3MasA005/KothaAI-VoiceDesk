# Voice tuning, 2026-10-29

Synthetic customer (edge-tts voice) calling through LiveKit Cloud; worker, backend and the
test client all on one Windows machine in Bangladesh. Evidence, **not** the human-call gate:
the voice is clean and synthetic, and every external API is a long network hop away.

## Short opening sentence (prompt v2026-10-29.3)

3 calls each, same question, latency stored by the worker.

| | TTS first audio (median) | Voice-to-voice (median) |
| --- | --- | --- |
| Before: one long first sentence | 1,317 ms | 2,753 ms |
| After: 1-3 word opening ("দুঃখিত।") | 239 ms | 1,670 ms |

TTS waits for a whole sentence, so a very short first sentence starts speech sooner.
Remaining time: LLM first token ~950 ms, end of utterance ~400 ms.

## Barge-in and backchannel (`eval/voice_bargein.py`)

Agent reaction time is read from inside the worker (`agent/barge_in.py`): time from the customer
starting to speak until the agent leaves its speaking state. 3 reps per setting.

| Setting | Agent stops after customer speaks | Note |
| --- | --- | --- |
| vad, min duration 0.30 s | 307-398 ms | cannot beat the 0.30 s threshold itself |
| **vad, min duration 0.15 s (now default)** | **114-171 ms** | within the PRD's 300 ms |
| adaptive (LiveKit ML detector), 0.15 s | 328-576 ms | slower here, so not used |

Audio-gap measurement from the client side (700-1,170 ms) is unreliable: it includes the clip's
lead-in silence, network and playout, and a pause between two sentences looks like a stop.

## Known limitation: backchannels

A one-word "জি" while the agent is talking is transcribed as a new customer turn. The agent
pauses, then answers again: sometimes continuing the sentence, sometimes repeating it. Dropping
such turns is unsafe because "জি" also means "yes" (confirming an action), so the model decides
from context. To be judged in the 10 human test calls (PRD F1).

## STT language: why a real English-speaking test call failed

A human test call spoken in English produced Bangla-script gibberish ("আই want টু কনফার্ম মাই
অর্ডার") and lost every number. Deepgram was set to `language=bn`. Synthetic clips, Deepgram nova-3:

| Clip | `bn` | `multi` |
| --- | --- | --- |
| English sentence | transliterated into Bangla script | correct English |
| Bangla sentence | correct | mostly correct, once switched to Hindi script ("जी order") |
| Bangla digits, one by one | digits dropped or garbled | "এক 234" (a zero lost) |
| English digits, one by one | partly transliterated | one zero lost |

Neither setting handles numbers reliably, and `multi` does not list Bengali, so it leaks Hindi.
Decision for now: keep `bn` (callers are expected to speak Bangla) and give the browser call a
**typed-number box**: typed text reaches the agent as a customer turn (capped at 200 characters,
wrapped as untrusted data). Verified end to end: a typed "DB-10234 ... 0000" passed verify_caller.
Soniox (built for Bangla-English mixing) is the alternative if the 30 recorded clips show Deepgram
is not good enough; its account currently has no credit.

## Gemini Live vs Deepgram on spoken numbers

Same synthetic clips (Bangla sentences with numbers, spoken as English or Bangla number words):

| Said | Deepgram nova-3 (`bn`) | Gemini Live (`gemini-3.1-flash-live-preview`) |
| --- | --- | --- |
| "...ওয়ান টু ফাইভ টু ফাইভ... টু সিক্স টু সিক্স" | 2525 / 2626 (first digit lost) | 12525 / 2626 |
| "...এক শূন্য দুই তিন চার... শূন্য শূন্য শূন্য এক" | 1423 / শূন্য শূন্য | 10234 / 0001 |
| "...ডিবি ওয়ান জিরো টু ফোর ওয়ান" | ডিবি10 241 | DB10241 |

Current Gemini Live models answer only in audio (TEXT output is rejected), so in
`VOICE_MODE=gemini_live` Gemini's own voice replaces Sarvam. End to end, a synthetic caller saying
the numbers was heard exactly, verify_caller succeeded, and the agent confirmed in Bangla.
First audio after a plain question: ~2.1 s; after a tool call: ~6.4 s (the verify call itself took
~2.9 s from this machine to the Ireland database, and Gemini 3.1 waits for tool results).
