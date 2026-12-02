/**
 * «Від предметів і рис»: що дають книжкові предмети й риси (шар ефектів) і копії homebrew — з джерелом,
 * нечинне сірим із причиною (docs/effects.md). Числа вже враховано на листі; тут — звідки вони.
 */
import { useState } from "react";

import { ABILITY_LABELS, LANGUAGE_LABELS, SKILL_LABELS, damageTypeLabel } from "../../labels";
import type { EffectChoice, HomebrewSpeciesPart, SheetEffect, SheetViewPayload } from "../wizard/types";

import { OwnValueInput, pickValue, withOwnValues } from "./choiceInputs";
import { HomebrewCredit, HomebrewTag } from "./homebrew";

/** «Від предметів і рис»: що дає кожне джерело; нечинне — сірим із причиною (docs/effects.md). */
export function EffectsCard({
  effects,
  busy,
  onChoose,
}: {
  effects: SheetEffect[];
  busy?: boolean;
  /** Зберегти вибір для ефекту з `choose`; без нього вибір лише показано. */
  onChoose?: (key: string, values: string[]) => void;
}) {
  const asked = new Set<string>();
  const groups = new Map<string, SheetEffect[]>();
  for (const effect of effects) {
    const key = `${effect.source.kind}:${effect.source.key}`;
    groups.set(key, [...(groups.get(key) ?? []), effect]);
  }
  return (
    <section className="sheet-card">
      <h2 className="sheet-card__title">
        <span>Від предметів і рис</span>
      </h2>
      <ul className="sheet-rows effects-list">
        {[...groups.values()].map((items) => {
          const first = items[0];
          return (
            <li key={`${first.source.kind}:${first.source.key}`} className="effects-list__source">
              <span className="sheet-rows__label">
                {first.source.line}
                {first.homebrew ? (
                  <>
                    {" "}
                    <HomebrewTag value={first.source.key} />
                  </>
                ) : null}
              </span>
              <ul>
                {items.map((effect) => {
                  const choice = effect.choice;
                  const first = choice ? !asked.has(choice.key) : false;
                  if (choice) asked.add(choice.key);
                  return (
                    <li key={effect.id} className={effect.active ? undefined : "effects-list__off"}>
                      {effect.text}
                      {effect.reason ? <span className="hint"> — {effect.reason}</span> : null}
                      {choice && first && onChoose ? (
                        <EffectChoicePicker
                          choice={choice}
                          busy={busy}
                          onSave={(values) => onChoose(choice.key, values)}
                        />
                      ) : null}
                    </li>
                  );
                })}
              </ul>
              {items.some((item) => item.partial) ? (
                <span className="hint">Частково автоматично: решта — у тексті предмета.</span>
              ) : null}
              <HomebrewCredit credit={first.credit} />
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Підпис варіанта: характеристика, навичка, мова, тип урону — українською; решта як є. */
function optionLabel(value: string): string {
  const [head, key] = value.split(":");
  // Ціль бонусу на вибір («passive:perception» → «пасивна Спостережливість»).
  if (key && head === "passive") return `пасивна ${SKILL_LABELS[key] ?? key}`;
  if (key && head === "skill") return SKILL_LABELS[key] ?? key;
  if (key && head === "saving_throws") return `рятівні кидки ${ABILITY_LABELS[key] ?? key}`;
  if (key && head === "ability_checks") return `перевірки ${ABILITY_LABELS[key] ?? key}`;
  return ABILITY_LABELS[value] ?? SKILL_LABELS[value] ?? LANGUAGE_LABELS[value] ?? damageTypeLabel(value);
}

/** Вибір для ефекту з `choose`: зі списку (рівно `count`) або вільні значення через кому. */
export function EffectChoicePicker({
  choice,
  busy,
  onSave,
}: {
  choice: EffectChoice;
  busy?: boolean;
  onSave: (values: string[]) => void;
}) {
  const [picked, setPicked] = useState<string[]>(choice.chosen);
  const [text, setText] = useState(choice.chosen.join(", "));
  const label = choice.count > 1 ? `Оберіть ${choice.count}` : "Оберіть";
  if (!choice.options) {
    const values = text
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    return (
      <div className="effect-choice">
        <label>
          {label} (через кому) <input value={text} onChange={(event) => setText(event.target.value)} disabled={busy} />
        </label>{" "}
        <button
          type="button"
          className="button button--small"
          disabled={busy || values.length !== choice.count}
          onClick={() => onSave(values)}
        >
          Зберегти
        </button>
      </div>
    );
  }
  const toggle = (value: string) => setPicked((current) => pickValue(current, value, choice.count));
  const shown = choice.custom ? withOwnValues(choice.options, picked) : choice.options;
  return (
    <div className="effect-choice" role="group" aria-label={label}>
      <span className="hint">{label}: </span>
      {shown.map((value) => (
        <button
          key={value}
          type="button"
          className={`chip ${picked.includes(value) ? "chip--active" : ""}`}
          aria-pressed={picked.includes(value)}
          disabled={busy}
          onClick={() => toggle(value)}
        >
          {optionLabel(value)}
        </button>
      ))}{" "}
      {choice.custom ? (
        <OwnValueInput
          disabled={busy}
          onAdd={(value) =>
            setPicked((current) => (current.includes(value) ? current : pickValue(current, value, choice.count)))
          }
        />
      ) : null}{" "}
      <button
        type="button"
        className="button button--small"
        disabled={busy || picked.length !== choice.count}
        onClick={() => onSave(picked)}
      >
        Зберегти
      </button>
    </div>
  );
}

const MOVEMENT_LABELS: Record<string, string> = { fly: "Політ", swim: "Плавання", climb: "Лазіння", burrow: "Копання" };
/** Стани PHB — як у глосарії (content/glossary.uk.yml). */
const CONDITION_LABELS: Record<string, string> = {
  blinded: "осліплений",
  charmed: "зачарований",
  deafened: "оглухлий",
  exhaustion: "виснаження",
  frightened: "переляканий",
  grappled: "схоплений",
  incapacitated: "недієздатний",
  invisible: "невидимий",
  paralyzed: "паралізований",
  petrified: "скамʼянілий",
  poisoned: "отруєний",
  prone: "збитий з ніг",
  restrained: "стриманий",
  stunned: "приголомшений",
  unconscious: "непритомний",
};

type SenseSheet = Pick<
  SheetViewPayload,
  "tremorsense" | "truesight" | "speeds" | "immunities" | "vulnerabilities" | "condition_immunities"
>;

/** Рядки «Чуття та опір» з ефектів предметів і рис: інші чуття, швидкості, імунітети, вразливості. */
export function EffectSenseRows({ sheet }: { sheet: SenseSheet }) {
  const rows: [string, string][] = [];
  if (sheet.tremorsense) rows.push(["Відчуття вібрацій", `${sheet.tremorsense} фт`]);
  if (sheet.truesight) rows.push(["Істинний зір", `${sheet.truesight} фт`]);
  for (const [movement, value] of Object.entries(sheet.speeds ?? {})) {
    rows.push([MOVEMENT_LABELS[movement] ?? movement, `${value} фт`]);
  }
  if (sheet.immunities?.length) rows.push(["Імунітет", sheet.immunities.map(damageTypeLabel).join(", ")]);
  if (sheet.vulnerabilities?.length) rows.push(["Вразливість", sheet.vulnerabilities.map(damageTypeLabel).join(", ")]);
  if (sheet.condition_immunities?.length) {
    rows.push(["Імунітет до станів", sheet.condition_immunities.map((key) => CONDITION_LABELS[key] ?? key).join(", ")]);
  }
  return (
    <>
      {rows.map(([label, value]) => (
        <li key={label}>
          <span className="sheet-rows__label">{label}</span>
          <span>{value}</span>
        </li>
      ))}
    </>
  );
}

/** Вид і підраса з homebrew: їхні вміння й подяка за відкритий матеріал (лист не має їх у довіднику). */
export function HomebrewSpeciesCard({ parts }: { parts: HomebrewSpeciesPart[] }) {
  return (
    <section className="sheet-card">
      <h2 className="sheet-card__title">
        <span>Вид з homebrew</span>
      </h2>
      {parts.map((part) => (
        <div key={part.key} className="homebrew-species">
          <h3 className="sheet-card__subtitle">
            {part.name} <HomebrewTag value={part.key} />
          </h3>
          <ul className="sheet-rows">
            {part.traits.map((trait) => (
              <li key={trait.name}>
                <span className="sheet-rows__label">{trait.name}</span>
                <span>{trait.text}</span>
              </li>
            ))}
          </ul>
          <HomebrewCredit credit={part.credit} />
        </div>
      ))}
    </section>
  );
}
