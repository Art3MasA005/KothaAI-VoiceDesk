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
