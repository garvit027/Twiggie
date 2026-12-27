import { afterEach, expect, it, vi } from "vitest";
import { subscribe } from "./tracking";
import { useUI } from "./api";

class Connection extends EventTarget {
  static CLOSED = 2;
  static latest: Connection;
  readyState = 1;
  close = vi.fn();
  onerror!: () => void;
  url: string;
  constructor(url: string) {
    super();
    this.url = url;
    Connection.latest = this;
  }
  send(event: string, id: string) {
    this.dispatchEvent(
      new MessageEvent(event, {
        lastEventId: id,
        data: JSON.stringify({
          event_id: id,
          order_id: "abc",
          status: "accepted",
        }),
      }),
    );
  }
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useUI.setState({ notice: null });
});

it("resumes from a lossless cursor, ignores repeats and closes on expiry", () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Connection);
  const refresh = vi.fn(),
    expired = vi.fn(),
    check = vi.fn();
  subscribe(refresh, expired, check);
  const first = Connection.latest;
  first.send("tracking_ready", "9007199254740992");
  first.send("order_status", "9007199254740993");
  const notification = useUI.getState().notice;
  expect(notification?.text).toContain("accepted");
  first.send("order_status", "9007199254740993");
  first.send("order_status", "9007199254740992");
  expect(refresh).toHaveBeenCalledTimes(2);
  expect(useUI.getState().notice).toBe(notification);
  first.readyState = 2;
  first.onerror();
  expect(check).toHaveBeenCalledOnce();
  vi.advanceTimersByTime(1500);
  const second = Connection.latest;
  expect(second.url).toBe("/api/orders/events?after=9007199254740993");
  second.send("session_expired", "9007199254740993");
  expect(expired).toHaveBeenCalledOnce();
  expect(second.close).toHaveBeenCalledOnce();
});

it("leaves native recovery in place and cleans up when signed out", () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Connection);
  const stop = subscribe(vi.fn(), vi.fn(), vi.fn());
  const source = Connection.latest;
  source.readyState = 0;
  source.onerror();
  vi.advanceTimersByTime(30000);
  expect(Connection.latest).toBe(source);
  source.readyState = 2;
  source.onerror();
  stop();
  vi.advanceTimersByTime(30000);
  expect(Connection.latest).toBe(source);
  expect(source.close).toHaveBeenCalledOnce();
});
