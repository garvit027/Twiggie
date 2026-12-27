import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { notify, useUI } from "./api";

const stages = [
  "placed",
  "accepted",
  "preparing",
  "out_for_delivery",
  "delivered",
  "cancelled",
];

// Event IDs are PostgreSQL bigints. Keep them lossless across native and manual reconnects.
export function subscribe(
  refresh: (status?: string) => void,
  expired: () => void,
  checkSession: () => void,
) {
  let cursor: bigint | undefined;
  let source: EventSource;
  let timer: number | undefined;
  let delay = 1500;
  function stop() {
    clearTimeout(timer);
    source.close();
  }
  function connect() {
    const after = cursor === undefined ? "" : "?after=" + cursor;
    const socket = new EventSource("/api/orders/events" + after);
    source = socket;
    socket.addEventListener("tracking_ready", (event) => {
      if (!/^\d+$/.test(event.lastEventId)) return;
      const id = BigInt(event.lastEventId);
      if (cursor === undefined || id > cursor) cursor = id;
      delay = 1500;
      // Close the snapshot/subscribe race and repair any missing history.
      refresh();
    });
    socket.addEventListener("order_status", (event) => {
      if (!/^\d+$/.test(event.lastEventId)) return;
      const id = BigInt(event.lastEventId);
      if (cursor !== undefined && id <= cursor) return;
      let data;
      try {
        data = JSON.parse(event.data);
      } catch {
        refresh();
        return;
      }
      if (
        data?.event_id !== event.lastEventId ||
        !stages.includes(data.status) ||
        typeof data.order_id !== "string"
      ) {
        refresh();
        return;
      }
      cursor = id;
      refresh(data.status);
      if (!useUI.getState().notice?.error)
        notify(
          "Order #" +
            data.order_id.slice(0, 8) +
            " · " +
            data.status.replaceAll("_", " "),
        );
    });
    socket.addEventListener("session_expired", () => {
      stop();
      expired();
    });
    socket.onerror = () => {
      // Native reconnects send Last-Event-ID. A terminal HTTP error needs a new connection.
      if (socket.readyState !== EventSource.CLOSED) return;
      checkSession();
      timer = window.setTimeout(connect, delay);
      delay = Math.min(30000, delay * 2);
    };
  }
  connect();
  return stop;
}

export function useOrderStream() {
  const client = useQueryClient();
  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    return subscribe(
      (status) => {
        void client.invalidateQueries({ queryKey: ["orders"] });
        if (!status || status === "delivered") {
          void client.invalidateQueries({ queryKey: ["preferences"] });
          void client.invalidateQueries({ queryKey: ["picks"] });
        }
      },
      () => window.dispatchEvent(new Event("session-ended")),
      () => void client.invalidateQueries({ queryKey: ["me"] }),
    );
  }, [client]);
}
