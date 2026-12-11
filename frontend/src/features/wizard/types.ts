/** Типи відповідей API візарда й листа.
 *
 * Домен спілкується англійськими ключами; тут лише форма, а не правила.
 * `options` кожного кроку — те, з чого гравець обирає, `answers` — те, що вже
 * обрано. Обидві структури приходять у формі, яку приймає `PUT` кроку.
 */
import type { PortraitCard } from "../../components/Portrait";

export interface EntryBrief {
  id: string;
  source_id: string;
  category: string;
  name_en: string;
  name_uk: string | null;
  display_name?: string;
  data: Record<string, unknown>;
}

export interface AbilityChoice {
  count: number;
  amount: number;
  from: string[];
}

/** Уміння виду: оригінал книги й переклад, якщо він уже є. */
export interface TraitView {
  name_en: string;
  text: string;
  name_uk?: string;
  text_uk?: string;
}

export interface SpeciesView {
  /** Портрет-приклад виду (адреса SVG). */
  portrait?: string | null;
  key: string;
  name_en: string;
  source_id: string;
  /** Природна зброя, кістка якої залежить від книги виду (VGM чи MPMM). */
  natural_weapon?: { name_en: string; default_source: string; dice: Record<string, string> };
  subrace_of: string | null;
  size: string;
  speed: number;
  ability_bonuses: Record<string, number>;
  ability_choice: AbilityChoice | null;
  skill_proficiencies: string[];
  skill_any: number;
  weapon_proficiencies: string[];
  tool_proficiencies: string[];
  tools_any: number;
  languages: string[];
  languages_any_standard: number;
  /** Свої мови виду з homebrew і мови на вибір із підказкою книги. */
  languages_custom?: string[];
  languages_custom_any?: { count: number; text_uk: string }[];
  darkvision: number;
  resistances: string[];
  ability_unresolved: boolean;
  shared_cantrips?: string[];
  cantrip_choice?: { from_class: string; count: number } | null;
  granted_spells?: { name: string; level: number; min_level: number }[];
  /** Особливості з книги: назва й текст (мова — `text_lang`). */
  traits?: TraitView[];
  description?: string;
  /** Український переклад опису (порожньо, якщо перекладу ще немає). */
  description_uk?: string;
  /** Мова тексту книги: uk / en / ru. */
  text_lang?: string | null;
  /** Звідки взято текст, якщо власного запису немає (підраса в тексті батька). */
  text_from?: string | null;
  /** Підраса обовʼязкова: без неї вид не має всіх чисел. */
  subspecies_required?: boolean;
  subspecies?: SpeciesView[];
  /** Українська назва виду з homebrew (у перекладах її немає). */
  name_uk?: string | null;
  /** Вид із homebrew.voronin.app: ключ версії й система правил («Інша система: …»; 5e 2014 — null). */
  homebrew?: { key: string; system: string | null } | null;
  /** Подяка за відкритий матеріал (OGL, CC-BY) — показувати поруч із текстом. */
  homebrew_credit?: HomebrewCreditInfo | null;
}

export interface GrantedSpellOption {
  name_en: string;
  level: number;
  source: string;
  prepared: boolean;
}

export interface SpellcastingMechanics {
  ability: string;
  progression: string | null;
  prepares: boolean;
}

export interface SubclassGrants {
  prepared: string[];
  expanded: string[];
}

export interface SubclassView {
  id: string;
  name_en: string;
  /** Українська назва підкласу — з шару перекладу (не з TERMS за id). */
  name_uk?: string | null;
  /** Книга, з якої підклас: потрібна, коли назви повторюються (PHB/PSA). */
  source_id?: string;
  grants?: SubclassGrants;
}

