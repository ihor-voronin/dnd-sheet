/**
 * Вибір для ефектів із `choose` (лист, підвищення рівня, майстер): свої значення гравця поруч зі списком.
 * Мову «будь-яку» можна вписати свою (рішення власника, 2026-12-02).
 */
import { useState } from "react";

/** Варіанти разом зі своїми значеннями гравця, яких у списку немає («мова духа»). */
export function withOwnValues(options: string[], picked: string[]): string[] {
  return [...options, ...picked.filter((value) => !options.includes(value))];
}

/** Додати обране до вибору: один варіант — замість, кілька — до `count` останніх. */
export function pickValue(current: string[], value: string, count: number): string[] {
  if (current.includes(value)) return current.filter((item) => item !== value);
  return count === 1 ? [value] : [...current, value].slice(-count);
}

/** «Інша мова…»: свій текст поруч зі списком, коли мова «будь-яка» (вирішення власника — вписати свою мову). */
export function OwnValueInput({ disabled, onAdd }: { disabled?: boolean; onAdd: (value: string) => void }) {
  const [own, setOwn] = useState("");
  const add = () => {
    const value = own.trim().slice(0, 60);
    if (!value) return;
    onAdd(value);
    setOwn("");
  };
  return (
    <span className="effect-choice__own">
      <input
        value={own}
        maxLength={60}
        placeholder="Інша мова…"
        aria-label="Інша мова"
        disabled={disabled}
        onChange={(event) => setOwn(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          add();
        }}
      />{" "}
      <button type="button" className="button button--small" disabled={disabled || !own.trim()} onClick={add}>
        Додати
      </button>
    </span>
  );
}
