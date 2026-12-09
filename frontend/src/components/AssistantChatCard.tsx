"use client";

import { useEffect, useRef, useState } from "react";
import { Bot, Mic, MicOff, Send } from "lucide-react";
import {
  sendAgentChat,
  transcribeVoiceAudio,
  type AgentChatResponse,
  type AgentTopologyResponse,
  type LanguageCode,
} from "@/lib/api";
import { getErrorMessage, getSpeechLocale } from "@/lib/format";

interface AssistantChatCardProps {
  topology: AgentTopologyResponse | null;
}

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  text: string;
  meta?: {
    provider: string;
    model: string;
    toolCalls: AgentChatResponse["tool_calls"];
  };
}

interface BrowserSpeechRecognitionEvent {
  results: ArrayLike<ArrayLike<{ transcript: string }>>;
}

interface BrowserSpeechRecognition {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: BrowserSpeechRecognitionEvent) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type BrowserSpeechRecognitionConstructor = new () => BrowserSpeechRecognition;

const MAX_AUDIO_CLIP_BYTES = 2_800_000;

const QUICK_PROMPTS = [
  "Check SUP-004 and PO-2026-104 status",
  "Show week-1 batch summary and budget status",
  "बजट और नकद बैलेंस बताओ",
  "SUP-002 आणि PO-2026-102 तपासा",
];

function bytesToBase64(bytes: Uint8Array): string {
  const chunkSize = 0x8000;
  const parts: string[] = [];
  for (let i = 0; i < bytes.length; i += chunkSize) {
    parts.push(String.fromCharCode(...bytes.subarray(i, i + chunkSize)));
  }
  return btoa(parts.join(""));
}