export interface ClassView {
  /** Емблема класу (адреса SVG для маски). */
  emblem?: string | null;
  key: string;
  name_en: string;
  hit_die: number;
  saving_throws: string[];
  skill_choices: { count: number; from: string[] }[];
  skill_any: number;
  skill_limit: number;
  skill_options: string[];
  armor_training: string[];
  weapon_training: string[];
  tool_training: string[];
  spellcasting: SpellcastingMechanics | null;
  cantrips_at_level_1: number;
  spells_known_at_level_1: number | null;
  /** Перший рівень, на якому клас чарує (паладин і рейнджер — 2); `null` — не чарує. */
  casts_from_level?: number | null;
  subclass: { title: string; level: number; options: SubclassView[] } | null;
  /** Усі підкласи з довідника — для бази знань (`/api/v1/kb/classes`). */
  subclasses_all?: { id: string; name_en: string; name_uk: string | null; source_id: string }[];
  features: { name_en: string; level: number; name_uk?: string }[];
  /** Опис класу з книги. */
  description?: string;
  /** Опис класу українською — машинна чернетка, оригінал вище. */
  description_uk?: string;
  /** Текст умінь, які клас дає на 1 рівні (і базових розділів книги). */
  feature_texts?: {
    name_en: string;
    level: number;
    text: string;
    name_uk?: string;
    text_uk?: string;
  }[];
}

export interface BackgroundView {
  key: string;
  name_en: string;
  source_id: string;
  skill_proficiencies: string[];
  tool_proficiencies: string[];
  skill_any: number;
  /** Навички з переліку книги («дві з …»): обираються лише з них. */
  skill_choices?: { count: number; from: string[] }[];
  tools_any: number;
  languages_any_standard: number;
  feature_en: string | null;
  /** Власна передісторія: текст пише гравець, правила вибору стандартні. */
  custom?: boolean;
  /** Опис і текст риси з книги. */
  description?: string;
  feature_text?: string;
  /** Український переклад — машинна чернетка, оригінал вище. */
  description_uk?: string | null;
  feature_uk?: string | null;
  feature_text_uk?: string | null;
  /** Спорядження з рядка `Equipment:`; choices — варіанти вибору книги. */
  equipment?: {
    text: string;
    choices: string[];
    text_uk?: string;
    choices_uk?: string[];
    quantity?: number;
  }[];
  money?: { gp?: number; sp?: number; cp?: number; pp?: number; ep?: number };
  /** Передісторія з homebrew: українська назва, названі мови, вибір її ефектів, позначка й подяка. */
  name_uk?: string | null;
  languages?: string[];
  /** Свої мови запису й мови на вибір із підказкою книги. */
  languages_custom?: string[];
  languages_custom_any?: { count: number; text_uk: string }[];
  choices?: BackgroundChoice[];
  homebrew?: { key: string; system: string | null } | null;
  homebrew_credit?: HomebrewCreditInfo | null;
}

/** Ефект передісторії з `choose`: «навичка — Проникливість або Переконання». */
export interface BackgroundChoice {
  id: string;
  kind: string;
  category?: string | null;
  count: number;
  options: string[] | null;
  /** Мова «будь-яка»: крім списку — свій текст («Інша мова…»). */
  custom?: boolean;
}

export interface AbilitiesOptions {
  methods: string[];
  standard_array: number[];
  point_buy: {
    budget: number;
    costs: Record<string, number>;
    min: number;
    max: number;
  };
  species_bonuses: Record<string, number>;
  hint?: string;
}

export interface ClassSkillsOption {
  key: string;
  limit: number;
  options: string[];
  any: boolean;
}

export interface SpeciesSkillsOption {
  key: string;
  fixed: string[];
  any: number;
  languages_any: number;
  /** Підказки книги до мов на вибір («рідна мова духа»). */
  language_hints?: string[];
  tools_any: number;
}

export interface BackgroundOptions {
  backgrounds: BackgroundView[];
  /** Каталог homebrew: `hidden` — без галочки «Показати homebrew», `unavailable` — не відповів. */
  homebrew_status?: "ok" | "off" | "unavailable" | "hidden";
  alignments: string[];
  class_skills: ClassSkillsOption | null;
  species_skills: SpeciesSkillsOption | null;
}

export interface EquipmentOptions {
  items_url: string;
  hint?: string;
  class?: { key: string; armor_training: string[]; weapon_training: string[] };
}

export interface CastingView {
  class_key: string;
  name_en: string;
  ability: string | null;
  prepares: boolean;
  cantrips_limit: number;
  spells_known_limit: number | null;
  prepared_limit: number | null;
  source: string;
}

export interface SpellsOptions {
  casting: CastingView | null;
  cantrips?: EntryBrief[];
  spells?: EntryBrief[];
  granted?: GrantedSpellOption[];
  expanded?: string[];
  hint?: string;
}

// --- чернетка -------------------------------------------------------------

export interface StepStatus {
  step: string;
  complete: boolean;
  unlocked: boolean;
  optional: boolean;
}

