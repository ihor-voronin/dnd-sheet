"""Відпочинок і кістки хітів: правила 2014, які змінюють стан листа.

Короткий відпочинок (PHB, p. 186): персонаж може витрачати кістки хітів (це
окрема дія листа), відновлюються Pact Magic і ті класові ресурси, що
оновлюються на короткому відпочинку (Друге дихання, Дія-сплеск, Кі…).
Звичайні комірки, хіти й кістки хітів самі не відновлюються.

Тривалий відпочинок (PHB, p. 186) повертає поточні хіти до максимуму, усі комірки
(і Pact Magic), половину **загальної** кількості кісток хітів (округлення вниз,
мінімум один), усі класові ресурси, скидає кидки смерті й зменшує виснаження на 1.
Тимчасові хіти за правилами не зникають відпочинком: вони тривають, доки їх
не знімуть або не замінять новими, тому тривалий відпочинок їх не чіпає.

Максимуми не дублюються в агрегаті: їх рахує `DerivedStatsCalculator`, тому
сервіс спершу обчислює лист, а потім змінює стан.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, replace

from dndsheet.characters.domain.character import Character
from dndsheet.characters.domain.services.derived_stats import DerivedStatsCalculator
from dndsheet.characters.domain.services.feature_resources import SHORT, resources_for
from dndsheet.shared.errors import ValidationError
from dndsheet.shared.kernel import Ability

#: Кості відновлення зарядів: «1d6+1», «2d4», «d3» (contract/effects.schema.json → dice).
DICE = re.compile(r"^(\d*)d(\d+)([+-]\d+)?$")


@dataclass(frozen=True, slots=True)
class RestReport:
    """Що саме змінив відпочинок — для честного повідомлення на екрані."""

    kind: str
    hp_before: int
    hp_after: int
    temporary: int
    hit_dice_before: int
    hit_dice_after: int
    slots_before: int
    slots_after: int
    features_reset: tuple[str, ...]
    exhaustion_before: int
    exhaustion_after: int
    #: Заряди предметів, що відновилися: «Wand of Magic Missiles: +5 (1d6+1)».
    items_recharged: tuple[str, ...] = ()
    #: Трекери, що повернулися: «Факел: 20 → 60».
    trackers_reset: tuple[str, ...] = ()


class RestService:
    """Відпочинок і витрата кісток хітів."""

    def __init__(self, calculator: DerivedStatsCalculator | None = None, rng: random.Random | None = None) -> None:
        self._calculator = calculator or DerivedStatsCalculator()
        #: Кості відновлення зарядів кидає dnd (рішення власника 11); тести дають свій генератор.
        self._rng = rng or random.Random()  # noqa: S311 — кидок кубика, не криптографія

    def long_rest(self, character: Character) -> RestReport:
        sheet = self._calculator.compute(character)
        state = character.state
        hp_before = sheet.hit_points.current
        temporary = sheet.hit_points.temporary
        dice_before = sum(state.hit_dice_used.values())
        slots_before = self._spent_slots(state)
        exhaustion_before = state.exhaustion
        resources = resources_for(character, sheet.ability_modifiers)
        reset_names = tuple(item.name_en for item in resources if item.used > 0)

        # Половина загальної кількості кісток, не половина витрачених:
        # (d10 ×2 + d6 ×3) → 5 кісток → 2 повертаються за ніч.
        total_dice = sum(character.hit_dice_pool.values())
        quota = max(1, total_dice // 2) if total_dice else 0
        restored: list[tuple[int, int]] = []
        for die in sorted(character.hit_dice_pool):
            if quota <= 0:
                break
            used = state.hit_die_used(die)
            give = min(used, quota)
            if give:
                restored.append((die, give))
                quota -= give

        # Тимчасові хіти не чіпаємо: за правилами вони живуть до зняття.
        character.set_hp(current=sheet.hit_points.maximum)
        character.set_state(state.cleared_slots().restored_hit_dice(restored).healed_state().reset_features())
        # Світанок і сутінки — на тривалому відпочинку (рішення власника 10).
        recharged = self._recharge(character, {"short", "long", "dawn", "dusk"})
        trackers = character.recharge_trackers("long")
        after = character.state
        return RestReport(
            kind="long",
            hp_before=hp_before,
            hp_after=sheet.hit_points.maximum,
            temporary=temporary,
            hit_dice_before=dice_before,
            hit_dice_after=sum(after.hit_dice_used.values()),
            slots_before=slots_before,
            slots_after=self._spent_slots(after),
            features_reset=reset_names,
            exhaustion_before=exhaustion_before,
            exhaustion_after=after.exhaustion,
            items_recharged=recharged,
            trackers_reset=trackers,
        )

    def short_rest(self, character: Character) -> RestReport:
        sheet = self._calculator.compute(character)
        state = character.state
        hp = sheet.hit_points.current
        temporary = sheet.hit_points.temporary
        dice = sum(state.hit_dice_used.values())
        slots_before = self._spent_slots(state)
        exhaustion = state.exhaustion
        resources = resources_for(character, sheet.ability_modifiers)
        ready = [resource.key for resource in resources if resource.recharge == SHORT]
        reset_names = tuple(resource.name_en for resource in resources if resource.recharge == SHORT and resource.used)
        character.set_state(character.state.with_pact_used(0).reset_features(ready))
        recharged = self._recharge(character, {"short"})
        trackers = character.recharge_trackers("short")
        after = character.state
        return RestReport(
            kind="short",
            hp_before=hp,
            hp_after=hp,
            temporary=temporary,
            hit_dice_before=dice,
            hit_dice_after=dice,
            slots_before=slots_before,
            slots_after=self._spent_slots(after),
            features_reset=reset_names,
            exhaustion_before=exhaustion,
            exhaustion_after=exhaustion,
            items_recharged=recharged,
            trackers_reset=trackers,
        )

    def _recharge(self, character: Character, rests: set[str]) -> tuple[str, ...]:
        """Повернути заряди предметам, що відновлюються на цьому відпочинку; кості кидає dnd."""
        report: list[str] = []
        for index, item in enumerate(character.inventory.items):
            charges = character.item_charges(item) if item.charges_used else None
            recharge = (charges or {}).get("recharge") or {}
            if recharge.get("on") not in rests:
                continue
            amount = recharge.get("amount")
            if amount == "all":
                back, rolled = item.charges_used, ""
            elif isinstance(amount, int) and not isinstance(amount, bool):
                back, rolled = amount, ""
            elif isinstance(amount, str) and DICE.match(amount):
                back = self._roll(amount)
                rolled = f" ({amount}: {back})"
            else:
                continue
            give = min(item.charges_used, max(0, back))
            if give:
                character.inventory = character.inventory.replace_at(
                    index, replace(item, charges_used=item.charges_used - give)
                )
                report.append(f"{item.name_en}: +{give}{rolled}")
        if report:
            character.bump_version()
        return tuple(report)

    def _roll(self, dice: str) -> int:
        found = DICE.match(dice)
        assert found is not None  # noqa: S101 — перевірено вище
        count, sides = int(found.group(1) or 1), int(found.group(2))
        return sum(self._rng.randint(1, sides) for _ in range(count)) + int(found.group(3) or 0)

    @staticmethod
    def _spent_slots(state) -> int:  # noqa: ANN001 — SheetState
        return sum(state.slots_used.values()) + state.pact_used

    def spend_hit_die(self, character: Character, die: int, roll: int) -> int:
        """Витратити кість хітів і полікуватися: кидок + Статура, не вище максимуму."""
        pool = character.hit_dice_pool
        if die not in pool:
            raise ValidationError(f"у персонажа немає кісток хітів d{die}")
        used = character.state.hit_die_used(die)
        if used >= pool[die]:
            raise ValidationError(f"усі кістки хітів d{die} вже витрачені")
        if isinstance(roll, bool) or not isinstance(roll, int) or not 1 <= roll <= die:
            raise ValidationError(f"кидок d{die} має бути 1..{die}, отримано {roll}")

        sheet = self._calculator.compute(character)
        healed = max(0, roll + sheet.ability_modifiers[Ability.CON])
        maximum = sheet.hit_points.maximum
        # Беремо хіти з обчисленого листа: незадані вже замінені максимумом.
        current = min(maximum, sheet.hit_points.current + healed)

        character.set_state(character.state.with_hit_die_used(die, used + 1))
        character.set_hp(current=current)
        return healed
