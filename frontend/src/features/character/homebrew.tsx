/**
 * «Додати з homebrew»: запис з бібліотеки гравця на homebrew.voronin.app стає копією в персонажі
 * (docs/homebrew.md). Бібліотека вантажиться лише після натискання: homebrew може не відповідати,
 * і лист не має на нього чекати.
 *
 * Що куди потрапляє, вирішує сервер: закляття — у власні закляття, предмет — в інвентар, решта —
 * у власні вміння (і їхні «N разів до відпочинку» — лічильниками).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { fetchHomebrew, fetchHomebrewUpdates } from "../../api";
import type { HomebrewEntry } from "../../api";
import { BookChip } from "../../components/BookChip";
import { LoadError } from "../../components/StatusNotes";
import { setHomebrewShown, useHomebrewShown } from "../../homebrewPref";
import type { HomebrewCreditInfo, HomebrewFeatOption, LevelUpSubclassOption } from "../wizard/types";

import { OwnValueInput, pickValue, withOwnValues } from "./choiceInputs";
import { RuleText } from "./panels";

const HOMEBREW_SITE = "https://homebrew.voronin.app";
const REST_UK = { short: "короткого", long: "тривалого" } as const;

/** «homebrew · в. 3» біля рядка, взятого з homebrew. */
export function HomebrewTag({ value }: { value?: string | null }) {
  const version = value ? /@(\d+)$/.exec(value)?.[1] : undefined;
  if (!version) return null;
  return (
    <span className="spell-tag spell-tag--homebrew" title={`З homebrew.voronin.app, версія ${version}`}>
      homebrew · в. {version}
    </span>
  );
}

/** «homebrew» біля виду з каталогу homebrew.voronin.app (візард): нижче за книги й позначено. */
export function HomebrewMark() {
  return (
    <span className="spell-tag spell-tag--homebrew" title="З homebrew.voronin.app — не з книг">
      homebrew
    </span>
  );
}

/**
 * Галочка «Показати homebrew» над списком кроку: без неї — лише книги dnd (рішення власника: не
 * засмічувати списки). `status` — що сказав сервер: `off` (homebrew на сайті немає) — галочки немає.
 * `onChange` — перечитати крок з новим вибором (підвищення рівня перечитує саме, за ключем запиту).
 */
export function HomebrewToggle({ status, onChange }: { status?: string; onChange?: () => void }) {
  const shown = useHomebrewShown();
  if (!status || status === "off") return null;
  return (
    <label className="homebrew-toggle">
      <input
        type="checkbox"
        checked={shown}
        onChange={(event) => {
          setHomebrewShown(event.target.checked);
          onChange?.();
        }}
      />{" "}
      Показати homebrew
      <span className="homebrew-toggle__hint"> — варіанти з homebrew.voronin.app після книжкових</span>
    </label>
  );
}

/** Посилання на оригінал — лише http(s): сервер перевіряє це теж, але адресі ззовні сліпо не віримо. */
const WEB_URL = /^https?:\/\/[^\s/?#]+\S*$/;

/**
 * Подяка за відкритий матеріал під текстом запису: «Джерело: Deep Magic, Kobold Press · OGL 1.0a»,
 * де назва ліцензії веде на її повний текст (OGL вимагає, щоб він був досяжний), посилання на оригінал
 * і позначка, якщо матеріал з іншої системи. Ліцензії (OGL, CC-BY) вимагають її скрізь, де видно текст.
 */
export function HomebrewCredit({ credit }: { credit?: HomebrewCreditInfo | null }) {
  if (!credit) return null;
  return (
    <p className="homebrew-credit">
      {credit.source_line}
      {" · "}
      {WEB_URL.test(credit.license_url) ? (
        <a
          href={credit.license_url}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`Ліцензія ${credit.license_name} (нове вікно)`}
        >
          {credit.license_name}
        </a>
      ) : (
        credit.license_name
      )}
      {credit.url && WEB_URL.test(credit.url) ? (
        <>
          {" · "}
          <a href={credit.url} target="_blank" rel="noopener noreferrer" aria-label="Оригінал (нове вікно)">
            Оригінал ↗
          </a>
        </>
      ) : null}
      {credit.system ? <span className="homebrew-credit__system">{credit.system}</span> : null}
    </p>
  );
}