export interface PickPayload {
  kind: string;
  value: string;
  source: { kind: string; key: string };
}

export interface ItemPayload {
  name_en: string;
  kind: string;
  quantity?: number;
  weight_lb?: number;
  equipped?: boolean;
  attuned?: boolean;
  entry_id?: string | null;
  armor_base?: number | null;
  dex_cap?: number | null;
  notes?: string | null;
  damage?: string | null;
}

export interface MoneyPayload {
  pp: number;
  gp: number;
  ep: number;
  sp: number;
  cp: number;
}

export interface SpellPayload {
  name_en: string;
  level: number;
  class_key: string;
  entry_id?: string | null;
  prepared?: boolean;
  always_prepared?: boolean;
}

/**
 * Подяка за відкритий матеріал (OGL 1.0a, CC-BY-4.0, ORC), на якому збудовано запис homebrew:
 * `source` — сам матеріал, `based_on` — копія гравця на його основі. Ліцензія вимагає показувати її
 * скрізь, де видно текст запису.
 */
export interface SheetEffect {
  id: string;
  kind: string;
  /** Готовий рядок: «КЗ +1», «Сила стає 19», «Темний зір 60 фт». */
  text: string;
  source: { kind: string; key: string; label: string; line: string };
  homebrew: boolean;
  active: boolean;
  /** Чому не діє: «діє, коли налаштуєте». */
  reason: string | null;
  /** Запис описано не повністю: решту — з тексту. */
  partial: boolean;
  credit: HomebrewCreditInfo | null;
  /** Ефект із вибором гравця: ключ, скільки обрати, варіанти (null — вільне значення) і що обрано. */
  choice?: EffectChoice | null;
}

export interface EffectChoice {
  key: string;
  count: number;
  options: string[] | null;
  chosen: string[];
  /** Мова «будь-яка»: крім списку — свій текст («Інша мова…»). */
  custom?: boolean;
}

export interface HomebrewCreditInfo {
  kind: "source" | "based_on";
  document_key: string | null;
  document_title: string;
  /** Коротка назва книги для чипа («Tome of Heroes»); `chip` — вона або повна назва. */
  document_short?: string | null;
  chip?: string;
  publisher: string | null;
  authors: string | null;
  game_system: string | null;
  license: string;
  url: string | null;
  /** «Джерело: Deep Magic, Kobold Press · OGL 1.0a» — готовий рядок від сервера. */
  line: string;
  /** Його частини: «Джерело: Deep Magic, Kobold Press» і «OGL 1.0a». */
  source_line: string;
  license_name: string;
  /** Повний текст ліцензії й Section 15 книги на homebrew.voronin.app/licenses. */
  license_url: string;
  /** «Інша система: Advanced 5th Edition», якщо матеріал не для 5e 2014; інакше null. */
  system: string | null;
}

export interface HomebrewSpeciesPart {
  key: string;
  name: string;
  traits: { name: string; text: string; level: number }[];
  credit: HomebrewCreditInfo | null;
}

export interface EffectAction {
  id: string;
  kind: "action" | "feature";
  name: string;
  text: string;
  /** action | bonus | reaction | free | minute | special | other */
  activation: string;
  range: string;
  attack_bonus: number | null;
  save: { ability: string | null; dc: number | null } | null;
  damage: { dice: string; type: string | null } | null;
  /** Скільки зарядів предмета коштує. */
  cost_charges: number | null;
  /** Ключ лічильника «N разів до відпочинку» у feature_resources. */
  resource_key: string | null;
  /** «від предмета «Ring of the Ram»». */
  source: string;
  homebrew: boolean;
}

export interface SheetSpell {
  name_en: string;
  level: number;
  class_key: string | null;
  entry_id: string | null;
  prepared: boolean;
  always_prepared: boolean;
  /** class | species | subclass | feat | fighting-style | invocation | effect (від предметів і рис) */
  source: string;
  /** Закляття з предмета: свій КС і бонус атаки (паличка: КС 15). */
  dc?: number;
  attack_bonus?: number;
  /** Власне закляття: у довіднику його немає, текст дав гравець. */
  custom?: boolean;
  /** Власне закляття з homebrew.voronin.app: `hb:<id>@<n>`. */
  homebrew?: string | null;
  homebrew_credit?: HomebrewCreditInfo | null;
  /** Як чарується поза класом або що змінює виклик (Болісний розряд). */
  note?: string;
  /** Короткі дані з довідника — для вкладки «Дії». */
  casting_time?: string;
  range?: string;
  duration?: string;
  components?: string;
  concentration?: boolean;
  ritual?: boolean;
  school?: string;
  description?: string;
  at_higher_levels?: string;
  /** Український текст закляття й абзацу «На вищих рівнях» (content/translations/spells). */
  description_uk?: string | null;
  at_higher_levels_uk?: string | null;
  damage?: { dice: string; type: string } | null;
  save?: string | null;
  attack_roll?: boolean;
}

