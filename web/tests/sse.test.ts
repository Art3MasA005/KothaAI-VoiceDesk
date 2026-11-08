import { test } from "node:test";
import assert from "node:assert/strict";
import { readEvents } from "../src/lib/sse.ts";
test("streaming Bangla survives byte boundaries, CRLF splits, and multiple events", async () => {
  const bytes = new TextEncoder().encode(
    'event: token\r\ndata: {"text":"হ্যালো"}\r\n\r\nevent: confirm\ndata: {"action_id":"123","summary_bn":"বদলাব?"}\n\nevent: done\ndata: {"text":"শেষ"}\n\n',
  );
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
  const result = [];
  for await (const event of readEvents(stream)) result.push(event);
  assert.deepEqual(
    result.map((e) => e.event),
    ["token", "confirm", "done"],
  );
  assert.equal(result[0].data.text, "হ্যালো");
  assert.equal(result[1].data.summary_bn, "বদলাব?");
});
