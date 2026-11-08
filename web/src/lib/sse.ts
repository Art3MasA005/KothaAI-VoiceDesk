export type StreamEvent = { event: string; data: Record<string, unknown> };
export async function* readEvents(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<StreamEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      // Keep CRLF intact across chunk boundaries by parsing complete delimiters first.
      let match: RegExpExecArray | null;
      while ((match = /\r?\n\r?\n/.exec(buffer))) {
        const block = buffer.slice(0, match.index);
        buffer = buffer.slice(match.index + match[0].length);
        const lines = block.split(/\r?\n/);
        const event =
          lines
            .find((l) => l.startsWith("event:"))
            ?.slice(6)
            .trim() || "message";
        const data = lines
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5).trimStart())
          .join("\n");
        if (data) yield { event, data: JSON.parse(data) };
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
}