export interface BackgroundDetails {
  key: string;
  name_en: string;
  source_id: string;
  /** Передісторія з homebrew: ключ копії й подяка (чип — коротка назва книги). */
  homebrew?: string | null;
  homebrew_credit?: HomebrewCreditInfo | null;
  feature_en: string | null;
  feature_text: string;
  description: string;
  equipment: string;
  skills: string[];
  tools: string[];
  languages: string[];
  skill_any: number;
  tools_any: number;
  languages_any: number;
  /** Український переклад — машинна чернетка, оригінал вище. */
  name_uk?: string | null;
  feature_uk?: string | null;
  feature_text_uk?: string | null;
  description_uk?: string | null;
  equipment_uk?: string | null;
}

export interface SheetFeature {
  name_en: string;
  level: number;
  class_key: string;
  class_name: string;
  source?: "class" | "subclass";
  subclass_name?: string | null;
  /** Українська назва підкласу для підпису на листі. */
  subclass_name_uk?: string | null;
  description?: string;
  /** Українські назва й текст правила — з `content/translations/classes/`. */
  name_uk?: string | null;
  text_uk?: string | null;
  /** Книга класу чи підкласу (`phb-2014`, `xgte`) — для чипа; підклас з homebrew — ключ копії й подяка. */
  source_id?: string | null;
  homebrew?: string | null;
  homebrew_credit?: HomebrewCreditInfo | null;
}

/** Власне вміння: немає в книгах (дар майстра, сила предмета), текст дав гравець. */
export type TrackerKind = "counter" | "pips" | "track" | "score";

export interface TrackerLevel {
  at: number;
  label: string;
  text: string;
  mark: "threshold" | "final" | null;
}

/** Визначення трекера: те, що надсилає форма (без id і значення). */
export interface TrackerDefinition {
  name: string;
  kind: TrackerKind;
  /** null — без межі. */
  min: number | null;
  max: number | null;
  start: number;
  levels: TrackerLevel[];
  recharge: "never" | "short" | "long";
  recharge_to: "start" | "min" | "max";
  recharge_by: number | null;
  group: string | null;
  unit: string | null;
  description: string;
  print: "value" | "blank" | null;
}

export interface SheetTracker extends TrackerDefinition {
  id: string;
  value: number;
  preset: string | null;
  level: TrackerLevel | null;
  next_level: TrackerLevel | null;
  modifier: number | null;
  prints_value: boolean;
}

export interface TrackerPreset {
  key: string;
  system: string;
  name: string;
  description: string;
  trackers: Partial<TrackerDefinition>[];
}

export interface SheetCustomFeature {
  id: string;
  name: string;
  source: "custom";
  /** Звідки: «дар майстра», «Перстень вогню». */
  origin: string | null;
  level: number | null;
  text: string;
  /** Скільки разів між відпочинками; null — без лічильника. */
  uses: number | null;
  recharge: "short" | "long" | null;
  used: number;
  /** Ключ лічильника в `feature_used` (той самий, що в ресурсах). */
  resource_key: string | null;
  /** Узято з homebrew.voronin.app: `hb:<id>@<n>`. */
  homebrew?: string | null;
  homebrew_credit?: HomebrewCreditInfo | null;
}

export interface SheetFeatureResource {
  key: string;
  name_en: string;
  /** Українська назва вміння (Rage → Лють), якщо переклад є. */
  name_uk?: string | null;
  class_key: string;
  class_name: string;
  level: number;
  total: number;
  used: number;
  recharge: "short" | "long";
  action: "action" | "bonus" | "reaction" | "other";
}

