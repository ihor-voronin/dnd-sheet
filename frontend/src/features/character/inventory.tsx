/** Інвентар: каталог предметів, додавання, правка й видалення.
 *
 * Додавання зроблено як у DDB: спершу каталог із фільтрами (тип, джерело,
 * магічність, пошук), у рядку — одна кнопка «Додати». Форма потрібна лише
 * тоді, коли треба щось довести руками — власний предмет або правка вже
 * доданого. Тому форма однакова для «додати свій» і «змінити».
 *
 * Каталог вантажиться один раз на весь застосунок: півтори тисячі записів у
 * короткому вигляді — це кількасот кілобайт, зате фільтри спрацьовують без
 * запиту на кожне натискання.
 *
 * Броня в корпусі не має числа КЗ (там лише група), тому базовий КЗ для
 * відомих назв береться з таблиці PHB — гравець усе одно може його змінити.
 */
import { useEffect, useMemo, useRef, useState } from "react";

import { fetchBookTitles, fetchEntry, fetchItemCatalog, fetchItemsUk, searchItems } from "../../api";
import type { CompendiumEntry, ItemBody, ItemSearchResult } from "../../api";
import { BookChip } from "../../components/BookChip";
import { ITEM_KIND_LABELS, SOURCE_SHORT } from "../../labels";
import type { SheetItem } from "../wizard/types";

import { ChargesCounter } from "./charges";
import { NumberField } from "./editing";
import { HomebrewCredit, HomebrewTag } from "./homebrew";
import { RuleText } from "./panels";
import { itemKey, itemLabel, weaponDamage, weaponNotes } from "./uk";

/** Таблиця броні PHB: назва → базовий КЗ. */
const ARMOR_BASE: Record<string, number> = {
  padded: 11,
  leather: 11,
  "studded leather": 12,
  hide: 12,
  "chain shirt": 13,
  "scale mail": 14,
  breastplate: 14,
  "half plate": 15,
  "ring mail": 14,
  "chain mail": 16,
  splint: 17,
  plate: 18,
};

/** Група броні → межа бонусу Спритності (легка — без межі). */
const ARMOR_DEX_CAP: Record<string, number | null> = {
  "Light Armor": null,
  "Medium Armor": 2,
  "Heavy Armor": 0,
};

/** Скільком предметам можна настроїтися одночасно (PHB, с. 138). */
const MAX_ATTUNED = 3;

/** Рідкість так, як її називає книга. */
const RARITY_LABELS: Record<string, string> = {
  common: "звичайний",
  uncommon: "незвичайний",
  rare: "рідкісний",
  "very rare": "дуже рідкісний",
  legendary: "легендарний",
  artifact: "артефакт",
  "rarity varies": "різна рідкість",
  varies: "різна рідкість",
  "unknown (magic)": "рідкість невідома",
};

/** Чипи типів: значення — те, що лежить у `data.item_type`. */
const TYPE_FILTERS: { value: string; label: string }[] = [
  { value: "armor", label: "Броня" },
  { value: "shield", label: "Щит" },
  { value: "weapon", label: "Зброя" },
  { value: "gear", label: "Спорядження" },
  { value: "tool", label: "Інструмент" },
  { value: "potion", label: "Зілля" },
  { value: "ring", label: "Перстень" },
  { value: "rod", label: "Жезл" },
  { value: "scroll", label: "Сувій" },
  { value: "staff", label: "Посох" },
  { value: "wand", label: "Паличка" },
  { value: "wondrous item", label: "Дивовижний" },
  { value: "mount", label: "Верхові" },
];

const KNOWN_TYPES = new Set(TYPE_FILTERS.map((filter) => filter.value));

/** «Інше» — те, що не потрапило в чипи (арт-обʼєкти, вибухівка, кораблі). */
const OTHER = "інше";

/** Скорочені назви джерел для чипів; решта показується кодом книги. */
/** Назви книг — спільні для всього застосунку (`labels.SOURCE_SHORT`). */
const SOURCE_LABELS = SOURCE_SHORT;

/** Що може мати магічний бонус +1…+3 (DMG, p. 150–152). */
const MAGIC_KINDS = new Set(["armor", "shield", "weapon"]);

interface Draft {
  name_en: string;
  kind: string;
  quantity: number;
  weight_lb: number;
  equipped: boolean;
  armorBase: number;
  dexCap: number | null;
  notes: string;
  damage: string;
  /** Підказка з довідника: що буде, якщо урон не вписувати вручну. */
  damageHint: string;
  entry_id: string | null;
  pact_weapon: boolean;
  hex_weapon: boolean;
  kensei_weapon: boolean;
  magic_bonus: number;
}

/** Які позначки зброї має персонаж: угода клинка, хексблейд, скільки зброї кенсея. */
export type WeaponBonds = { pact: boolean; hex: boolean; kensei?: number };

const EMPTY: Draft = {
  name_en: "",
  kind: "gear",
  quantity: 1,
  weight_lb: 0,
  equipped: false,
  armorBase: 11,
  dexCap: null,
  notes: "",
  damage: "",
  damageHint: "",
  entry_id: null,
  pact_weapon: false,
  hex_weapon: false,
  kensei_weapon: false,
  magic_bonus: 0,
};

function draftFromItem(item: SheetItem): Draft {
  return {
    name_en: item.name_en,
    kind: item.kind,
    quantity: item.quantity,
    weight_lb: item.weight_lb,
    equipped: item.equipped,
    armorBase: item.armor_base ?? 11,
    dexCap: item.dex_cap,
    magic_bonus: item.magic_bonus ?? 0,
    notes: item.notes ?? "",
    damage: item.damage ?? "",
    damageHint: item.damage ?? "",
    entry_id: item.entry_id ?? null,
    pact_weapon: Boolean(item.pact_weapon),
    hex_weapon: Boolean(item.hex_weapon),
    kensei_weapon: Boolean(item.kensei_weapon),
  };
}

/** Наскільки повні дані запису: чим більше заповнених полів, тим краще. */
function entryScore(entry: ItemSearchResult): number {
  const values = Object.values(entry.data ?? {});
  const filled = values.filter((value) => value !== null && value !== undefined && value !== "").length;
  return filled + (entry.id.startsWith("basic-rules-2014/") ? 0 : 1);
}