export function AssistantChatCard({ topology }: AssistantChatCardProps) {
  const [chatInput, setChatInput] = useState("");
  const [voiceLang, setVoiceLang] = useState<LanguageCode>("hi");
  const [isListening, setIsListening] = useState(false);
  const [chatSessionId, setChatSessionId] = useState<string | undefined>(
    undefined
  );
  const [chatTurns, setChatTurns] = useState<ChatTurn[]>([]);
  const [isSendingChat, setIsSendingChat] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const audioUploadInputRef = useRef<HTMLInputElement | null>(null);
  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const nextTurnSeqRef = useRef(1);

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
      recognitionRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (chatTurns.length > 0) {
      feedEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [chatTurns.length]);

  const handleToggleVoiceMic = () => {
    if (isListening) {
      recognitionRef.current?.stop();
      setIsListening(false);
      return;
    }
    setChatError(null);

    const win = window as Window & {
      SpeechRecognition?: BrowserSpeechRecognitionConstructor;
      webkitSpeechRecognition?: BrowserSpeechRecognitionConstructor;
    };
    const SpeechRec = win.SpeechRecognition ?? win.webkitSpeechRecognition;

    if (!SpeechRec) {
      audioUploadInputRef.current?.click();
      return;
    }

    const recognition = new SpeechRec();
    recognition.lang = getSpeechLocale(voiceLang);
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript?.trim() ?? "";
      if (transcript) {
        setChatInput(transcript);
      }
    };
    recognition.onerror = (event) => {
      setChatError(
        `Voice capture error (${event.error ?? "unavailable"}). You can also type in HI/MR/EN.`
      );
      setIsListening(false);
    };
    recognition.onend = () => {
      setIsListening(false);
      recognitionRef.current = null;
    };

    recognitionRef.current = recognition;
    setIsListening(true);
    recognition.start();
  };

  const handleAudioClipUpload = async (file: File) => {
    setChatError(null);
    if (file.size > MAX_AUDIO_CLIP_BYTES) {
      setChatError(
        "Audio clip exceeds 2.8 MB limit. Please record a shorter clip."
      );
      return;
    }
    try {
      const buffer = await file.arrayBuffer();
      const audioBase64 = bytesToBase64(new Uint8Array(buffer));
      const ext = file.name.split(".").pop()?.toLowerCase();
      const audioFormat: "wav" | "webm" | "mp3" | "ogg" =
        ext === "webm" || ext === "mp3" || ext === "ogg" ? ext : "wav";
      const resp = await transcribeVoiceAudio({
        audio_base64: audioBase64,
        source_language: voiceLang,
        audio_format: audioFormat,
      });
      if (resp.transcript) {
        setChatInput(resp.transcript);
      } else {
        setChatError(
          "Bhashini ASR key is not configured for audio files; use Chrome/Edge mic or type in HI/MR/EN."
        );
      }
    } catch (err) {
      setChatError(getErrorMessage(err, "Failed to transcribe voice audio."));
    }
  };

  const submitChatQuery = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || isSendingChat) return;
    setIsSendingChat(true);
    setChatError(null);
    const userSeq = nextTurnSeqRef.current++;
    const userTurn: ChatTurn = {
      id: `user-${userSeq}`,
      role: "user",
      text: trimmed,
    };
    setChatTurns((prev) => [...prev, userTurn]);
    setChatInput("");

    try {
      const resp = await sendAgentChat(trimmed, chatSessionId);
      setChatSessionId(resp.session_id);
      const assistantSeq = nextTurnSeqRef.current++;
      setChatTurns((prev) => [
        ...prev,
        {
          id: `assistant-${assistantSeq}`,
          role: "assistant",
          text: resp.reply,
          meta: {
            provider: resp.provider,
            model: resp.model,
            toolCalls: resp.tool_calls,
          },
        },
      ]);
    } catch (err) {
      setChatError(getErrorMessage(err, "Failed to query assistant agent."));
    } finally {
      setIsSendingChat(false);
    }
  };

  return (
    <section
      aria-labelledby="assistant-agent-heading"
      className="flex min-w-0 flex-col bg-transparent"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-teal-500/10 text-[var(--accent-primary)]">
            <Bot className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <h3
              id="assistant-agent-heading"
              className="text-[15px] font-semibold text-[var(--ink-primary)]"
            >
              Read-only ledger assistant
            </h3>
            <p className="text-[12px] text-[var(--ink-secondary)]">
              Ask about suppliers, POs, budget status, or translations in EN, हिंदी, or मराठी
            </p>
          </div>
        </div>
        <span className="rounded-full border border-[var(--border-hairline)] bg-white/70 px-2.5 py-0.5 text-[12px] font-medium text-[var(--ink-secondary)]">
          {topology?.llm_configured ? topology.model : "Local tool router"}
        </span>
      </div>

      {/* Quick Prompts */}
      <div className="border-b border-[var(--border-hairline)] bg-white/30 px-5 py-3">
        <p className="mb-2 text-[12px] font-medium text-[var(--ink-secondary)]">
          Sample operator queries
        </p>
        <div className="flex flex-wrap gap-2">
          {QUICK_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              disabled={isSendingChat}
              onClick={() => void submitChatQuery(prompt)}
              className="rounded-xl border border-[var(--border-hairline)] bg-white/85 px-3 py-1.5 text-[12px] font-medium text-[var(--ink-primary)] transition-colors duration-150 ease-out hover:border-[var(--border-strong)] hover:bg-white disabled:opacity-50"
            >
              {prompt}
            </button>
          ))}
        </div>
      </div>

      {/* Conversation Feed */}
      <div className="subtle-scroll flex min-h-[210px] max-h-[360px] flex-1 flex-col gap-3 overflow-y-auto px-5 py-4">
        {chatTurns.length === 0 ? (
          <div className="my-auto text-center text-[13px] text-[var(--ink-secondary)]">
            Pick a sample query above or ask in English, हिंदी, or मराठी below.
          </div>
        ) : (
          chatTurns.map((turn) => (
            <div
              key={turn.id}
              className={`max-w-[90%] rounded-2xl border px-4 py-3 text-[13px] sm:max-w-[82%] ${
                turn.role === "user"
                  ? "self-end border-teal-200/80 bg-teal-50/80 text-[var(--ink-primary)]"
                  : "self-start border-[var(--border-hairline)] bg-white/80 text-[var(--ink-primary)]"
              }`}
            >
              <div className="mb-1 flex items-center justify-between gap-3 text-[11px] font-semibold uppercase tracking-wide text-[var(--ink-secondary)]">
                <span>
                  {turn.role === "user" ? "Shop owner" : "KiranaPay assistant"}
                </span>
                {turn.meta && (
                  <span className="normal-case tracking-normal font-medium text-[var(--accent-primary)]">
                    {turn.meta.provider}
                  </span>
                )}
              </div>
              <p className="leading-relaxed text-[var(--ink-primary)]">
                {turn.text}
              </p>

              {turn.meta && turn.meta.toolCalls.length > 0 && (
                <details className="mt-2">
                  <summary className="cursor-pointer text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]">
                    Tool calls ({turn.meta.toolCalls.length})
                  </summary>
                  <ul className="mt-1.5 space-y-1 border-l-2 border-[var(--border-hairline)] pl-3 text-[12px] text-[var(--ink-secondary)]">
                    {turn.meta.toolCalls.map((tc, idx) => (
                      <li key={`${turn.id}-tc-${idx}`} className="tabular-nums">
                        <span className="font-semibold text-[var(--accent-primary)]">
                          {tc.name}
                        </span>
                        <span>({JSON.stringify(tc.args)})</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          ))
        )}
        <div ref={feedEndRef} />
      </div>

      {chatError && (
        <div
          role="alert"
          className="mx-5 mb-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-[13px] text-rose-900"
        >
          {chatError}
        </div>
      )}

      {/* Responsive Chat Input Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submitChatQuery(chatInput);
        }}
        className="flex flex-col gap-2 border-t border-[var(--border-hairline)] bg-white/40 p-4 sm:flex-row sm:items-center"
      >
        <div className="flex shrink-0 items-center gap-2">
          <select
            value={voiceLang}
            onChange={(e) => setVoiceLang(e.target.value as LanguageCode)}
            aria-label="Voice input language"
            disabled={isSendingChat || isListening}
            className="rounded-xl border border-[var(--border-strong)] bg-white px-2.5 py-2 text-[13px] font-semibold text-[var(--ink-primary)]"
          >
            <option value="hi">HI</option>
            <option value="mr">MR</option>
            <option value="en">EN</option>
          </select>
          <input
            ref={audioUploadInputRef}
            type="file"
            accept="audio/*,.wav,.webm,.mp3,.ogg"
            className="hidden"
            onChange={(e) => {
              const selected = e.target.files?.[0];
              if (selected) void handleAudioClipUpload(selected);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={handleToggleVoiceMic}
            disabled={isSendingChat}
            title={`Speak in ${voiceLang.toUpperCase()}`}
            aria-label={isListening ? "Stop voice input" : "Start voice input"}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-[13px] font-semibold transition-colors duration-150 ease-out ${
              isListening
                ? "border-rose-300 bg-rose-50 text-rose-800"
                : "border-[var(--border-strong)] bg-white text-[var(--ink-primary)] hover:bg-[var(--bg-subtle)]"
            } disabled:opacity-50`}
          >
            {isListening ? (
              <MicOff className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <Mic
                className="h-3.5 w-3.5 text-[var(--accent-primary)]"
                aria-hidden="true"
              />
            )}
            <span>{isListening ? "Listening..." : "Speak"}</span>
          </button>
        </div>

        <div className="flex min-w-0 flex-1 items-center gap-2">
          <input
            type="text"
            value={chatInput}
            onChange={(e) => setChatInput(e.target.value)}
            placeholder="Ask in EN, हिंदी, or मराठी (e.g., बजट बताओ)..."
            aria-label="Assistant chat message"
            disabled={isSendingChat}
            className="min-w-0 flex-1 rounded-xl border border-[var(--border-strong)] bg-white px-3.5 py-2 text-[13px] text-[var(--ink-primary)] placeholder:text-slate-400"
          />
          <button
            type="submit"
            disabled={isSendingChat || !chatInput.trim()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[var(--accent-primary)] px-4 py-2 text-[13px] font-semibold text-white shadow-sm transition-colors duration-150 ease-out hover:bg-[var(--accent-primary-hover)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" aria-hidden="true" />
            {isSendingChat ? "Running..." : "Send"}
          </button>
        </div>
      </form>
    </section>
  );
}