export interface RestReport {
  kind: "short" | "long";
  hp_before: number;
  hp_after: number;
  temporary: number;
  hit_dice_before: number;
  hit_dice_after: number;
  slots_before: number;
  slots_after: number;
  features_reset: string[];
  exhaustion_before: number;
  exhaustion_after: number;
  /** Заряди предметів, що відновилися: «Wand of Magic Missiles: +5 (1d6+1: 5)». */
  items_recharged?: string[];
  /** Трекери, що повернулися: «Факел: 20 → 60». */
  trackers_reset?: string[];
}

/** Заряди предмета з його ефектів. */
export interface ItemCharges {
  max: number;
  used: number;
  left: number;
  /** «+1d6+1 на світанку (на тривалому відпочинку)». */
  recharge: string;
  /** Що стається з останнім зарядом — лише підказка. */
  on_empty?: string | null;
}

export interface SheetItem {
  name_en: string;
  /** Українська назва речі з передісторії («знаки розрізнення») — дає бекенд. */
  name_uk?: string;
  kind: string;
  quantity: number;
  weight_lb: number;
  equipped: boolean;
  attuned: boolean;
  /** Запис довідника, з якого предмет узяли: звідти ж беремо опис. */
  entry_id?: string | null;
  armor_base: number | null;
  dex_cap: number | null;
  notes: string | null;
  damage: string | null;
  pact_weapon?: boolean;
  hex_weapon?: boolean;
  kensei_weapon?: boolean;
  /** Магічний бонус +1…+3 (поле або «+N» у назві). */
  magic_bonus?: number;
  charges?: ItemCharges | null;
  /** Предмет з homebrew.voronin.app: `hb:<id>@<n>`. */
  homebrew?: string | null;
  homebrew_credit?: HomebrewCreditInfo | null;
}

export interface SpeciesAnswers {
  name: string;
  /** Стать (необовʼязково) — лише для порад портрета. */
  gender?: Gender | null;
  species_key: string | null;
  subspecies_key: string | null;
  ability_choices: string[];
  /** Правила 2022: +2 і +1 або три +1 (для видів без фіксованих бонусів). */
  ability_spread: Record<string, number>;
  spell_choices: string[];
  /** Риса виду (варіантна людина, власна лінія). */
  species_feat?: string | null;
  species_feat_ability?: string | null;
  /** Книга виду («MPMM»); порожньо — книга запису. */
  species_source?: string | null;
  /** Вибори риси виду: «feat:skilled:Skills or Tools» → назви. */
  species_feat_choices?: Record<string, string[]>;
}

export interface ClassAnswers {
  class_key: string | null;
  subclass_key: string | null;
}

export interface AbilitiesAnswers {
  method: string | null;
  scores: Record<string, number>;
  rolls: number[];
}

export interface CustomBackgroundItem {
  name_en: string;
  quantity: number;
}

export interface CustomBackgroundPayload {
  name: string;
  description: string;
  feature_name: string;
  feature_text: string;
  /** Предмети обрані з каталогу (фільтри й властивості — як в інвентарі). */
  items: CustomBackgroundItem[];
  equipment: string;
  money_gp: number;
}

export interface BackgroundAnswers {
  background_key: string | null;
  custom_background?: CustomBackgroundPayload | null;
  alignment: string | null;
  picks: PickPayload[];
  /** Вибір для ефектів передісторії з homebrew: id ефекту → обране. */
  effect_choices?: Record<string, string[]>;
}

export interface EquipmentAnswers {
  items: ItemPayload[];
  money: MoneyPayload;
  submitted: boolean;
}

export interface SpellsAnswers {
  spells: SpellPayload[];
}

export interface DraftAnswers {
  species: SpeciesAnswers;
  class: ClassAnswers;
  abilities: AbilitiesAnswers;
  background: BackgroundAnswers;
  equipment: EquipmentAnswers;
  spells: SpellsAnswers;
}

export interface DraftView {
  id: string;
  revision: number;
  name: string;
  answers: DraftAnswers;
  steps: StepStatus[];
  next_step: string | null;
  ready_to_finish: boolean;
  /** Бонуси характеристик від виду й розподілу (без базових значень). */
  ability_bonuses?: Partial<Record<string, number>>;
  /** Назви обраних записів homebrew: `hb:…@n` → українська назва. */
  homebrew_names?: Record<string, string>;
}

export interface StepView<TOptions = unknown> {
  draft: DraftView;
  step: string;
  locked: boolean;
  complete: boolean;
  answers: Record<string, unknown>;
  options: TOptions;
  errors: string[];
}

