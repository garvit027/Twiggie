import { useEffect, useRef, useState } from "react";
import { notify } from "./api";
import { useGenie } from "./chat";

// TypeScript supplies the recognition events, but not the browser-specific constructor.
type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onstart(): void;
  onresult(event: SpeechRecognitionEvent): void;
  onerror(event: SpeechRecognitionErrorEvent): void;
  onend(): void;
};

function inputError(code: SpeechRecognitionErrorCode) {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone access denied. Check browser permissions or type instead.";
    case "no-speech":
      return "No speech detected. Try again or type your message.";
    case "network":
      return "Voice input couldn’t connect. Check your network or type instead.";
    default:
      return "Voice input is unavailable. Type your message instead.";
  }
}

function startInput(
  status: (message: string) => void,
  finish: (words: string, error?: string) => void,
) {
  const browser = window as Window & {
    SpeechRecognition?: new () => Recognition;
    webkitSpeechRecognition?: new () => Recognition;
  };
  const Recognizer =
    browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
  if (!Recognizer) {
    notify(
      "Your browser doesn’t support voice input. Type your request instead.",
      true,
    );
    return null;
  }
  const mic = new Recognizer();
  mic.lang = "en-IN";
  mic.continuous = false;
  mic.interimResults = false;
  let timer: number | undefined;
  let words = "";
  let closed = false;
  function close(error?: string) {
    if (closed) return;
    closed = true;
    clearTimeout(timer);
    finish(words, error);
  }
  function abort() {
    if (closed) return;
    closed = true;
    clearTimeout(timer);
    try {
      mic.abort();
    } catch {
      notify(
        "Check your browser’s microphone controls. Dictation was discarded.",
        true,
      );
    }
  }
  mic.onstart = () => {
    if (!closed && !timer) status("Listening… Stop when you finish.");
  };
  mic.onresult = ({ results }) => {
    // Results contain the whole session. Never append an interim or duplicate fragment.
    words = Array.from(results)
      .filter((result) => result.isFinal)
      .map((result) => result[0]?.transcript)
      .join(" ")
      .trim();
  };
  mic.onerror = ({ error }) => close(inputError(error));
  mic.onend = () => close(words ? undefined : inputError("no-speech"));
  status("Waiting for microphone access…");
  mic.start();
  if (closed) return null;
  return {
    abort,
    stop() {
      if (closed || timer) return;
      status("Finishing transcription…");
      timer = window.setTimeout(() => {
        abort();
        finish("", "Transcription timed out. Try again or type your message.");
      }, 5000);
      mic.stop();
    },
  };
}

export function useVoice(draft: string, onDraft: (text: string) => void) {
  const { onReplyRef } = useGenie();
  const [status, setStatus] = useState("");
  const [readAloud, setReadAloud] = useState(false);
  const capture = useRef<ReturnType<typeof startInput>>(null);
  const output = useRef<SpeechSynthesisUtterance | null>(null);

  function stopOutput() {
    if (!output.current) return;
    output.current = null;
    try {
      window.speechSynthesis.cancel();
    } catch {
      // An unavailable audio device must never block a typed turn or navigation.
      notify("Couldn’t stop audio. Check your browser’s sound controls.", true);
    }
  }

  useEffect(() => {
    function cancel() {
      stopOutput();
      capture.current?.abort();
      capture.current = null;
      setStatus("");
    }
    function hide() {
      if (document.hidden) cancel();
    }
    function failed() {
      output.current = null;
      setReadAloud(false);
      notify("Couldn’t read this reply aloud. Speech output is off.", true);
    }
    onReplyRef.current = (text) => {
      if (text === null) return cancel();
      if (!readAloud || document.hidden || capture.current) return;
      try {
        stopOutput();
        // Some synthesis engines parse SSML. Keep catalogue text inert.
        const speech = new SpeechSynthesisUtterance(text.replace(/[<>]/g, " "));
        speech.lang = "en-IN";
        speech.onerror = () => {
          if (output.current === speech) failed();
        };
        speech.onend = () => {
          if (output.current === speech) output.current = null;
        };
        output.current = speech;
        window.speechSynthesis.speak(speech);
      } catch {
        failed();
      }
    };
    document.addEventListener("visibilitychange", hide);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      onReplyRef.current = null;
      cancel();
    };
  }, [onReplyRef, readAloud]);

  function toggleOutput() {
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
      notify("Your browser doesn’t support speech output.", true);
      return;
    }
    if (readAloud) stopOutput();
    setReadAloud(!readAloud);
  }

  function toggleInput() {
    try {
      if (capture.current) {
        capture.current.stop();
        return;
      }
      stopOutput();
      capture.current = startInput(setStatus, (words, error) => {
        capture.current = null;
        setStatus("");
        if (error) return notify(error, true);
        const text = (draft + " " + words).trim();
        // Silently truncating a budget or an exclusion could change its meaning.
        if (text.length > 2000)
          return notify(
            "Dictation too long. Shorten your message and try again.",
            true,
          );
        onDraft(text);
      });
    } catch {
      capture.current?.abort();
      capture.current = null;
      setStatus("");
      notify("Microphone unavailable. Type your message instead.", true);
    }
  }
  return { status, readAloud, toggleInput, toggleOutput };
}