export function HomebrewAdd({
  characterId,
  categories,
  busy,
  onAdd,
}: {
  characterId: string;
  /** Які категорії показувати на цій вкладці: `spell`, `item` або вміння. */
  categories: readonly string[];
  busy: boolean;
  onAdd: (key: string) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const library = useQuery({
    queryKey: ["homebrew", characterId],
    queryFn: () => fetchHomebrew(characterId),
    enabled: open,
    retry: false,
  });

  if (!open) {
    return (
      <button type="button" className="button homebrew-add__open" onClick={() => setOpen(true)}>
        + Додати з homebrew
      </button>
    );
  }

  const entries = (library.data?.entries ?? []).filter((entry) => categories.includes(entry.category));

  async function add(entry: HomebrewEntry) {
    setError(null);
    try {
      if (await onAdd(entry.key)) await queryClient.invalidateQueries({ queryKey: ["homebrew", characterId] });
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    }
  }

  return (
    <section className="homebrew-add" aria-label="Homebrew з вашої бібліотеки">
      <div className="homebrew-add__head">
        <h4>Ваш homebrew</h4>
        <button type="button" className="link-button" onClick={() => setOpen(false)}>
          Сховати
        </button>
      </div>
      {library.isPending ? <p className="status">Читаємо вашу бібліотеку homebrew…</p> : null}
      {library.error ? (
        <LoadError what="прочитати бібліотеку homebrew" error={library.error} onRetry={() => void library.refetch()} />
      ) : null}
      {library.data?.status === "off" ? <p className="hint">Homebrew на сайті ще не підключено.</p> : null}
      {library.data?.status === "no_id" ? (
        <p className="hint">
          Бібліотека homebrew привʼязана до акаунта id.voronin.app: увійдіть через id, і тут зʼявиться все, що ви
          створили або зберегли.
        </p>
      ) : null}
      {library.data?.status === "unavailable" ? (
        <LoadError
          what="прочитати бібліотеку homebrew"
          error={new Error("homebrew.voronin.app зараз не відповідає.")}
          onRetry={() => void library.refetch()}
        />
      ) : null}
      {library.data?.status === "ok" && !entries.length ? (
        <p className="hint">
          Тут поки нічого.{" "}
          <a href={HOMEBREW_SITE} target="_blank" rel="noopener noreferrer">
            Створіть або збережіть запис на homebrew.voronin.app
          </a>
          , і він зʼявиться тут.
        </p>
      ) : null}
      {entries.length ? (
        <ul className="homebrew-add__list">
          {entries.map((entry) => (
            <li key={entry.key} className="homebrew-add__item">
              <div className="homebrew-add__title">
                <strong>{entry.name}</strong>{" "}
                <span className="meta">
                  {entry.category_uk} · в. {entry.version}
                </span>
              </div>
              {entry.features.length ? (
                <ul className="homebrew-add__features">
                  {entry.features.map((feature) => (
                    <li key={feature.name}>
                      {feature.name}: {feature.uses} раз(и) до {REST_UK[feature.per]} відпочинку, з {feature.level}{" "}
                      рівня
                    </li>
                  ))}
                </ul>
              ) : null}
              <HomebrewCredit credit={entry.credit} />
              {entry.text ? (
                <details>
                  <summary>Текст автора</summary>
                  <p className="homebrew-add__text">{entry.text}</p>
                </details>
              ) : null}
              {entry.taken ? (
                <span className="meta">Уже в персонажа</span>
              ) : (
                <button type="button" className="button" disabled={busy} onClick={() => void add(entry)}>
                  Додати
                </button>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {error ? (
        <p className="status status--error" role="alert">
          {error}
        </p>
      ) : null}
    </section>
  );
}

/** Підклас з каталогу homebrew на підвищенні рівня: опис, вміння з текстами, закляття й подяка — усе з плану. */
export function HomebrewSubclassBrief({
  option,
  highlightLevel,
}: {
  option: LevelUpSubclassOption;
  highlightLevel?: number;
}) {
  const levels = Object.entries(option.spells?.by_level ?? {}).sort(([a], [b]) => Number(a) - Number(b));
  return (
    <div className="subclass-brief">
      <p className="hint">
        <HomebrewMark /> {option.name_uk ?? option.name_en} — з homebrew.voronin.app, не з книг.
        {option.homebrew?.system ? ` ${option.homebrew.system}.` : null}
      </p>
      {option.description_uk ? (
        <div className="subclass-brief__text">
          <RuleText text={option.description_uk} />
        </div>
      ) : null}
      {option.features.length ? (
        <>
          <h4 className="species-card__h4">Вміння за рівнями</h4>
          <ul className="plain-list">
            {option.features.map((feature) => (
              <li key={`${feature.level}-${feature.name_en}`}>
                <details className="reckoning" open={feature.level === highlightLevel}>
                  <summary>
                    {feature.level} рівень · {feature.name_uk ?? feature.name_en}
                    {feature.level === highlightLevel ? <span className="meta"> · отримуєте зараз</span> : null}
                  </summary>
                  {feature.text_uk || feature.text ? <RuleText text={feature.text_uk || feature.text || ""} /> : null}
                </details>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {levels.length ? (
        <>
          <h4 className="species-card__h4">
            {option.spells?.mode === "expanded"
              ? "Додаткові закляття у списку"
              : "Закляття підкласу (завжди підготовлені)"}
          </h4>
          <ul className="plain-list">
            {levels.map(([level, names]) => (
              <li key={level}>
                {level} рівень: {names.join(", ")}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <HomebrewCredit credit={option.homebrew_credit} />
    </div>
  );
}

const FEAT_STATUS: Record<string, string> = {
  unavailable: "homebrew.voronin.app зараз не відповідає — показано лише риси з книг.",
  no_id: "Риси з вашої бібліотеки homebrew з’являться, коли ви ввійдете через id.voronin.app.",
};

/** Риси з бібліотеки гравця на homebrew: окремою групою після книжкових, з текстом, подякою й вибором. */
export function HomebrewFeatGroup({
  status,
  options,
  value,
  choices,
  onPick,
  onChoices,
  labelOf,
}: {
  status: string;
  options: HomebrewFeatOption[];
  value: string | null;
  choices: Record<string, string[]>;
  onPick: (key: string) => void;
  onChoices: (choices: Record<string, string[]>) => void;
  /** Підпис варіанта вибору: характеристика, навичка, тип урону. */
  labelOf: (value: string) => string;
}) {
  const [typed, setTyped] = useState<Record<string, string>>({});
  if (status === "hidden") return null; // без галочки «Показати homebrew»
  if (FEAT_STATUS[status]) return <p className="hint">{FEAT_STATUS[status]}</p>;
  if (!options.length) return null;
  const chosen = options.find((option) => option.key === value) ?? null;
  const set = (id: string, values: string[]) => onChoices({ ...choices, [id]: values });
  return (
    <div className="levelup-homebrew-feats">
      <h4 className="species-card__h4">З вашої бібліотеки homebrew</h4>
      <div className="levelup-grid">
        {options.map((option) => (
          <button
            key={option.key}
            type="button"
            className={`chip chip--column ${value === option.key ? "chip--active" : ""}`}
            onClick={() => onPick(option.key)}
          >
            <span>
              {option.name} <HomebrewMark />
              <BookChip item={option} marked />
            </span>
            {option.homebrew.system ? <span className="meta">{option.homebrew.system}</span> : null}
          </button>
        ))}
      </div>
      {chosen ? (
        <div className="subclass-brief">
          {chosen.prerequisite ? <p className="hint">Вимога: {chosen.prerequisite}</p> : null}
          <RuleText text={chosen.text} />
          {chosen.choices.map((choice) => {
            const picked = choices[choice.id] ?? [];
            const title = choice.count > 1 ? `Оберіть ${choice.count}` : "Оберіть";
            if (!choice.options) {
              return (
                <label key={choice.id} className="field">
                  <span>{title} (через кому)</span>
                  <input
                    value={typed[choice.id] ?? picked.join(", ")}
                    onChange={(event) => {
                      setTyped({ ...typed, [choice.id]: event.target.value });
                      set(
                        choice.id,
                        event.target.value
                          .split(",")
                          .map((item) => item.trim())
                          .filter(Boolean),
                      );
                    }}
                  />
                </label>
              );
            }
            return (
              <div key={choice.id} className="effect-choice" role="group" aria-label={title}>
                <span className="hint">{title}: </span>
                {(choice.custom ? withOwnValues(choice.options, picked) : choice.options).map((option) => (
                  <button
                    key={option}
                    type="button"
                    className={`chip ${picked.includes(option) ? "chip--active" : ""}`}
                    aria-pressed={picked.includes(option)}
                    onClick={() =>
                      set(
                        choice.id,
                        picked.includes(option)
                          ? picked.filter((item) => item !== option)
                          : choice.count === 1
                            ? [option]
                            : [...picked, option].slice(-choice.count),
                      )
                    }
                  >
                    {labelOf(option)}
                  </button>
                ))}
                {choice.custom ? (
                  <OwnValueInput
                    onAdd={(value) =>
                      set(choice.id, picked.includes(value) ? picked : pickValue(picked, value, choice.count))
                    }
                  />
                ) : null}
              </div>
            );
          })}
          {chosen.choices.length ? (
            <p className="hint">Вибір можна відкласти: тоді лист попросить його в «Від предметів і рис».</p>
          ) : null}
          <HomebrewCredit credit={chosen.homebrew_credit} />
        </div>
      ) : null}
    </div>
  );
}

/** «Є новіша версія»: копії на листі не змінюються самі — підказуємо, що автор щось оновив. */
export function HomebrewUpdatesHint({ characterId }: { characterId: string }) {
  const updates = useQuery({
    queryKey: ["homebrew-updates", characterId],
    queryFn: () => fetchHomebrewUpdates(characterId),
    staleTime: 10 * 60 * 1000,
    retry: false,
  });
  const rows = updates.data?.updates ?? [];
  if (!rows.length) return null;
  return (
    <section className="sheet-card homebrew-updates">
      <h2 className="sheet-card__title">
        <span>Новіші версії з homebrew</span>
      </h2>
      <ul className="sheet-rows">
        {rows.map((row) => (
          <li key={row.key}>
            {row.where} «{row.name}»: у вас в. {row.version}, у бібліотеці в. {row.latest}
          </li>
        ))}
      </ul>
      <p className="hint">
        Копія на листі лишається такою, як ви її взяли. Щоб узяти нову версію вміння, закляття чи предмета, приберіть
        стару й додайте її знову з homebrew.
      </p>
    </section>
  );
}
