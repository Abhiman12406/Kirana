"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { synthesizeVoiceAudio, type LanguageCode } from "@/lib/api";
import { getErrorMessage, getSpeechLocale } from "@/lib/format";

function speakWithBrowserFallback(text: string, lang: LanguageCode): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  const locale = getSpeechLocale(lang);
  utterance.lang = locale;

  const voices = window.speechSynthesis.getVoices();
  const exactVoice = voices.find(
    (v) => v.lang.toLowerCase() === locale.toLowerCase()
  );
  const prefixVoice = voices.find((v) =>
    v.lang.toLowerCase().startsWith(lang.toLowerCase())
  );
  utterance.voice = exactVoice ?? prefixVoice ?? null;
  window.speechSynthesis.speak(utterance);
}

export function useVoicePlayback() {
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);
  const [voiceProvider, setVoiceProvider] = useState<
    "bhashini_api" | "browser_fallback" | null
  >(null);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const stop = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingKey(null);
  }, []);

  useEffect(() => {
    return () => {
      stop();
    };
  }, [stop]);

  const speak = useCallback(
    async (key: string, text: string, targetLanguage: LanguageCode) => {
      const trimmed = text.trim();
      if (!trimmed) return;

      if (speakingKey === key) {
        stop();
        return;
      }

      stop();
      setVoiceError(null);
      setSpeakingKey(key);

      try {
        const resp = await synthesizeVoiceAudio({
          text: trimmed,
          target_language: targetLanguage,
        });
        setVoiceProvider(resp.provider);

        if (resp.audio_base64) {
          const audio = new Audio(
            `data:${resp.mime_type || "audio/wav"};base64,${resp.audio_base64}`
          );
          audioRef.current = audio;
          audio.onended = () => {
            if (audioRef.current === audio) {
              audioRef.current = null;
              setSpeakingKey(null);
            }
          };
          audio.onerror = () => {
            if (audioRef.current === audio) {
              audioRef.current = null;
              setSpeakingKey(null);
              setVoiceError("Failed to play Bhashini WAV audio.");
            }
          };
          await audio.play();
          return;
        }

        speakWithBrowserFallback(resp.spoken_text || trimmed, targetLanguage);
        setSpeakingKey(null);
      } catch (err) {
        setVoiceError(getErrorMessage(err, "Voice synthesis request failed."));
        setSpeakingKey(null);
      }
    },
    [speakingKey, stop]
  );

  return {
    speakingKey,
    voiceProvider,
    voiceError,
    speak,
    stop,
  };
}