// --- лист -----------------------------------------------------------------

export interface SheetAbility {
  base: number;
  bonus: number;
  total: number;
  modifier: number;
}

export type Gender = "female" | "male";

export interface SheetCharacter {
  id: string;
  name: string;
  total_level: number;
  alignment: string | null;
  /** Стать (необовʼязково) — для порад портрета. */
  gender?: Gender | null;
  /** Обраний портрет; null — типовий. */
  avatar?: string | null;
  /** Що показати: обраний або типовий портрет. */
  portrait?: PortraitCard;
  species: {
    key: string;
    name_en: string;
    subspecies: string | null;
    /** Українська назва виду з homebrew (у перекладах її немає). */
    name_uk?: string;
    /** Вид і підраса з homebrew: вміння й подяка — з копії в персонажі. */
    homebrew?: HomebrewSpeciesPart[];
  } | null;
  background: { key: string; name_en: string; custom_name?: string } | null;
  classes: {
    key: string;
    name_en: string;
    level: number;
    subclass: string | null;
    /** Назва підкласу з книги й переклад (бекенд бере їх із довідника). */
    subclass_name?: string;
    subclass_name_uk?: string | null;
    hit_die: number;
    /** Клас узято всупереч вимогам мультикласу (правило дому). */
    requirements_ignored?: boolean;
  }[];
  /** Що саме обійшли: клас і його вимоги («INT 13»). */
  multiclass_waivers?: { class_key: string; requirements: string[] }[];
  version: number;
}

export interface SheetSpellcasting {
  caster_level: number;
  /** Книга мага: скільки заклять у ній і скільки дали рівні (6 + 2 за рівень). */
  spellbook?: { count: number; from_levels: number } | null;
  slots: {
    by_level: Record<string, number>;
    pact: { slots: number; level: number } | null;
    highest_level: number;
  };
  classes: {
    key: string;
    name_en: string;
    ability: string;
    level: number;
    save_dc: number;
    attack_bonus: number;
    cantrips_limit: number;
    spells_known_limit: number | null;
    prepared_limit: number | null;
    prepares: boolean;
    /** Найвищий рівень закляття цього класу на його рівні. */
    max_spell_level: number;
  }[];
}

