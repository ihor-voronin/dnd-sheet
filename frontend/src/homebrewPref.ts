/**
 * Галочка «Показати homebrew»: без неї майстер і підвищення рівня показують лише книги dnd, і сервер
 * каталог homebrew не питає (рішення власника — не засмічувати списки). Вибір живе в браузері гравця,
 * тож поставлена раз галочка лишається на всіх кроках.
 */
import { useSyncExternalStore } from "react";

const KEY = "dnd.homebrew.shown";
const listeners = new Set<() => void>();

export function homebrewShown(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setHomebrewShown(value: boolean): void {
  try {
    if (value) window.localStorage.setItem(KEY, "1");
    else window.localStorage.removeItem(KEY);
  } catch {
    // Без localStorage галочка діє до перезавантаження сторінки — не страшно.
  }
  listeners.forEach((listener) => listener());
}

/** `?homebrew=1` до адрес кроків і підвищення рівня, коли галочку поставлено. */
export function withHomebrew(url: string): string {
  return homebrewShown() ? `${url}${url.includes("?") ? "&" : "?"}homebrew=1` : url;
}

export function useHomebrewShown(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    homebrewShown,
    () => false,
  );
}
