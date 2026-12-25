import type { GenieEvent, Preview } from "./api";

export interface Step {
  name: string;
  arguments: Record<string, unknown>;
  ok?: boolean; // not set while the tool is running
  summary?: string;
}

/** One message in the chat, with everything Genie did while writing it. */
export interface Turn {
  role: "user" | "assistant" | "update";
  text: string;
  steps: Step[];
  understood?: string;
  missing?: string[];
  preview?: Preview;
  error?: string;
}

export function addEvent(turn: Turn, event: GenieEvent): Turn {
  switch (event.type) {
    case "understood":
      return { ...turn, understood: event.understood, missing: event.missing };
    case "text":
      return { ...turn, text: turn.text + event.text };
    case "tool_call":
      return { ...turn, steps: [...turn.steps, { name: event.name, arguments: event.arguments }] };
    case "tool_result":
      return {
        ...turn,
        steps: turn.steps.map((step, i) =>
          i === turn.steps.length - 1 ? { ...step, ok: event.ok, summary: event.summary } : step,
        ),
      };
    case "preview":
      return { ...turn, preview: event.preview };
    case "cart":
      return { ...turn, preview: undefined }; // the cart changed, so an older preview no longer counts
    case "error":
      return { ...turn, error: event.message };
    default:
      return turn;
  }
}
