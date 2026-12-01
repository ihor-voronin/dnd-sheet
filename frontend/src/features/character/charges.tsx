/**
 * Заряди предмета (ефекти `charges`): скільки лишилось, витратити / повернути вручну в межах максимуму,
 * як відновлюються, і підказка, що стається з останнім зарядом (рішення власника 11–12, docs/effects.md).
 */
import type { ItemCharges } from "../wizard/types";

export function ChargesCounter({
  charges,
  disabled,
  onChange,
}: {
  charges: ItemCharges;
  disabled: boolean;
  onChange: (used: number) => void;
}) {
  return (
    <span className="item-charges" title={`Відновлення: ${charges.recharge}`}>
      <button
        type="button"
        className="inv-icon"
        disabled={disabled || charges.left <= 0}
        onClick={() => onChange(charges.used + 1)}
        title="Витратити заряд"
      >
        −
      </button>
      <span className="item-charges__count">
        заряди {charges.left}/{charges.max}
      </span>
      <button
        type="button"
        className="inv-icon"
        disabled={disabled || charges.used <= 0}
        onClick={() => onChange(charges.used - 1)}
        title="Повернути заряд"
      >
        +
      </button>
      {charges.left <= 0 && charges.on_empty ? <span className="hint"> {charges.on_empty}</span> : null}
    </span>
  );
}