function kindOf(entry: ItemSearchResult, group: string, itemType: string): string {
  if (itemType === "shield" || group === "Shield" || (itemType === "armor" && /(^|\s)shield\b/i.test(entry.name_en))) {
    return "shield";
  }
  if (itemType === "weapon") return "weapon";
  if (itemType === "armor") return "armor";
  if (itemType === "tool") return "tool";
  return "gear";
}

/** Базовий КЗ: відома назва з таблиці PHB, інакше — типове для групи. */
function armorBaseFor(name: string, group: string): number {
  const known = ARMOR_BASE[name.trim().toLowerCase()];
  if (known) return known;
  if (group === "Medium Armor") return 13;
  if (group === "Heavy Armor") return 16;
  return 11;
}

function dataOf(entry: ItemSearchResult): Record<string, unknown> {
  return (entry.data ?? {}) as Record<string, unknown>;
}

/** Тип запису для чипів: «weapon (greataxe)» рахуємо як «weapon». */
function typeOf(entry: ItemSearchResult): string {
  const raw = String(dataOf(entry).item_type ?? "")
    .toLowerCase()
    .replace(/\s*\(.*$/, "")
    .trim();
  return KNOWN_TYPES.has(raw) ? raw : OTHER;
}

/** «3 lb.», «1 ½ lb.», «1/4 lb.», «5 lb. (full)» → фунти. Раніше цифри зліплювались:
 * «1/4» ставало 14, а «1 ½» — 1. */
export function weightOf(entry: ItemSearchResult): number {
  const text = String(dataOf(entry).weight ?? "")
    .replace("½", " 1/2")
    .replace("¼", " 1/4")
    .replace("¾", " 3/4")
    .split("lb")[0];
  let total = 0;
  for (const part of text.match(/\d+(?:\.\d+)?\s*\/\s*\d+|\d+(?:\.\d+)?/g) ?? []) {
    const [top, bottom] = part.split("/").map(Number);
    total += bottom === undefined ? top : bottom ? top / bottom : 0;
  }
  return Math.round(total * 1000) / 1000;
}

function draftFromEntry(entry: ItemSearchResult): Draft {
  const data = dataOf(entry);
  const itemType = String(data.item_type ?? "gear");
  const group = String(data.group ?? "");
  const kind = kindOf(entry, group, itemType);
  const damage = String(data.damage ?? "");
  // Власний урон лишаємо порожнім: інакше рядок із довідника став би
  // «виправленням» і з'їв би модифікатор здібності. Порожнє поле — це
  // «порахуй сам», а підказка показує, що саме буде.
  const notes = itemType === "weapon" ? weaponNotes(String(data.properties ?? "")) : "";
  return {
    ...EMPTY,
    name_en: entry.name_en,
    kind,
    weight_lb: weightOf(entry),
    damage: "",
    damageHint: damage,
    notes,
    armorBase: armorBaseFor(entry.name_en, group),
    dexCap: kind === "armor" ? (ARMOR_DEX_CAP[group] ?? null) : null,
    entry_id: entry.id,
  };
}

/** Предмет із каталогу — одразу в інвентар, без форми. */
export function bodyFromEntry(entry: ItemSearchResult): ItemBody {
  const draft = draftFromEntry(entry);
  return {
    name_en: draft.name_en.trim(),
    kind: draft.kind,
    quantity: 1,
    weight_lb: draft.weight_lb,
    equipped: false,
    notes: draft.notes.trim() || null,
    damage: null,
    armor_base: draft.kind === "armor" ? draft.armorBase : null,
    dex_cap: draft.kind === "armor" ? draft.dexCap : null,
    entry_id: draft.entry_id,
  };
}

function bodyFromDraft(draft: Draft, withEntry: boolean): ItemBody {
  return {
    name_en: draft.name_en.trim(),
    kind: draft.kind,
    quantity: draft.quantity,
    weight_lb: draft.weight_lb,
    equipped: draft.equipped,
    notes: draft.notes.trim() || null,
    damage: draft.kind === "weapon" ? draft.damage.trim() || null : null,
    armor_base: draft.kind === "armor" ? draft.armorBase : null,
    dex_cap: draft.kind === "armor" ? draft.dexCap : null,
    pact_weapon: draft.kind === "weapon" && draft.pact_weapon,
    hex_weapon: draft.kind === "weapon" && draft.hex_weapon,
    kensei_weapon: draft.kind === "weapon" && draft.kensei_weapon,
    magic_bonus: MAGIC_KINDS.has(draft.kind) ? draft.magic_bonus : 0,
    ...(withEntry ? { entry_id: draft.entry_id } : {}),
  };
}

/** Вага й ціна з довідника — англійські одиниці, показуємо свої. */
function weightLabel(raw: unknown): string {
  const text = String(raw ?? "").trim();
  if (!text) return "";
  //: У базових правилах вага буває дробом: «1/2 lb.» — інакше з нього
  //: виходить «12 фнт», бо скіс риска не цифра.
  const fraction = text.match(/(\d+)\s*\/\s*(\d+)/);
  const number = fraction
    ? String(Math.round((Number(fraction[1]) / Number(fraction[2])) * 100) / 100)
    : (text.match(/\d+(?:\.\d+)?/) ?? [""])[0];
  if (!number) return "";
  return `${number} фнт`;
}

function moneyLabel(raw: unknown): string {
  const text = String(raw ?? "");
  if (!text) return "";
  return text
    .replace(/\bgp\b/gi, "зм")
    .replace(/\bsp\b/gi, "см")
    .replace(/\bcp\b/gi, "мд")
    .replace(/\bpp\b/gi, "пл")
    .replace(/\bep\b/gi, "ел");
}

/** Короткий рядок про предмет для каталогу: «рідкість · ціна · вага · книга». */
function catalogMeta(entry: ItemSearchResult, titles: Record<string, string>): string {
  const data = dataOf(entry);
  return [
    RARITY_LABELS[String(data.rarity ?? "").toLowerCase()] ?? "",
    data.damage ? weaponDamage(String(data.damage)) : "",
    data.armor_class ? `КЗ ${data.armor_class}` : "",
    moneyLabel(data.cost),
    weightLabel(data.weight),
    SOURCE_LABELS[entry.source_id ?? ""] ?? titles[entry.source_id ?? ""] ?? entry.source_id ?? "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Що з запису довідника варто показати в розгорнутому рядку. */
function statsOf(data: Record<string, unknown>): [string, string][] {
  const rows: [string, string][] = [];
  const rarityRaw = String(data.rarity ?? "").toLowerCase();
  const rarity = RARITY_LABELS[rarityRaw];
  // «unknown (magic)» — це не рідкість, а позначка, що в книзі її немає.
  if (rarity && !rarityRaw.includes("unknown")) rows.push(["Рідкість", rarity]);
  if (data.armor_class) rows.push(["Клас захисту", String(data.armor_class)]);
  if (data.damage) rows.push(["Урон", weaponDamage(String(data.damage))]);
  if (data.properties) rows.push(["Властивості", weaponNotes(String(data.properties))]);
  if (data.cost) rows.push(["Ціна", moneyLabel(data.cost)]);
  if (data.weight) rows.push(["Вага", weightLabel(data.weight)]);
  return rows;
}

/** Рядок таблиці спорядження («Chain Mail · 75 gp · 55 lb. · AC 16») — це не
 * опис, а цифри: їх показує сітка характеристик, а не текст правила. Так само
 * не опис — службовий рядок «Weapon (longsword), unknown (magic)». */
function isStatLine(text: string): boolean {
  if (text.length >= 260) return false;
  if ((text.match(/ · /g)?.length ?? 0) >= 2) return true;
  if (/^(Weapon|Armor|Shield|Wondrous item|Potion|Ring|Rod|Staff|Wand|Scroll|Ammunition)\b/i.test(text)) {
    return true;
  }
  return /^(?:[^.]{0,80},?\s*){1,4}(?:\d+\s*(?:lb\.|gp|ft\.)|unknown \(magic\))\s*$/i.test(text);
}

/** Каталог предметів із фільтрами — той самий на екрані листа й на кроці
 * «Спорядження» візарда.
 *
 * Компонент сам вантажить каталог (він кешується на застосунок) і сам тримає
 * фільтри; назовні віддає лише обраний запис. Так візард отримує ті самі
 * фільтри за типом, магічністю, книгою й пошуком, що й інвентар листа, без
 * копії цієї логіки.
 */
/** Інші назви, якими предмет шукають (переклад книги ≠ словник предметів). */
const SEARCH_ALIASES: Record<string, string> = {
  rapier: "шпага",
  leather: "шкіряний обладунок leather armor",
  "studded leather": "проклепана шкіряна броня studded leather armor",
  "crossbow, light": "легкий арбалет light crossbow",
  "crossbow, heavy": "важкий арбалет heavy crossbow",
  "crossbow, hand": "ручний арбалет hand crossbow",
  "crossbow bolts (20)": "болти арбалетні",
  "thieves' tools": "набір злодія відмички",
  "component pouch": "мішечок компонентів",
  amulet: "священний символ holy symbol",
  "sprig of mistletoe": "друїдський фокус druidic focus",
  crystal: "магічний фокус arcane focus",
  orb: "магічний фокус arcane focus",
  wand: "магічний фокус arcane focus",
};

export function ItemCatalogBrowser({
  onAdd,
  onCustom,
  disabled = false,
  initialOpen = false,
}: {
  /** Без `onAdd` каталог лише показує предмети (довідник): «Що це» замість «Додати». */
  onAdd?: (entry: ItemSearchResult) => Promise<boolean>;
  onCustom?: () => void;
  disabled?: boolean;
  initialOpen?: boolean;
}) {
  const [open, setOpen] = useState(initialOpen);
  const [catalog, setCatalog] = useState<ItemSearchResult[] | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [titles, setTitles] = useState<Record<string, string>>({});
  const [query, setQuery] = useState("");
  const [types, setTypes] = useState<string[]>([]);
  const [magical, setMagical] = useState<"any" | "yes" | "no">("any");
  const [source, setSource] = useState("");
  const [visible, setVisible] = useState(40);
  const [adding, setAdding] = useState<string | null>(null);
  const [justAdded, setJustAdded] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const loaded = useRef(false);

  useEffect(() => {
    if (!open || loaded.current) return;
    loaded.current = true;
    let alive = true;
    void Promise.all([fetchItemCatalog(), fetchBookTitles()])
      .then(([rows, books]) => {
        if (!alive) return;
        setCatalog(rows);
        setTitles(books);
      })
      .catch((error: unknown) => {
        if (alive) setCatalogError(error instanceof Error ? error.message : String(error));
      });
    return () => {
      alive = false;
    };
  }, [open]);

  /** Один предмет у кількох книгах: у списку він має бути один раз. */
  const entries = useMemo(() => {
    if (!catalog) return [];
    const seen = new Map<string, ItemSearchResult>();
    for (const entry of catalog) {
      const key = itemKey(entry.name_en);
      const previous = seen.get(key);
      if (!previous || entryScore(entry) > entryScore(previous)) seen.set(key, entry);
    }
    return Array.from(seen.values()).sort((left, right) => left.name_en.localeCompare(right.name_en));
  }, [catalog]);

  /** Джерела, яких у каталозі найбільше — саме їх і даємо чипами. */
  const sources = useMemo(() => {
    const counts = new Map<string, number>();
    for (const entry of entries) {
      const id = entry.source_id ?? "";
      counts.set(id, (counts.get(id) ?? 0) + 1);
    }
    return Array.from(counts.entries())
      .sort((left, right) => right[1] - left[1])
      .slice(0, 6)
      .map(([id]) => id);
  }, [entries]);

  const filtered = useMemo(() => {
    const wanted = itemKey(query);
    const picked = new Set(types);
    const found = entries.filter((entry) => {
      const data = dataOf(entry);
      if (picked.size && !picked.has(typeOf(entry))) return false;
      if (source && entry.source_id !== source) return false;
      if (magical !== "any" && Boolean(data.magical) !== (magical === "yes")) return false;
      if (!wanted) return true;
      const haystack = itemKey(
        `${entry.name_en} ${itemLabel(entry.name_en)} ${SEARCH_ALIASES[itemKey(entry.name_en)] ?? ""}`,
      );
      return haystack.includes(wanted);
    });
    if (!wanted) return found;
    // Точна назва першою, далі ті, що з запиту починаються: на «longsword»
    // звичайний довгий меч не має стояти за «Draconic Longsword».
    const rank = (entry: ItemSearchResult): number => {
      const names = [itemKey(entry.name_en), itemKey(itemLabel(entry.name_en))];
      if (names.some((name) => name === wanted || name.startsWith(`${wanted} (`))) return 0;
      return names.some((name) => name.startsWith(wanted)) ? 1 : 2;
    };
    return [...found].sort((left, right) => rank(left) - rank(right));
  }, [entries, magical, query, source, types]);

  const shown = filtered.slice(0, visible);

  async function add(entry: ItemSearchResult) {
    if (!onAdd) return;
    setAdding(entry.id);
    const ok = await onAdd(entry);
    setAdding(null);
    if (ok) {
      setJustAdded(entry.id);
      window.setTimeout(() => setJustAdded((current) => (current === entry.id ? null : current)), 1600);
    }
  }

  return (
    <>
      <div className="inv-search">
        <input
          className="inv-search__input"
          value={query}
          placeholder="Пошук у довіднику: longsword, зілля, кольчуга…"
          onChange={(event) => {
            setQuery(event.target.value);
            setVisible(40);
            if (event.target.value.trim().length >= 2) setOpen(true);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") setQuery("");
          }}
          aria-label="Пошук предмета в довіднику"
        />
        <button
          type="button"
          className={`button ${open ? "" : "button--primary"}`}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? "Згорнути каталог" : "Каталог"}
        </button>
        {onCustom ? (
          <button type="button" className="button" disabled={disabled} onClick={onCustom}>
            Свій предмет
          </button>
        ) : null}
      </div>

      {open ? (
        <section className="inv-catalog">
          <div className="chip-row inv-catalog__filters">
            {TYPE_FILTERS.map((filter) => (
              <button
                key={filter.value}
                type="button"
                className={`chip ${types.includes(filter.value) ? "chip--active" : ""}`}
                onClick={() =>
                  setTypes((current) =>
                    current.includes(filter.value)
                      ? current.filter((value) => value !== filter.value)
                      : [...current, filter.value],
                  )
                }
              >
                {filter.label}
              </button>
            ))}
            <button
              type="button"
              className={`chip ${types.includes(OTHER) ? "chip--active" : ""}`}
              onClick={() =>
                setTypes((current) =>
                  current.includes(OTHER) ? current.filter((value) => value !== OTHER) : [...current, OTHER],
                )
              }
            >
              Інше
            </button>
          </div>

          <div className="chip-row inv-catalog__filters">
            <button
              type="button"
              className={`chip ${magical === "any" ? "chip--active" : ""}`}
              onClick={() => setMagical("any")}
            >
              усі
            </button>
            <button
              type="button"
              className={`chip ${magical === "yes" ? "chip--active" : ""}`}
              onClick={() => setMagical("yes")}
            >
              магічні
            </button>
            <button
              type="button"
              className={`chip ${magical === "no" ? "chip--active" : ""}`}
              onClick={() => setMagical("no")}
            >
              звичайні
            </button>
          </div>

          <div className="chip-row inv-catalog__filters">
            <button
              type="button"
              className={`chip ${source === "" ? "chip--active" : ""}`}
              onClick={() => setSource("")}
            >
              усі джерела
            </button>
            {sources.map((id) => (
              <button
                key={id}
                type="button"
                className={`chip ${source === id ? "chip--active" : ""}`}
                onClick={() => setSource(source === id ? "" : id)}
              >
                {SOURCE_LABELS[id] ?? titles[id] ?? id}
              </button>
            ))}
          </div>

          {catalogError ? <p className="hint hint--warn">Каталог не завантажився: {catalogError}</p> : null}
          {!catalog && !catalogError ? <p className="hint">Завантажуємо каталог…</p> : null}
          {catalog ? (
            <p className="hint">
              {filtered.length} з {entries.length} предметів
              {types.length || source || magical !== "any" || query.trim() ? " за фільтром" : ""}
            </p>
          ) : null}

          {shown.length ? (
            <ul className="inv-catalog__list">
              {shown.map((entry) => {
                const busy = adding === entry.id;
                const added = justAdded === entry.id;
                return (
                  <li key={entry.id} className="inv-catalog__row">
                    <span className="inv-catalog__main">
                      <span className="inv-catalog__name">{itemLabel(entry.name_en)}</span>
                      <span className="inv-catalog__meta">{catalogMeta(entry, titles) || "—"}</span>
                    </span>
                    {onAdd ? (
                      <button
                        type="button"
                        className="button inv-catalog__add"
                        disabled={disabled || busy}
                        onClick={() => void add(entry)}
                      >
                        {busy ? "…" : added ? "Додано" : "Додати"}
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="button inv-catalog__add"
                        aria-expanded={expanded === entry.id}
                        onClick={() => setExpanded(expanded === entry.id ? null : entry.id)}
                      >
                        {expanded === entry.id ? "Згорнути" : "Що це"}
                      </button>
                    )}
                    {expanded === entry.id ? (
                      <div className="inv-catalog__facts">
                        <EntryFacts entry={entry} />
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          ) : null}

          {filtered.length > shown.length ? (
            <button
              type="button"
              className="button inv-catalog__more"
              onClick={() => setVisible((value) => value + 60)}
            >
              Показати ще ({filtered.length - shown.length})
            </button>
          ) : null}
        </section>
      ) : null}
    </>
  );
}

/** Номінали в порядку листа PHB. Платина й електрум рідкісні — показуємо їх, лише коли вони є. */
const COINS: [string, string][] = [
  ["pp", "платина"],
  ["gp", "золото"],
  ["ep", "електрум"],
  ["sp", "срібло"],
  ["cp", "мідь"],
];
const EVERYDAY_COINS = new Set(["gp", "sp", "cp"]);

export function MoneyRow({
  money,
  disabled = false,
  onSave,
}: {
  money: Record<string, number>;
  disabled?: boolean;
  onSave?: (money: Record<string, number>) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState<Record<string, string> | null>(null);

  if (draft === null) {
    return (
      <div className="money-row">
        {COINS.filter(([coin]) => EVERYDAY_COINS.has(coin) || (money[coin] ?? 0) > 0).map(([coin, label]) => (
          <span key={coin} className="resource">
            {label}: {money[coin] ?? 0}
          </span>
        ))}
        {onSave ? (
          <button
            type="button"
            className="button money-row__edit"
            disabled={disabled}
            onClick={() => setDraft(Object.fromEntries(COINS.map(([coin]) => [coin, String(money[coin] ?? 0)])))}
          >
            Змінити гроші
          </button>
        ) : null}
      </div>
    );
  }

  const values = Object.fromEntries(COINS.map(([coin]) => [coin, Number(draft[coin])]));
  const valid = COINS.every(([coin]) => draft[coin] !== "" && Number.isInteger(values[coin]) && values[coin] >= 0);

  async function save() {
    if (!valid || !onSave) return;
    if (await onSave(values)) setDraft(null);
  }

  return (
    <div className="money-row money-row--edit">
      {COINS.map(([coin, label]) => (
        <label key={coin} className="field money-row__coin">
          <span>{label}</span>
          <input
            type="number"
            min={0}
            step={1}
            inputMode="numeric"
            value={draft[coin]}
            aria-label={label}
            onChange={(event) => setDraft({ ...draft, [coin]: event.target.value })}
          />
        </label>
      ))}
      <button type="button" className="button button--primary" disabled={disabled || !valid} onClick={save}>
        Зберегти
      </button>
      <button type="button" className="button" onClick={() => setDraft(null)}>
        Скасувати
      </button>
    </div>
  );
}

export function InventoryPanel({
  items,
  money,
  carrying,
  disabled = false,
  onAdd,
  onUpdate,
  onRemove,
  onMoney,
  bonds = { pact: false, hex: false },
  attunementLimit = MAX_ATTUNED,
}: {
  /** Записати гаманець; без нього (лист лише для читання) гроші не змінюються. */
  onMoney?: (money: Record<string, number>) => Promise<boolean>;
  bonds?: WeaponBonds;
  /** Артифіцер 10/14/18 настроюється на 4/5/6 предметів (TCoE). */
  attunementLimit?: number;
  items: SheetItem[];
  money: Record<string, number>;
  carrying: { capacity: number; weight: number };
  disabled?: boolean;
  onAdd: (item: ItemBody) => Promise<boolean>;
  onUpdate: (index: number, fields: Partial<ItemBody>) => Promise<boolean>;
  onRemove: (index: number) => Promise<boolean>;
}) {
  const [catalog, setCatalog] = useState<ItemSearchResult[] | null>(null);
  const [ukTexts, setUkTexts] = useState<Record<string, { name?: string; text?: string }>>({});
  const [form, setForm] = useState<{ index: number | null; draft: Draft } | null>(null);
  const [confirmIndex, setConfirmIndex] = useState<number | null>(null);
  const [detail, setDetail] = useState<{
    index: number;
    text: string;
    english: string | null;
    /** Чи є український переклад: без нього перемикач «оригінал» не потрібен. */
    translated: boolean;
    showEnglish: boolean;
    loading: boolean;
    stats: [string, string][];
  } | null>(null);
  const loaded = useRef(false);

  //: Каталог потрібен не лише для списку (він у `ItemCatalogBrowser`), а й для
  //: розгорнутого опису предмета: за назвою знаходимо запис і його цифри.
  useEffect(() => {
    if (loaded.current) return;
    loaded.current = true;
    let alive = true;
    void Promise.all([fetchItemCatalog(), fetchItemsUk()])
      .then(([rows, texts]) => {
        if (!alive) return;
        setCatalog(rows);
        setUkTexts(texts);
      })
      .catch(() => {
        /* каталог не критичний: опис усе одно можна знайти пошуком */
      });
    return () => {
      alive = false;
    };
  }, []);

  const byName = useMemo(() => {
    const map = new Map<string, ItemSearchResult>();
    for (const entry of catalog ?? []) map.set(itemKey(entry.name_en), entry);
    return map;
  }, [catalog]);

  function openAdd(entry?: ItemSearchResult) {
    setConfirmIndex(null);
    setForm({ index: null, draft: entry ? draftFromEntry(entry) : { ...EMPTY } });
  }

  function openEdit(index: number) {
    setConfirmIndex(null);
    setForm({ index, draft: draftFromItem(items[index]) });
  }

  async function addFromCatalog(entry: ItemSearchResult): Promise<boolean> {
    //: DDB-звичка: повторне «Додати» збільшує кількість, а не плодить рядки.
    const same = items.findIndex((item) => itemKey(item.name_en) === itemKey(entry.name_en));
    return same >= 0 ? onUpdate(same, { quantity: items[same].quantity + 1 }) : onAdd(bodyFromEntry(entry));
  }

  async function remove(index: number) {
    const ok = await onRemove(index);
    if (!ok) return;
    setConfirmIndex(null);
    if (form?.index === index) setForm(null);
    if (detail?.index === index) setDetail(null);
  }

  async function submit() {
    if (!form) return;
    if (!form.draft.name_en.trim()) return;
    const ok =
      form.index === null
        ? await onAdd(bodyFromDraft(form.draft, true))
        : await onUpdate(form.index, bodyFromDraft(form.draft, false));
    if (ok) setForm(null);
  }

  /** Повний запис довідника: у каталозі лише короткий, без тексту книги. */
  async function entryFor(item: SheetItem): Promise<CompendiumEntry | null> {
    const key = itemKey(item.name_en);
    const known = byName.get(key);
    if (item.entry_id) {
      try {
        return await fetchEntry(item.entry_id);
      } catch {
        /* запис могли перенести — пробуємо за назвою */
      }
    }
    if (known) {
      try {
        return await fetchEntry(known.id);
      } catch {
        /* далі пошук */
      }
    }
    try {
      const payload = await searchItems(item.name_en, 5);
      const hit = payload.items.find((row) => itemKey(row.name_en) === key);
      return hit ? await fetchEntry(hit.id) : null;
    } catch {
      return null;
    }
  }

  async function toggleDetail(index: number) {
    if (detail?.index === index) {
      setDetail(null);
      return;
    }
    const item = items[index];
    const translated = ukTexts[itemKey(item.name_en)]?.text ?? "";
    const known = byName.get(itemKey(item.name_en));
    setDetail({
      index,
      text: translated,
      english: null,
      translated: Boolean(translated.trim()),
      showEnglish: false,
      loading: true,
      stats: known ? statsOf(dataOf(known)) : [],
    });
    const entry = await entryFor(item);
    const raw = entry?.text_en?.trim() ?? "";
    const english = raw && !isStatLine(raw) ? raw : null;
    const stats = entry ? statsOf((entry.data ?? {}) as Record<string, unknown>) : [];
    setDetail((current) =>
      current?.index === index
        ? {
            index,
            text: current.text || english || "",
            english,
            translated: current.translated,
            showEnglish: current.showEnglish,
            loading: false,
            stats: current.stats.length ? current.stats : stats,
          }
        : current,
    );
  }

  const attunedCount = items.filter((item) => item.attuned).length;

  return (
    <>
      <h3 className="sheet-work__title">
        <span>Інвентар</span>
        <span className="short">
          настроювання {attunedCount} з {attunementLimit} · вага {carrying.weight} з {carrying.capacity} фнт
        </span>
      </h3>

      <MoneyRow money={money} disabled={disabled} onSave={onMoney} />

      <ItemCatalogBrowser onAdd={addFromCatalog} onCustom={() => openAdd()} disabled={disabled} />
      {form ? (
        <div className="inv-form">
          <p className="inv-form__title">{form.index === null ? "Новий предмет" : "Змінити предмет"}</p>
          <div className="inv-form__grid">
            <label className="field inv-form__wide">
              <span>Назва</span>
              <input
                value={form.draft.name_en}
                onChange={(event) => setForm({ ...form, draft: { ...form.draft, name_en: event.target.value } })}
              />
            </label>
            <label className="field">
              <span>Тип</span>
              <select
                value={form.draft.kind}
                onChange={(event) => setForm({ ...form, draft: { ...form.draft, kind: event.target.value } })}
              >
                {Object.entries(ITEM_KIND_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field inv-form__num">
              <span>Кількість</span>
              <NumberField
                value={form.draft.quantity}
                min={0}
                max={99}
                size="sm"
                title="Кількість"
                onChange={(value) => setForm({ ...form, draft: { ...form.draft, quantity: value } })}
              />
            </label>
            <label className="field inv-form__num">
              <span>Вага, фнт</span>
              <NumberField
                value={form.draft.weight_lb}
                min={0}
                max={999}
                size="sm"
                title="Вага предмета"
                onChange={(value) => setForm({ ...form, draft: { ...form.draft, weight_lb: value } })}
              />
            </label>
            {form.draft.kind === "weapon" ? (
              <label className="field inv-form__wide">
                <span>Урон (порожньо — рахуємо з довідника й модифікатора)</span>
                <input
                  value={form.draft.damage}
                  placeholder={form.draft.damageHint || "напр. 1d8+3 slashing"}
                  onChange={(event) => setForm({ ...form, draft: { ...form.draft, damage: event.target.value } })}
                />
              </label>
            ) : null}
            {MAGIC_KINDS.has(form.draft.kind) ? (
              <label className="field inv-form__num">
                <span>Магічний бонус</span>
                <NumberField
                  value={form.draft.magic_bonus}
                  min={0}
                  max={3}
                  size="sm"
                  title="Магічний бонус: броня й щит — до КЗ, зброя — до атаки й урону"
                  onChange={(value) => setForm({ ...form, draft: { ...form.draft, magic_bonus: value } })}
                />
              </label>
            ) : null}
            {form.draft.kind === "armor" ? (
              <>
                <label className="field inv-form__num">
                  <span>Базовий КЗ</span>
                  <NumberField
                    value={form.draft.armorBase}
                    min={10}
                    max={20}
                    size="sm"
                    title="Базовий КЗ броні"
                    onChange={(value) => setForm({ ...form, draft: { ...form.draft, armorBase: value } })}
                  />
                </label>
                <label className="field inv-form__num">
                  <span>Межа СПР</span>
                  <NumberField
                    value={form.draft.dexCap ?? 0}
                    min={0}
                    max={10}
                    size="sm"
                    disabled={form.draft.dexCap === null}
                    title="Межа бонусу Спритності"
                    onChange={(value) => setForm({ ...form, draft: { ...form.draft, dexCap: value } })}
                  />
                </label>
                <label className="field inv-form__check">
                  <input
                    type="checkbox"
                    checked={form.draft.dexCap === null}
                    onChange={(event) =>
                      setForm({
                        ...form,
                        draft: { ...form.draft, dexCap: event.target.checked ? null : 0 },
                      })
                    }
                  />
                  <span>без межі СПР</span>
                </label>
              </>
            ) : null}
            <label className="field inv-form__wide">
              <span>Властивості / нотатки</span>
              <input
                value={form.draft.notes}
                placeholder="напр. Versatile (1d10), Light"
                onChange={(event) => setForm({ ...form, draft: { ...form.draft, notes: event.target.value } })}
              />
            </label>
            <label className="field inv-form__check">
              <input
                type="checkbox"
                checked={form.draft.equipped}
                onChange={(event) => setForm({ ...form, draft: { ...form.draft, equipped: event.target.checked } })}
              />
              <span>споряджено</span>
            </label>
            {form.draft.kind === "weapon" && bonds.pact ? (
              <label className="field inv-form__check">
                <input
                  type="checkbox"
                  checked={form.draft.pact_weapon}
                  onChange={(event) =>
                    setForm({ ...form, draft: { ...form.draft, pact_weapon: event.target.checked } })
                  }
                />
                <span title="Угода клинка (Pact of the Blade): володієте цією зброєю, атаки магічні">
                  зброя угоди (Pact Weapon)
                </span>
              </label>
            ) : null}
            {form.draft.kind === "weapon" && bonds.hex ? (
              <label className="field inv-form__check">
                <input
                  type="checkbox"
                  checked={form.draft.hex_weapon}
                  onChange={(event) => setForm({ ...form, draft: { ...form.draft, hex_weapon: event.target.checked } })}
                />
                <span title="Хекс-воїн (Hex Warrior): атаки цією зброєю — Харизмою; обирається після тривалого відпочинку">
                  зброя Хекс-воїна (Hex Warrior)
                </span>
              </label>
            ) : null}
            {form.draft.kind === "weapon" && bonds.kensei ? (
              <label className="field inv-form__check">
                <input
                  type="checkbox"
                  checked={form.draft.kensei_weapon}
                  onChange={(event) =>
                    setForm({ ...form, draft: { ...form.draft, kensei_weapon: event.target.checked } })
                  }
                />
                <span title={`Шлях кенсея: володієте, зброя ченця; можна обрати ${bonds.kensei}`}>
                  зброя кенсея (Kensei Weapon)
                </span>
              </label>
            ) : null}
          </div>
          <div className="inv-form__actions">
            <button
              type="button"
              className="button button--primary"
              disabled={disabled || !form.draft.name_en.trim()}
              onClick={() => void submit()}
            >
              {form.index === null ? "Додати в інвентар" : "Зберегти"}
            </button>
            <button type="button" className="button" onClick={() => setForm(null)}>
              Скасувати
            </button>
          </div>
        </div>
      ) : null}

      {items.length ? (
        <ul className="item-list">
          {items.map((item, index) => {
            const entry = byName.get(itemKey(item.name_en));
            const data = entry ? dataOf(entry) : {};
            const rarity = RARITY_LABELS[String(data.rarity ?? "").toLowerCase()] ?? "";
            const meta = [
              ITEM_KIND_LABELS[item.kind] ?? item.kind,
              rarity,
              data.attunement === true && item.attuned ? "настроєно" : "",
              data.attunement === true && !item.attuned ? "потрібне настроювання" : "",
              !data.attunement && item.attuned ? "настроєно" : "",
              item.pact_weapon ? "зброя угоди" : "",
              item.hex_weapon ? "Хекс-воїн" : "",
              item.kensei_weapon ? "зброя кенсея" : "",
              item.damage,
              item.armor_base ? `КЗ ${item.armor_base}` : "",
              item.dex_cap !== null && item.armor_base ? `СПР ≤ ${item.dex_cap}` : "",
              item.weight_lb ? `${item.weight_lb} фнт` : "",
              item.notes,
            ].filter(Boolean);
            const isOpen = detail?.index === index;
            const stats = detail?.index === index && detail.stats.length ? detail.stats : entry ? statsOf(data) : [];
            //: Настроювання показуємо, коли предмет його потребує (це знає
            //: довідник) або коли гравець уже настроївся. Порожній чип на
            //: кожній мотузці був би шумом.
            const needsAttunement = data.attunement === true;
            const showAttune = needsAttunement || item.attuned;
            const attuneBlocked = !item.attuned && attunedCount >= attunementLimit;
            const statsRows = stats.filter(([label]) => label !== "Настроювання");
            if (showAttune) {
              statsRows.push(["Настроювання", item.attuned ? "настроєно" : "потрібне, ще не настроєно"]);
            }
            return (
              <li
                key={`${item.name_en}-${index}`}
                className={`item-row ${form?.index === index ? "is-editing" : ""} ${isOpen ? "is-open" : ""}`}
              >
                <span className="item-row__line">
                  <span className="item-main">
                    <button
                      type="button"
                      className="item-name item-name--button"
                      onClick={() => void toggleDetail(index)}
                      title={isOpen ? "Згорнути опис" : "Показати опис"}
                    >
                      {item.name_uk ?? itemLabel(item.name_en)}
                      {item.quantity > 1 ? ` × ${item.quantity}` : ""}
                      <span className="item-name__caret">{isOpen ? "▴" : "▾"}</span>
                    </button>
                    <span className="item-meta">{meta.join(" · ")}</span>
                    <HomebrewTag value={item.homebrew} />
                    <BookChip item={item} marked />
                    {item.charges ? (
                      <ChargesCounter
                        charges={item.charges}
                        disabled={disabled}
                        onChange={(used) => void onUpdate(index, { charges_used: used })}
                      />
                    ) : null}
                  </span>
                  <span className="inv-row__actions">
                    {showAttune ? (
                      <button
                        type="button"
                        className={`chip ${item.attuned ? "chip--active" : ""}`}
                        disabled={disabled || attuneBlocked}
                        onClick={() => void onUpdate(index, { attuned: !item.attuned })}
                        title={
                          attuneBlocked
                            ? `Уже настроєно ${attunementLimit} предмети — спершу зніміть настроювання з іншого`
                            : item.attuned
                              ? "Зняти настроювання"
                              : "Настроїтися на предмет"
                        }
                      >
                        {item.attuned ? "настроєно" : "настроїти"}
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className={`chip ${item.equipped ? "chip--active" : ""}`}
                      disabled={disabled}
                      onClick={() => void onUpdate(index, { equipped: !item.equipped })}
                      title={item.equipped ? "Зняти" : "Спорядити"}
                    >
                      {item.equipped ? "споряджено" : "не споряджено"}
                    </button>
                    <button
                      type="button"
                      className="inv-icon"
                      disabled={disabled}
                      onClick={() => openEdit(index)}
                      title="Змінити предмет"
                    >
                      ✎
                    </button>
                    {confirmIndex === index ? (
                      <>
                        <button
                          type="button"
                          className="chip chip--danger"
                          disabled={disabled}
                          onClick={() => void remove(index)}
                          title="Підтвердити"
                        >
                          прибрати?
                        </button>
                        <button
                          type="button"
                          className="inv-icon"
                          onClick={() => setConfirmIndex(null)}
                          title="Скасувати"
                        >
                          ×
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        className="inv-icon inv-icon--danger"
                        disabled={disabled}
                        onClick={() => setConfirmIndex(index)}
                        title="Прибрати з інвентаря"
                      >
                        ×
                      </button>
                    )}
                  </span>
                </span>

                {isOpen ? (
                  <div className="item-detail">
                    {item.kind === "weapon" &&
                    (bonds.pact ||
                      bonds.hex ||
                      bonds.kensei ||
                      item.pact_weapon ||
                      item.hex_weapon ||
                      item.kensei_weapon) ? (
                      <div className="chip-row item-detail__bonds">
                        {bonds.pact || item.pact_weapon ? (
                          <button
                            type="button"
                            className={`chip ${item.pact_weapon ? "chip--active" : ""}`}
                            disabled={disabled}
                            aria-pressed={Boolean(item.pact_weapon)}
                            onClick={() => void onUpdate(index, { pact_weapon: !item.pact_weapon })}
                            title="Угода клинка (Pact of the Blade): володієте цією зброєю, атаки магічні. Позначка з іншої зброї зніметься."
                          >
                            Зброя угоди (Pact Weapon)
                          </button>
                        ) : null}
                        {bonds.hex || item.hex_weapon ? (
                          <button
                            type="button"
                            className={`chip ${item.hex_weapon ? "chip--active" : ""}`}
                            disabled={disabled}
                            aria-pressed={Boolean(item.hex_weapon)}
                            onClick={() => void onUpdate(index, { hex_weapon: !item.hex_weapon })}
                            title="Хекс-воїн (Hex Warrior): атаки цією зброєю — Харизмою; обирається після тривалого відпочинку. Позначка з іншої зброї зніметься."
                          >
                            Хекс-воїн (Hex Warrior)
                          </button>
                        ) : null}
                        {bonds.kensei || item.kensei_weapon ? (
                          <button
                            type="button"
                            className={`chip ${item.kensei_weapon ? "chip--active" : ""}`}
                            disabled={
                              disabled ||
                              (!item.kensei_weapon &&
                                items.filter((other) => other.kensei_weapon).length >= (bonds.kensei ?? 0))
                            }
                            aria-pressed={Boolean(item.kensei_weapon)}
                            onClick={() => void onUpdate(index, { kensei_weapon: !item.kensei_weapon })}
                            title={`Шлях кенсея (Path of the Kensei): володієте, зброя ченця. Обрано ${
                              items.filter((other) => other.kensei_weapon).length
                            } з ${bonds.kensei ?? 0}.`}
                          >
                            Зброя кенсея (Kensei Weapon)
                          </button>
                        ) : null}
                      </div>
                    ) : null}
                    {statsRows.length ? (
                      <dl className="item-detail__stats">
                        {statsRows.map(([label, value]) => (
                          <div key={label} className="item-detail__stat">
                            <dt>{label}</dt>
                            <dd>{value}</dd>
                          </div>
                        ))}
                      </dl>
                    ) : null}
                    {detail.loading && !detail.text ? (
                      <p className="hint">Шукаємо опис…</p>
                    ) : detail.text ? (
                      <RuleText text={detail.showEnglish && detail.english ? detail.english : detail.text} />
                    ) : null}
                    {detail.english && detail.translated ? (
                      <button
                        type="button"
                        className="link-button item-detail__toggle"
                        onClick={() => setDetail({ ...detail, showEnglish: !detail.showEnglish })}
                      >
                        {detail.showEnglish ? "показати українською" : "показати оригінал"}
                      </button>
                    ) : null}
                    {!detail.text && detail.english ? (
                      <p className="hint">Перекладу ще немає — показуємо оригінал.</p>
                    ) : null}
                    <HomebrewCredit credit={item.homebrew_credit} />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="hint">Порожньо. Відкрийте каталог і додайте предмет.</p>
      )}
    </>
  );
}

/** Опис предмета з каталогу: ті самі «Що це дає», що й в інвентарі. */
function EntryFacts({ entry }: { entry: ItemSearchResult }) {
  const body = bodyFromEntry(entry);
  return (
    <ItemFacts
      nameEn={entry.name_en}
      entryId={entry.id}
      kind={body.kind}
      damage={body.damage ?? null}
      armorBase={body.armor_base ?? null}
      dexCap={body.dex_cap ?? null}
      weightLb={body.weight_lb}
      open
    />
  );
}

/** «Що це дає» — числа й опис речі, без панелі інвентаря.
 *
 * Потрібен там, де предмет показують у списку, а панелі ще немає: на кроці
 * «Спорядження» візарда. Числа беруться з запису довідника (урон,
 * властивості, КЗ, ціна, вага), опис — з українського словника, а якщо його
 * немає — з книги англійською. Для власного предмета лишаються його власні
 * поля, бо запису в довіднику в нього немає.
 */
export function ItemFacts({
  nameEn,
  entryId,
  kind,
  damage,
  armorBase,
  dexCap,
  weightLb,
  open = false,
}: {
  nameEn: string;
  entryId?: string | null;
  kind: string;
  damage?: string | null;
  armorBase?: number | null;
  dexCap?: number | null;
  weightLb?: number;
  /** Розгорнуто одразу (довідник: гравець уже натиснув «Що це»). */
  open?: boolean;
}) {
  const [uk, setUk] = useState<Record<string, { name?: string; text?: string }>>({});
  const [entry, setEntry] = useState<CompendiumEntry | null>(null);
  const [loading, setLoading] = useState(true);
  const [showEnglish, setShowEnglish] = useState(false);

  useEffect(() => {
    let alive = true;
    void fetchItemsUk().then((texts) => {
      if (alive) setUk(texts);
    });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    void (async () => {
      let found: CompendiumEntry | null = null;
      if (entryId) {
        try {
          found = await fetchEntry(entryId);
        } catch {
          found = null;
        }
      }
      if (!found) {
        try {
          const payload = await searchItems(nameEn, 8);
          const key = itemKey(nameEn);
          const words = key.split(" ").filter(Boolean);
          const hit =
            payload.items.find((row) => itemKey(row.name_en) === key) ??
            payload.items.find((row) => {
              const theirs = new Set(itemKey(row.name_en).split(" "));
              return words.every((word) => theirs.has(word));
            }) ??
            payload.items.find((row) => itemKey(row.name_en).includes(key) || key.includes(itemKey(row.name_en)));
          if (hit) found = await fetchEntry(hit.id);
        } catch {
          found = null;
        }
      }
      if (!alive) return;
      setEntry(found);
      setLoading(false);
    })();
    return () => {
      alive = false;
    };
  }, [nameEn, entryId]);

  const translated = uk[itemKey(nameEn)]?.text ?? "";
  const raw = entry?.text_en?.trim() ?? "";
  const english = raw && !isStatLine(raw) ? raw : "";

  const stats: [string, string][] = (() => {
    const fromEntry = entry ? statsOf((entry.data ?? {}) as Record<string, unknown>) : [];
    if (fromEntry.length) return fromEntry;
    const own: [string, string][] = [];
    const kindLabel = ITEM_KIND_LABELS[kind];
    if (kindLabel) own.push(["Тип", kindLabel]);
    if (damage) own.push(["Урон", weaponDamage(damage)]);
    if (armorBase) own.push(["Клас захисту", String(armorBase)]);
    if (dexCap !== null && dexCap !== undefined) own.push(["Межа СПР", String(dexCap)]);
    if (weightLb) own.push(["Вага", `${weightLb} фнт`]);
    return own;
  })();

  // Без опису й без чисел, яких немає в самому рядку (тип і вага там уже є), —
  // «Що це дає» нічого не дає: не показуємо його зовсім.
  const telling = stats.filter(([label]) => label !== "Тип" && label !== "Вага");
  if (!loading && !translated && !english && !telling.length) return null;

  return (
    <details className="reckoning item-facts" open={open}>
      <summary>Що це дає</summary>
      {loading && !translated ? <p className="hint">Шукаємо опис…</p> : null}
      {stats.length ? (
        <dl className="item-detail__stats">
          {stats.map(([label, value]) => (
            <div key={label} className="item-detail__stat">
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {translated || english ? <RuleText text={showEnglish && english ? english : translated || english} /> : null}
      {english && translated ? (
        <button
          type="button"
          className="link-button item-detail__toggle"
          onClick={() => setShowEnglish((value) => !value)}
        >
          {showEnglish ? "показати українською" : "показати оригінал"}
        </button>
      ) : null}
    </details>
  );
}
