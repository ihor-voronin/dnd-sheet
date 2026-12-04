/** Трекери кампанії: числа, яких немає в правилах PHB.
 *
 * Забруднення в Drakkenheim, вплив у фракціях, побожність у Theros, честь з DMG,
 * дні простою, хвилини факела — або свій трекер. Лист тримає число в межах,
 * показує поточний рівень доріжки з текстом майстра і повертає значення на
 * відпочинку, якщо так задано. Інших чисел листа трекер не змінює.
 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { fetchTrackerPresets } from "../../api";
import type { SheetTracker, TrackerDefinition, TrackerKind, TrackerLevel, TrackerPreset } from "../wizard/types";

import { NumberField, Pips } from "./editing";
import { RuleText } from "./panels";

/** Межі значення на сервері: «без межі» — це просто дуже далеко. */
const LOWEST = -9999;
const HIGHEST = 99999;
/** Скільки клітинок ще зручно клацати в рядку; довша доріжка — числом. */
const MAX_PIPS = 20;

const KIND_LABELS: Record<TrackerKind, string> = {
  counter: "лічильник",
  pips: "клітинки",
  track: "доріжка рівнів",
  score: "характеристика",
};

const RECHARGE_LABELS: Record<TrackerDefinition["recharge"], string> = {
  never: "лише вручну",
  short: "короткий або тривалий відпочинок",
  long: "тривалий відпочинок",
};

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function signed(value: number): string {
  return value >= 0 ? `+${value}` : String(value);
}

/** Межі, у яких клітинки ще мають сенс: обидві відомі й не забагато. */
function pipSpan(tracker: Pick<TrackerDefinition, "kind" | "min" | "max">): number | null {
  if (tracker.kind !== "pips" && tracker.kind !== "track") return null;
  if (tracker.min === null || tracker.max === null) return null;
  const span = tracker.max - tracker.min;
  return span <= MAX_PIPS ? span : null;
}

/** Трекери без групи — поодинці, решта — під назвою групи, у порядку першої появи. */
function grouped(trackers: SheetTracker[]): { group: string | null; items: SheetTracker[] }[] {
  const result: { group: string | null; items: SheetTracker[] }[] = [];
  for (const tracker of trackers) {
    const last = result[result.length - 1];
    const existing = tracker.group ? result.find((entry) => entry.group === tracker.group) : undefined;
    if (existing) existing.items.push(tracker);
    else if (!tracker.group && last && last.group === null) last.items.push(tracker);
    else result.push({ group: tracker.group, items: [tracker] });
  }
  return result;
}

export function TrackersBlock({
  trackers,
  busy,
  readOnly,
  onSet,
  onAdd,
  onUpdate,
  onRemove,
}: {
  trackers: SheetTracker[];
  busy: boolean;
  readOnly: boolean;
  onSet: (trackerId: string, value: number) => void;
  onAdd: (body: { preset: string } | { tracker: Partial<TrackerDefinition> }) => Promise<boolean>;
  onUpdate: (trackerId: string, fields: Partial<TrackerDefinition>) => Promise<boolean>;
  onRemove: (trackerId: string) => Promise<boolean>;
}) {
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);

  if (!trackers.length && readOnly) return null;

  return (
    <div className="trackers">
      {trackers.length ? <p className="trackers__title">Трекери</p> : null}
      {grouped(trackers).map(({ group, items }) => (
        <div key={group ?? `single-${items[0]?.id}`} className="trackers__group">
          {group ? <p className="trackers__group-name">{group}</p> : null}
          {items.map((tracker) =>
            editing === tracker.id ? (
              <TrackerForm
                key={tracker.id}
                title={`Змінити: ${tracker.name}`}
                initial={tracker}
                busy={busy}
                onSubmit={async (fields) => {
                  const ok = await onUpdate(tracker.id, fields);
                  if (ok) setEditing(null);
                  return ok;
                }}
                onRemove={async () => {
                  const ok = await onRemove(tracker.id);
                  if (ok) setEditing(null);
                  return ok;
                }}
                onCancel={() => setEditing(null)}
              />
            ) : (
              <TrackerRow
                key={tracker.id}
                tracker={tracker}
                busy={busy}
                readOnly={readOnly}
                onSet={(value) => onSet(tracker.id, value)}
                onEdit={() => {
                  setAdding(false);
                  setEditing(tracker.id);
                }}
              />
            ),
          )}
        </div>
      ))}

      {readOnly ? null : adding ? (
        <TrackerAdd
          busy={busy}
          onAdd={async (body) => {
            const ok = await onAdd(body);
            if (ok) setAdding(false);
            return ok;
          }}
          onCancel={() => setAdding(false)}
        />
      ) : (
        <button
          type="button"
          className="button button--quiet trackers__open"
          disabled={busy}
          onClick={() => {
            setEditing(null);
            setAdding(true);
          }}
        >
          + Трекер
        </button>
      )}
    </div>
  );
}