export interface SheetViewPayload {
  character: SheetCharacter;
  abilities: Record<string, SheetAbility>;
  proficiency_bonus: number;
  saving_throws: Record<string, { value: number; proficient: boolean; disadvantage?: boolean }>;
  /** Броня/щит без володіння: завада на СИЛ/СПР, чарувати не можна. */
  armor_untrained?: string[];
  /** Чи пропонувати позначки зброї: угода клинка, хексблейд. */
  weapon_bonds?: { pact: boolean; hex: boolean; kensei?: number };
  skills: Record<string, { value: number; proficient: boolean; expertise?: boolean; disadvantage?: boolean }>;
  /** Експертиза: скільки дали рівні, що обрано, з чого можна обрати. */
  expertise?: { slots: number; chosen: string[]; options: string[] };
  /** Бойовий стиль, втаємничення, метамагія, прийоми… (ключ «клас:група»). */
  class_choices?: ClassChoiceGroup[];
  armor_class: { value: number; parts: { label: string; value: number }[]; notes?: string[] };
  /** Риса виду на 1 рівні (варіантна людина, власна лінія); null — вид не дає. */
  /** Книга виду, якщо від неї залежить кістка природної зброї. */
  species_source?: {
    chosen: string | null;
    default: string | null;
    options: { source: string; die: string }[];
    weapon: string;
  } | null;
  species_feat?: {
    chosen: string | null;
    ability: string | null;
    feat_abilities: Record<string, string[]>;
  } | null;
  initiative: number;
  speed: number;
  passive_perception: number;
  passive_investigation?: number;
  passive_insight?: number;
  darkvision: number;
  blindsight?: number;
  tremorsense?: number;
  truesight?: number;
  /** Політ, плавання, лазіння, копання (з ефектів), фути. */
  speeds?: Record<string, number>;
  resistances: string[];
  immunities?: string[];
  vulnerabilities?: string[];
  /** Ключі станів PHB (frightened…): назви — CONDITION_LABELS у CharacterView. */
  condition_immunities?: string[];
  /** Опір за умови: у люті, тотем Ведмедя, Стихійна спорідненість. */
  resistance_notes?: string[];
  /** Що дають предмети й риси (книжкові з шару ефектів і копії homebrew): чинні й ні, з джерелом. */
  effects?: SheetEffect[];
  /** Перевага й особливі правила кидків (Відчуття небезпеки, Надійний талант…). */
  roll_notes?: string[];
  /** Скільком предметам можна настроїтися (артифіцер — більше 3). */
  attunement_limit?: number;
  hit_points: {
    maximum: number;
    current: number;
    temporary: number;
    bloodied: boolean;
    parts: { label: string; value: number }[];
  };
  hit_dice: Record<string, number>;
  spellcasting: SheetSpellcasting;
  spells: SheetSpell[];
  resources: {
    slots: Record<string, { total: number; used: number }>;
    pact: { total: number; used: number } | null;
    hit_dice: Record<string, { total: number; used: number }>;
  };
  state: {
    death_saves: { successes: number; failures: number };
    inspiration: boolean;
    exhaustion: number;
    overrides: Record<string, number>;
    notes: Record<string, string>;
  };
  overridden: string[];
  features: SheetFeature[];
  /** Власні вміння гравця — окремо від книжкових. */
  custom_features?: SheetCustomFeature[];
  /** Трекери кампанії (Забруднення, вплив у фракціях, дні простою); старий сервер — без поля. */
  trackers?: SheetTracker[];
  /** Вибрані риси з текстом: показуємо разом з уміннями. */
  feat_details?: {
    key: string;
    name_en: string;
    name_uk?: string | null;
    source_id?: string;
    description: string;
    /** Український текст риси (content/translations/feats). */
    description_uk?: string | null;
  }[];
  feature_resources: SheetFeatureResource[];
  /** Дії й уміння з ефектів предметів і рис: атака чи КС і урон уже пораховані. */
  effect_actions?: EffectAction[];
  background_details: BackgroundDetails | null;
  attacks: {
    name_en: string;
    /** Книжна зброя під власною назвою предмета («Меч угоди» → Longsword). */
    base_name_en?: string;
    attack_bonus: number;
    damage: string;
    range: string;
    ability: string;
    notes: string;
    equipped: boolean;
    /** weapon — зброя з інвентаря; unarmed — удар без зброї й природна зброя; spell — Shillelagh. */
    kind?: "weapon" | "unarmed" | "spell";
  }[];
  attacks_per_action: number;
  proficiencies: { kind: string; value: string; source: { kind: string; key: string } }[];
  carrying: { capacity: number; weight: number };
  inventory: {
    money: Record<string, number>;
    items: SheetItem[];
  };
  modifiers: {
    kind: string;
    value: number;
    key: string | null;
    note: string | null;
    source: { kind: string; key: string };
  }[];
  feats: string[];
  warnings: string[];
}

export interface FinishedCharacter {
  character_id: string;
  sheet: SheetViewPayload;
}

// --- підвищення рівня -----------------------------------------------------

export interface LevelUpSlotRow {
  level: number;
  before: number;
  after: number;
}

export interface LevelUpSubclassOption {
  id: string;
  name_en: string;
  name_uk: string | null;
  /** Усі вміння підкласу з рівнями: що він дає зараз і далі. */
  features: LevelUpSubclassFeature[];
  /** Підклас з каталогу homebrew: опис і подяка приходять тут же (книжкові — окремим запитом). */
  homebrew?: { key: string; system: string | null } | null;
  homebrew_credit?: HomebrewCreditInfo | null;
  description_uk?: string | null;
  spells?: { mode: string | null; by_level: Record<string, string[]> } | null;
}

export interface LevelUpSubclassFeature {
  name_en: string;
  level: number;
  /** Вміння саме того рівня, який обирають цим підвищенням. */
  new?: boolean;
  name_uk?: string;
  /** Текст правила: оригінал книги (`text`) і переклад, якщо є (`text_uk`). */
  text?: string;
  text_uk?: string;
}

export interface LevelUpSubclass {
  title: string | null;
  level: number;
  required: boolean;
  current: string | null;
  options: LevelUpSubclassOption[];
  /** Каталог homebrew: `unavailable` — не відповів, показано лише книги. */
  homebrew_status?: "ok" | "off" | "unavailable" | "hidden";
}

