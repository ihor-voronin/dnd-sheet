/**
 * «Від предметів і рис»: що дають книжкові предмети й риси (шар ефектів) і копії homebrew — з джерелом,
 * недіюче сірим із причиною (docs/effects.md). Числа вже враховано на листі; тут — звідки вони.
 */
import type { SheetEffect } from "../wizard/types";

import { HomebrewCredit, HomebrewTag } from "./homebrew";

/** «Від предметів і рис»: що дає кожне джерело; недіюче — сірим із причиною (docs/effects.md). */
export function EffectsCard({ effects }: { effects: SheetEffect[] }) {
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
                {items.map((effect) => (
                  <li key={effect.id} className={effect.active ? undefined : "effects-list__off"}>
                    {effect.text}
                    {effect.reason ? <span className="hint"> — {effect.reason}</span> : null}
                  </li>
                ))}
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