function TrackerRow({
  tracker,
  busy,
  readOnly,
  onSet,
  onEdit,
}: {
  tracker: SheetTracker;
  busy: boolean;
  readOnly: boolean;
  onSet: (value: number) => void;
  onEdit: () => void;
}) {
  const [open, setOpen] = useState(false);
  const span = pipSpan(tracker);
  const lowest = tracker.min ?? LOWEST;
  const final = tracker.level?.mark === "final";
  const details =
    Boolean(tracker.level?.text) || Boolean(tracker.next_level) || Boolean(tracker.description) || !readOnly;

  return (
    <div className={`tracker ${final ? "tracker--final" : ""}`}>
      <div className="tracker__line">
        <button
          type="button"
          className="tracker__name"
          aria-expanded={open}
          disabled={!details}
          onClick={() => setOpen(!open)}
        >
          {tracker.name}
          {tracker.unit ? <span className="tracker__unit">, {tracker.unit}</span> : null}
          {tracker.level ? <span className="tracker__level">{tracker.level.label}</span> : null}
        </button>
        <span className="tracker__control">
          {span !== null ? (
            <Pips
              count={tracker.value - lowest}
              max={span}
              title={tracker.name}
              onChange={(count) => onSet(lowest + count)}
            />
          ) : (
            <NumberField
              value={tracker.value}
              min={lowest}
              max={tracker.max ?? HIGHEST}
              size="sm"
              disabled={busy}
              title={tracker.name}
              onChange={onSet}
            />
          )}
          {tracker.modifier !== null ? <span className="tracker__mod">{signed(tracker.modifier)}</span> : null}
          {span !== null && tracker.max !== null ? (
            <span className="tracker__count">
              {tracker.value}/{tracker.max}
            </span>
          ) : null}
        </span>
      </div>
      {open ? (
        <div className="tracker__more">
          {tracker.level?.text ? <RuleText text={tracker.level.text} /> : null}
          {tracker.next_level ? (
            <p className="hint">
              Далі: {tracker.next_level.label} — з {tracker.next_level.at}
              {tracker.next_level.mark === "final" ? " (кінцевий)" : ""}.
            </p>
          ) : null}
          {tracker.description ? <RuleText text={tracker.description} /> : null}
          <p className="hint">
            {KIND_LABELS[tracker.kind]} · відновлення: {RECHARGE_LABELS[tracker.recharge]}
          </p>
          {readOnly ? null : (
            <button type="button" className="button" disabled={busy} onClick={onEdit}>
              Змінити
            </button>
          )}
        </div>
      ) : null}
    </div>
  );
}