export interface LevelUpLimits {
  cantrips: { before: number; after: number };
  spells_known: { before: number | null; after: number | null };
  prepared: { before: number | null; after: number | null };
}

export interface LevelUpPlan {
  class_key: string;
  class_name: string;
  is_new_class: boolean;
  current_level: number;
  new_level: number;
  total_level_before: number;
  total_level_after: number;
  hit_die: number;
  constitution_modifier: number;
  hp: { average: number; best_roll: number };
  features: { name_en: string; level: number; name_uk?: string; text?: string; text_uk?: string }[];
  subclass: LevelUpSubclass | null;
  subclass_features: {
    name_en: string;
    level?: number;
    description: string;
    name_uk?: string;
    text_uk?: string;
    subclass_name?: string;
  }[];
  asi: { slots: number; taken: number; pending: boolean };
  proficiency_bonus: { before: number; after: number };
  limits: LevelUpLimits;
  slots: LevelUpSlotRow[];
  pact: { before: [number, number] | null; after: [number, number] | null };
  caster_level: { before: number; after: number };
  max_spell_level: number;
  resources_added: { key: string; name_en: string; name_uk?: string }[];
  allowed: boolean;
  blocked_reason: string | null;
  requirements: string[];
  /** Новий клас барда/слідопита/плута дає одну навичку (PHB, p. 164). */
  skill_options?: string[];
  /** Вибори класу, яким цей рівень додає місць (виклики, стиль, метамагія). */
  class_choices?: ClassChoiceGroup[];
  /** Бард при мультикласі: один музичний інструмент. */
  tool_options?: string[];
}

export interface LevelUpView {
  character_id: string;
  name: string;
  version: number;
  total_level: number;
  max_level: number;
  can_level_up: boolean;
  plans: LevelUpPlan[];
  /** Риса → характеристики, одну з яких вона підвищує на 1. */
  feat_abilities?: Record<string, string[]>;
  /** Риси з бібліотеки гравця на homebrew (стан: ok / off / no_id / unavailable). */
  homebrew_feats?: { status: string; options: HomebrewFeatOption[] };
}

export interface LevelUpReport {
  class_key: string;
  class_name: string;
  is_new_class: boolean;
  from_level: number;
  to_level: number;
  total_level_before: number;
  total_level_after: number;
  hp_max_before: number;
  hp_max_after: number;
  hp_current_before: number;
  hp_current_after: number;
  proficiency_bonus_before: number;
  proficiency_bonus_after: number;
  features: string[];
  subclass_key: string | null;
  ability_increases: [string, number][];
  feat_key: string | null;
  slots: LevelUpSlotRow[];
  spells_added: string[];
  resources_added: string[];
  /** Рівень узято без вимог мультикласу — лист це покаже. */
  requirements_ignored: boolean;
  ignored_requirements: string[];
}

export interface ClassSpell {
  id: string;
  name_en: string;
  name_uk: string | null;
  data: Record<string, unknown>;
}

export interface FeatEntry {
  id: string;
  name_en: string;
  name_uk: string | null;
  source_id: string;
}

export type ClassChoiceGroup = {
  key: string;
  class_key: string;
  group: string;
  /** Назва групи українською (з сервера). */
  group_uk?: string | null;
  /** Хто дав вибір, якщо не клас: риса чи бойовий стиль. */
  origin?: { kind: "feat" | "style" | "sub" | "boon" | "feature" | "inv"; key: string; name_uk: string } | null;
  slots: number;
  /** Без ліміту (переписані ритуали): `slots` — лише стеля. */
  open_ended?: boolean;
  chosen: string[];
  options: {
    name_en: string;
    name_uk?: string | null;
    text_en: string;
    text_uk?: string | null;
    prerequisite?: string | null;
    source?: string;
    /** Чого бракує (рівня, дару угоди, закляття); null — доступно. */
    locked?: string | null;
    school?: string | null;
  }[];
};

export interface HomebrewFeatChoice {
  id: string;
  kind: string;
  count: number;
  options: string[] | null;
  /** Мова «будь-яка»: крім списку — свій текст («Інша мова…»). */
  custom?: boolean;
}

export interface HomebrewFeatOption {
  key: string;
  name: string;
  name_en: string;
  text: string;
  prerequisite?: string | null;
  choices: HomebrewFeatChoice[];
  homebrew: { key: string; system: string | null };
  homebrew_credit: HomebrewCreditInfo | null;
}
