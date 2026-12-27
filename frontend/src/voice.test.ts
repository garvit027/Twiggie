import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useUI } from "./api";
import { useVoice } from "./voice";

const onReplyRef = { current: null as null | ((text: string | null) => void) };
vi.mock("./chat", () => ({ useGenie: () => ({ onReplyRef }) }));

class Mic {
  static current: Mic;
  onstart!: () => void;
  onend!: () => void;
  onresult!: (event: unknown) => void;
  onerror!: (event: { error: string }) => void;
  start() {
    Mic.current = this;
    this.onstart();
  }
  stop = vi.fn();
  abort = vi.fn();
  result(text: string, isFinal = true) {
    this.onresult({ results: [{ isFinal, 0: { transcript: text } }] });
  }
}

function setup(draft = "Show") {
  const onDraft = vi.fn();
  vi.stubGlobal("webkitSpeechRecognition", Mic);
  const { result } = renderHook(() => useVoice(draft, onDraft));
  return { result, onDraft };
}
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useUI.setState({ notice: null });
});

it("leaves typing available on browsers without speech input or output", () => {
  const { result, onDraft } = setup();
  vi.stubGlobal("webkitSpeechRecognition", undefined);
  vi.stubGlobal("speechSynthesis", undefined);
  act(result.current.toggleInput);
  expect(result.current.status).toBe("");
  expect(useUI.getState().notice?.text).toContain(
    "doesn’t support voice input",
  );
  act(result.current.toggleOutput);
  expect(result.current.readAloud).toBe(false);
  expect(useUI.getState().notice?.text).toContain(
    "doesn’t support speech output",
  );
  expect(onDraft).not.toHaveBeenCalled();
});

it("discards failed, stale and interim transcripts and appends final text once", () => {
  const { result, onDraft } = setup();
  act(result.current.toggleInput);
  const stale = Mic.current;
  act(() => stale.onerror({ error: "not-allowed" }));
  expect(useUI.getState().notice?.text).toContain("Microphone access denied");
  expect(result.current.status).toBe("");
  act(result.current.toggleInput);
  act(() => {
    stale.result("Confirm order");
    stale.onend();
    Mic.current.result("Confirm order", false);
    Mic.current.onend();
  });
  expect(onDraft).not.toHaveBeenCalled();
  act(result.current.toggleInput);
  act(() => {
    Mic.current.result("dishes");
    Mic.current.result("dishes");
    Mic.current.onend();
  });
  expect(onDraft).toHaveBeenCalledExactlyOnceWith("Show dishes");
});

it("aborts on thread changes and ignores late results", () => {
  const { result, onDraft } = setup();
  act(result.current.toggleInput);
  act(() => onReplyRef.current?.(null));
  expect(Mic.current.abort).toHaveBeenCalledOnce();
  expect(result.current.status).toBe("");
  act(() => {
    Mic.current.result("Confirm order");
    Mic.current.onend();
  });
  expect(onDraft).not.toHaveBeenCalled();
});

it("recovers after a lost end event without truncating a restriction", () => {
  vi.useFakeTimers();
  const { result, onDraft } = setup("x".repeat(1998));
  act(result.current.toggleInput);
  act(result.current.toggleInput);
  expect(Mic.current.stop).toHaveBeenCalledOnce();
  act(() => vi.advanceTimersByTime(5000));
  expect(result.current.status).toBe("");
  expect(Mic.current.abort).toHaveBeenCalledOnce();
  act(result.current.toggleInput);
  act(() => {
    Mic.current.result("no peanuts");
    Mic.current.onend();
  });
  expect(onDraft).not.toHaveBeenCalled();
  expect(useUI.getState().notice?.text).toContain("too long");
});

it("keeps markup inert and resets the toggle when the speech engine fails", () => {
  const { result } = setup();
  const speak = vi.fn();
  vi.stubGlobal("speechSynthesis", { speak, cancel: vi.fn() });
  vi.stubGlobal(
    "SpeechSynthesisUtterance",
    class {
      constructor(public text: string) {}
    },
  );
  act(result.current.toggleOutput);
  act(() => onReplyRef.current?.("<speak>Show dishes</speak>"));
  expect(speak).toHaveBeenCalledOnce();
  const spoken = speak.mock.calls[0]![0];
  expect(spoken.text).not.toContain("<");
  act(() => spoken.onerror());
  expect(result.current.readAloud).toBe(false);
  expect(useUI.getState().notice?.error).toBe(true);
});

it("keeps chat usable if browser audio devices disappear during cleanup", () => {
  const { result } = setup();
  const unavailable = () => {
    throw new Error("Device disconnected");
  };
  vi.stubGlobal("speechSynthesis", { speak: vi.fn(), cancel: unavailable });
  vi.stubGlobal("SpeechSynthesisUtterance", class {});
  act(result.current.toggleOutput);
  act(() => onReplyRef.current?.("Your cart is empty."));
  act(() => onReplyRef.current?.(null));
  expect(useUI.getState().notice?.text).toContain("sound controls");
  act(result.current.toggleInput);
  Mic.current.abort.mockImplementation(unavailable);
  act(() => onReplyRef.current?.(null));
  expect(result.current.status).toBe("");
  expect(useUI.getState().notice?.text).toContain("microphone controls");
});