/** Вибір: готовий трекер за системою або свій. */
function TrackerAdd({
  busy,
  onAdd,
  onCancel,
}: {
  busy: boolean;
  onAdd: (body: { preset: string } | { tracker: Partial<TrackerDefinition> }) => Promise<boolean>;
  onCancel: () => void;
}) {
  const presets = useQuery({ queryKey: ["tracker-presets"], queryFn: fetchTrackerPresets, staleTime: Infinity });
  const [own, setOwn] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function add(body: { preset: string } | { tracker: Partial<TrackerDefinition> }): Promise<boolean> {
    setError(null);
    try {
      const ok = await onAdd(body);
      if (!ok) setError("Не вдалося додати трекер");
      return ok;
    } catch (failure) {
      setError(messageOf(failure));
      return false;
    }
  }

  if (own) {
    return (
      <TrackerForm
        title="Свій трекер"
        busy={busy}
        onSubmit={(tracker) => add({ tracker })}
        onCancel={() => setOwn(false)}
      />
    );
  }

  const systems = new Map<string, TrackerPreset[]>();
  for (const preset of presets.data?.presets ?? []) {
    systems.set(preset.system, [...(systems.get(preset.system) ?? []), preset]);
  }

  return (
    <section className="inv-form tracker-add">
      <p className="inv-form__title">Додати трекер</p>
      {presets.isPending ? <p className="hint">Завантажуємо шаблони…</p> : null}
      {presets.isError ? <p className="status status--error">Не вдалося завантажити шаблони</p> : null}
      {[...systems.entries()].map(([system, items]) => (
        <div key={system} className="tracker-add__system">
          <p className="trackers__group-name">{system}</p>
          <ul className="tracker-add__list">
            {items.map((preset) => (
              <li key={preset.key}>
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  onClick={() => void add({ preset: preset.key })}
                >
                  {preset.name}
                </button>
                <span className="hint">
                  {preset.description}
                  {preset.trackers.length > 1 ? ` (${preset.trackers.length} трекерів)` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {error ? <p className="status status--error">{error}</p> : null}
      <div className="inv-form__actions">
        <button type="button" className="button button--primary" disabled={busy} onClick={() => setOwn(true)}>
          Свій трекер…
        </button>
        <button type="button" className="button" onClick={onCancel}>
          Скасувати
        </button>
      </div>
    </section>
  );
}

function numberText(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

/** Ціле число з поля; порожньо — null; інакше — undefined (помилка). */
function parseOptional(text: string): number | null | undefined {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const value = Number(trimmed);
  return Number.isInteger(value) ? value : undefined;
}

export function TrackerForm({
  title,
  initial,
  busy,
  onSubmit,
  onRemove,
  onCancel,
}: {
  title: string;
  initial?: SheetTracker;
  busy: boolean;
  onSubmit: (fields: Partial<TrackerDefinition>) => Promise<boolean>;
  onRemove?: () => Promise<boolean>;
  onCancel: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [kind, setKind] = useState<TrackerKind>(initial?.kind ?? "counter");
  const [min, setMin] = useState(initial ? numberText(initial.min) : "0");
  const [max, setMax] = useState(initial ? numberText(initial.max) : "");
  const [start, setStart] = useState(initial ? numberText(initial.start) : "");
  const [unit, setUnit] = useState(initial?.unit ?? "");
  const [group, setGroup] = useState(initial?.group ?? "");
  const [recharge, setRecharge] = useState<TrackerDefinition["recharge"]>(initial?.recharge ?? "never");
  const [rechargeTo, setRechargeTo] = useState<TrackerDefinition["recharge_to"]>(initial?.recharge_to ?? "start");
  const [rechargeBy, setRechargeBy] = useState(numberText(initial?.recharge_by));
  const [description, setDescription] = useState(initial?.description ?? "");
  const [levels, setLevels] = useState<TrackerLevel[]>(initial?.levels ?? []);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  function setLevel(index: number, change: Partial<TrackerLevel>) {
    setLevels(levels.map((level, at) => (at === index ? { ...level, ...change } : level)));
  }

  async function submit() {
    if (!name.trim()) {
      setError("Впишіть назву трекера");
      return;
    }
    const bounds = [parseOptional(min), parseOptional(max), parseOptional(start), parseOptional(rechargeBy)];
    if (bounds.some((value) => value === undefined)) {
      setError("Межі, початок і крок — цілі числа (або порожньо)");
      return;
    }
    const [low, high, first, step] = bounds as (number | null)[];
    if (kind !== "counter" && (low === null || high === null)) {
      setError(`У виду «${KIND_LABELS[kind]}» мають бути обидві межі`);
      return;
    }
    const sorted = [...levels]
      .filter((level) => level.label.trim())
      .map((level) => ({ ...level, label: level.label.trim(), text: level.text.trim() }))
      .sort((left, right) => left.at - right.at);
    setSaving(true);
    setError(null);
    try {
      const ok = await onSubmit({
        name: name.trim(),
        kind,
        min: low,
        max: high,
        ...(first !== null ? { start: first } : {}),
        unit: unit.trim() || null,
        group: group.trim() || null,
        recharge,
        recharge_to: rechargeTo,
        recharge_by: recharge === "never" ? null : step,
        description: description.trim(),
        levels: sorted,
      });
      if (!ok) setError("Не вдалося зберегти трекер");
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="inv-form tracker-form">
      <p className="inv-form__title">{title}</p>
      <div className="inv-form__grid">
        <label className="field inv-form__wide">
          Назва
          <input
            className="inv-search__input"
            value={name}
            maxLength={120}
            placeholder="Наприклад, «Забруднення» чи «Довіра графа»"
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label className="field">
          Вид
          <select className="select" value={kind} onChange={(event) => setKind(event.target.value as TrackerKind)}>
            {(Object.keys(KIND_LABELS) as TrackerKind[]).map((value) => (
              <option key={value} value={value}>
                {KIND_LABELS[value]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Одиниця
          <input
            className="inv-search__input"
            value={unit}
            maxLength={20}
            placeholder="хв, дн., шт."
            onChange={(event) => setUnit(event.target.value)}
          />
        </label>
        <label className="field">
          Мінімум
          <input
            className="inv-search__input"
            inputMode="numeric"
            value={min}
            placeholder="без межі"
            onChange={(event) => setMin(event.target.value)}
          />
        </label>
        <label className="field">
          Максимум
          <input
            className="inv-search__input"
            inputMode="numeric"
            value={max}
            placeholder="без межі"
            onChange={(event) => setMax(event.target.value)}
          />
        </label>
        <label className="field">
          Початкове значення
          <input
            className="inv-search__input"
            inputMode="numeric"
            value={start}
            placeholder="мінімум"
            onChange={(event) => setStart(event.target.value)}
          />
        </label>
        <label className="field">
          Група
          <input
            className="inv-search__input"
            value={group}
            maxLength={60}
            placeholder="Фракції, Делерій…"
            onChange={(event) => setGroup(event.target.value)}
          />
        </label>
        <label className="field">
          Відновлюється
          <select
            className="select"
            value={recharge}
            onChange={(event) => setRecharge(event.target.value as TrackerDefinition["recharge"])}
          >
            {(Object.keys(RECHARGE_LABELS) as TrackerDefinition["recharge"][]).map((value) => (
              <option key={value} value={value}>
                {RECHARGE_LABELS[value]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          До
          <select
            className="select"
            value={rechargeTo}
            disabled={recharge === "never"}
            onChange={(event) => setRechargeTo(event.target.value as TrackerDefinition["recharge_to"])}
          >
            <option value="start">початкового</option>
            <option value="min">мінімуму</option>
            <option value="max">максимуму</option>
          </select>
        </label>
        <label className="field">
          Крок відновлення
          <input
            className="inv-search__input"
            inputMode="numeric"
            value={rechargeBy}
            disabled={recharge === "never"}
            placeholder="одразу повністю"
            onChange={(event) => setRechargeBy(event.target.value.replace(/\D/g, "").slice(0, 4))}
          />
        </label>
        <label className="field inv-form__wide">
          Опис
          <textarea
            className="spell-add__text"
            rows={3}
            maxLength={2000}
            value={description}
            placeholder="Звідки це і як змінюється — своїми словами."
            onChange={(event) => setDescription(event.target.value)}
          />
        </label>
        <div className="field inv-form__wide tracker-form__levels">
          Рівні
          {levels.map((level, index) => (
            <div key={index} className="tracker-form__level">
              <input
                className="inv-search__input tracker-form__at"
                inputMode="numeric"
                aria-label="З якого значення"
                value={String(level.at)}
                onChange={(event) => setLevel(index, { at: Number(event.target.value.replace(/[^\d-]/g, "")) || 0 })}
              />
              <input
                className="inv-search__input"
                aria-label="Підпис рівня"
                maxLength={60}
                value={level.label}
                placeholder="Підпис"
                onChange={(event) => setLevel(index, { label: event.target.value })}
              />
              <select
                className="select"
                aria-label="Позначка"
                value={level.mark ?? ""}
                onChange={(event) => setLevel(index, { mark: (event.target.value || null) as TrackerLevel["mark"] })}
              >
                <option value="">—</option>
                <option value="threshold">поріг</option>
                <option value="final">кінцевий</option>
              </select>
              <button
                type="button"
                className="button button--quiet"
                aria-label="Прибрати рівень"
                onClick={() => setLevels(levels.filter((_, at) => at !== index))}
              >
                ✕
              </button>
              <textarea
                className="spell-add__text tracker-form__text"
                rows={2}
                maxLength={1000}
                value={level.text}
                placeholder="Що дає цей рівень — своїми словами"
                onChange={(event) => setLevel(index, { text: event.target.value })}
              />
            </div>
          ))}
          <button
            type="button"
            className="button button--quiet"
            disabled={levels.length >= 20}
            onClick={() => {
              const next = (levels[levels.length - 1]?.at ?? parseOptional(min) ?? 0) + 1;
              setLevels([...levels, { at: next, label: `Рівень ${next}`, text: "", mark: null }]);
            }}
          >
            + Рівень
          </button>
        </div>
        <p className="hint inv-form__wide">
          Трекер не змінює інших чисел листа: рівні — це нотатки для столу. Що не скидає відпочинок, PDF друкує поточним
          значенням; що скидає — порожніми клітинками для олівця.
        </p>
      </div>

      {error ? <p className="status status--error">{error}</p> : null}

      <div className="inv-form__actions">
        <button
          type="button"
          className="button button--primary"
          disabled={saving || busy}
          onClick={() => void submit()}
        >
          {saving ? "Зберігаємо…" : "Зберегти"}
        </button>
        <button type="button" className="button" onClick={onCancel}>
          Скасувати
        </button>
        {onRemove ? (
          <button
            type="button"
            className="button button--quiet"
            disabled={busy}
            onClick={() => {
              if (window.confirm(`Прибрати трекер «${initial?.name ?? ""}» разом зі значенням?`)) void onRemove();
            }}
          >
            Прибрати
          </button>
        ) : null}
      </div>
    </section>
  );
}
