import type { PortraitCard } from "./components/Portrait";
import type { ClassChoiceGroup } from "./features/wizard/types";
import type {
  ClassSpell,
  DraftView,
  FeatEntry,
  FinishedCharacter,
  HomebrewCreditInfo,
  LevelUpReport,
  LevelUpView,
  RestReport,
  SheetViewPayload,
  StepView,
  TrackerDefinition,
  TrackerKind,
  TrackerPreset,
} from "./features/wizard/types";
import { withHomebrew } from "./homebrewPref";

//: Токен сесії Mini App (Telegram): там cookie може не дійти (iframe у Telegram
//: у браузері), тож сесія їде заголовком. На звичайному сайті — порожньо, працює cookie.
const SESSION_KEY = "dndsheet.session";
let sessionToken: string | null = (() => {
  try {
    return window.sessionStorage.getItem(SESSION_KEY);
  } catch {
    return null;
  }
})();

export function setSessionToken(token: string | null): void {
  sessionToken = token;
  try {
    if (token) window.sessionStorage.setItem(SESSION_KEY, token);
    else window.sessionStorage.removeItem(SESSION_KEY);
  } catch {
    // приватний режим — токен житиме, доки відкрита сторінка
  }
}

/** Помилка API з кодом відповіді: екрани відрізняють «межа» (409) від «сервер недоступний». */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...(sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    let detail = `Запит ${url} завершився зі статусом ${response.status}`;
    try {
      const payload = await response.json();
      if (payload?.detail) detail = String(payload.detail);
    } catch {
      /* тіло не JSON — лишаємо статус */
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

function getJson<T>(url: string): Promise<T> {
  return request<T>(url, { method: "GET" });
}

// --- вхід -----------------------------------------------------------------

export interface AuthUser {
  id: string;
  name: string;
  username: string | null;
  photo_url: string | null;
  /** Є справжній Telegram: без нього (вхід через id лише Google) старі персонажі й бот недоступні. */
  telegram?: boolean;
}

export interface AuthConfig {
  auth_enabled: boolean;
  telegram_bot: string | null;
  telegram_ready: boolean;
  dev_login: boolean;
  /** `id` — вхід через id.voronin.app замість віджета Telegram (DNDSHEET_LOGIN на сервері). */
  login?: "telegram" | "id";
  /** Сторінка акаунта id.voronin.app (прив'язати Telegram), лише в режимі `id`. */
  id_account_url?: string | null;
  /** Sentry фронтенду (EU, лише надсилання) — є тільки в продакшні: src/errors.ts. */
  errors_dsn?: string | null;
}

export function fetchAuthConfig(): Promise<AuthConfig> {
  return getJson<AuthConfig>("/api/v1/auth/config");
}

export function fetchMe(): Promise<{ user: AuthUser | null }> {
  return getJson<{ user: AuthUser | null }>("/api/v1/auth/me");
}

/** `?existing_only=1`: вхід з екрана дозволу застосунку — нових акаунтів він не заводить. */
function loginQuery(existingOnly: boolean): string {
  return existingOnly ? "?existing_only=1" : "";
}

/** Дані з віджета Telegram як є: сервер сам перевіряє підпис. */
export function loginTelegram(payload: Record<string, unknown>, existingOnly = false): Promise<{ user: AuthUser }> {
  return request<{ user: AuthUser }>(`/api/v1/auth/telegram${loginQuery(existingOnly)}`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/** Вхід із Mini App: `initData` від Telegram; сервер повертає токен для заголовка. */
export async function loginTelegramWebApp(initData: string): Promise<{ user: AuthUser }> {
  const result = await request<{ user: AuthUser; token: string }>("/api/v1/auth/telegram-webapp", {
    method: "POST",
    body: JSON.stringify({ init_data: initData }),
  });
  setSessionToken(result.token);
  return { user: result.user };
}

/** Посилання на файл, яке відкриється без сесії (5 хвилин): PDF чи друк з Mini App. */
export async function linkWithToken(path: string): Promise<string> {
  const { token } = await request<{ token: string | null }>("/api/v1/auth/link-token", { method: "POST", body: "{}" });
  if (!token) return path;
  return `${path}${path.includes("?") ? "&" : "?"}link=${encodeURIComponent(token)}`;
}

/**
 * Адреса входу через id.voronin.app: сервер веде браузер на id і повертає на `next` (шлях цього сайту).
 * `existingOnly` — з екрана дозволу застосунку: новий акаунт не заводиться.
 */
export function idLoginUrl(next: string, existingOnly = false): string {
  const params = new URLSearchParams({ next });
  if (existingOnly) params.set("existing_only", "1");
  return `/api/v1/auth/login?${params.toString()}`;
}

export function loginDev(name: string, existingOnly = false): Promise<{ user: AuthUser }> {
  return request<{ user: AuthUser }>(`/api/v1/auth/dev${loginQuery(existingOnly)}`, {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

// --- застосунки (MCP): згода й підключені --------------------------------------

export interface OAuthRequestView {
  client: {
    client_id: string;
    name: string;
    uri: string | null;
    redirect_hosts: string[];
    local_only: boolean;
    verified_by_url: boolean;
  };
  redirect_host: string;
  scopes: { key: string; title: string }[];
  expires_at: number;
  signed_in: boolean;
}

export function fetchOAuthRequest(id: string): Promise<OAuthRequestView> {
  return getJson<OAuthRequestView>(`/api/v1/oauth/requests/${encodeURIComponent(id)}`);
}

/** Рішення гравця → адреса, куди повернути браузер до застосунку. */
export function decideOAuthRequest(id: string, approve: boolean): Promise<{ redirect: string }> {
  return request<{ redirect: string }>(`/api/v1/oauth/requests/${encodeURIComponent(id)}`, {
    method: "POST",
    body: JSON.stringify({ approve }),
  });
}

export interface ConnectedApp {
  client_id: string;
  name: string;
  scopes: string[];
  connected_at: number;
  last_used_at: number | null;
}

export function fetchConnectedApps(): Promise<{ items: ConnectedApp[] }> {
  return getJson<{ items: ConnectedApp[] }>("/api/v1/oauth/grants");
}

export function disconnectApp(clientId: string): Promise<{ items: ConnectedApp[] }> {
  return request<{ items: ConnectedApp[] }>(`/api/v1/oauth/grants?client_id=${encodeURIComponent(clientId)}`, {
    method: "DELETE",
  });
}

/** `end_session` — у режимі `id`: куди перейти, щоб вийти й з id.voronin.app. */
export async function logout(): Promise<{ user: null; end_session?: string }> {
  const result = await request<{ user: null; end_session?: string }>("/api/v1/auth/logout", {
    method: "POST",
    body: "{}",
  });
  setSessionToken(null);
  return result;
}

// --- візард ---------------------------------------------------------------

export function startWizard(): Promise<StepView> {
  return request<StepView>("/api/v1/characters/wizard", { method: "POST", body: "{}" });
}

export function readDraft(draftId: string): Promise<{ draft: DraftView }> {
  return getJson<{ draft: DraftView }>(`/api/v1/characters/wizard/${draftId}`);
}

export function readStep<T>(draftId: string, step: string): Promise<StepView<T>> {
  return getJson<StepView<T>>(withHomebrew(`/api/v1/characters/wizard/${draftId}/steps/${step}`));
}

export function writeStep<T>(draftId: string, step: string, payload: Record<string, unknown>): Promise<StepView<T>> {
  return request<StepView<T>>(withHomebrew(`/api/v1/characters/wizard/${draftId}/steps/${step}`), {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function finishDraft(draftId: string): Promise<FinishedCharacter> {
  return request<FinishedCharacter>(`/api/v1/characters/wizard/${draftId}/finish`, {
    method: "POST",
    body: "{}",
  });
}

// --- збережені персонажі --------------------------------------------------

export function fetchCharacter(id: string): Promise<{ sheet: SheetViewPayload }> {
  return getJson<{ sheet: SheetViewPayload }>(`/api/v1/characters/${id}`);
}

// --- поділитися: посилання «лише читати» ---------------------------------

export interface ShareInfo {
  token: string | null;
  path: string | null;
}

export function fetchShare(id: string): Promise<ShareInfo> {
  return getJson<ShareInfo>(`/api/v1/characters/${encodeURIComponent(id)}/share`);
}

export function createShare(id: string): Promise<ShareInfo> {
  return request<ShareInfo>(`/api/v1/characters/${encodeURIComponent(id)}/share`, { method: "POST", body: "{}" });
}

export function revokeShare(id: string): Promise<ShareInfo> {
  return request<ShareInfo>(`/api/v1/characters/${encodeURIComponent(id)}/share`, { method: "DELETE" });
}

/** Лист за посиланням — без входу, лише для перегляду. */
export function fetchShared(token: string): Promise<{ sheet: SheetViewPayload; read_only: boolean }> {
  return getJson(`/api/v1/shared/${encodeURIComponent(token)}`);
}

export function fetchSharedVersion(token: string): Promise<{ version: number }> {
  return getJson(`/api/v1/shared/${encodeURIComponent(token)}/version`);
}

/** Лише номер версії листа — для опитування «чи не змінили його з іншого пристрою». */
export function fetchCharacterVersion(id: string): Promise<{ version: number }> {
  return getJson<{ version: number }>(`/api/v1/characters/${id}/version`);
}

export interface SheetMutation {
  sheet: SheetViewPayload;
  version: number;
}

export interface RestMutation extends SheetMutation {
  rest: RestReport;
}

export function patchCharacter(id: string, body: Record<string, unknown>): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function restCharacter(id: string, kind: "short" | "long"): Promise<RestMutation> {
  return request<RestMutation>(`/api/v1/characters/${id}/rest`, {
    method: "POST",
    body: JSON.stringify({ kind }),
  });
}

// --- підвищення рівня -----------------------------------------------------

export function fetchLevelUp(id: string): Promise<LevelUpView> {
  return getJson<LevelUpView>(withHomebrew(`/api/v1/characters/${id}/level-up`));
}

export interface LevelUpMutation extends SheetMutation {
  level_up: LevelUpReport;
}

export function levelUpCharacter(id: string, body: Record<string, unknown>): Promise<LevelUpMutation> {
  return request<LevelUpMutation>(`/api/v1/characters/${id}/level-up`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** Один рядок «усіх умінь класу за рівнями»: назва, рівень, текст правила. */
export interface ClassFeatureRow {
  name_en: string;
  level: number;
  name_uk?: string;
  text?: string;
  text_uk?: string;
}

/** Усі вміння класу з текстами — вантажиться, коли список розгорнули. */
export function fetchClassFeatures(classKey: string): Promise<{ class_key: string; features: ClassFeatureRow[] }> {
  return getJson(`/api/v1/characters/wizard/class-features/${encodeURIComponent(classKey)}`);
}

/** Підклас цілком: назва, опис-вступ і всі вміння з текстами. */
export interface SubclassBriefPayload {
  id: string;
  name_en: string;
  name_uk: string | null;
  description: string;
  description_uk: string | null;
  /** Запис у корпусі пошкоджений (чужий текст без структури) — показуємо примітку. */
  corrupt?: boolean;
  features: {
    name_en: string;
    level: number;
    name_uk?: string;
    description: string;
    text_uk?: string;
    subclass_name: string;
    subclass_name_uk?: string | null;
  }[];
}

export function fetchSubclassDetails(subclassKey: string): Promise<SubclassBriefPayload> {
  return getJson(`/api/v1/characters/wizard/subclass/${subclassKey.split("/").map(encodeURIComponent).join("/")}`);
}

/** Закляття класу до рівня включно — зі «Spell Lists» книг. */
export function fetchClassSpells(classKey: string, maxLevel: number): Promise<{ items: ClassSpell[]; total: number }> {
  const params = new URLSearchParams({ max_level: String(maxLevel) });
  // Воїн і плут чарують лише як містичний лицар / таємний пройдисвіт — зі списку мага.
  const listKey = classKey === "fighter" || classKey === "rogue" ? "wizard" : classKey;
  return getJson(`/api/v1/compendium/classes/${encodeURIComponent(listKey)}/spells?${params}`);
}

/** Усі риси корпусу — для вибору на рівні покращення характеристик. */
export function fetchFeats(): Promise<FeatEntry[]> {
  return (async () => {
    const all: FeatEntry[] = [];
    for (let offset = 0; ; offset += CATALOG_PAGE) {
      const page = await getJson<{ items: FeatEntry[]; total: number }>(
        `/api/v1/compendium/entries?category=feat&limit=${CATALOG_PAGE}&offset=${offset}`,
      );
      all.push(...(page.items ?? []));
      if (!page.items?.length || all.length >= page.total) break;
    }
    return all;
  })();
}

export function spendHitDie(id: string, die: number, roll: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/hit-dice`, {
    method: "POST",
    body: JSON.stringify({ die, roll }),
  });
}

// --- закляття -------------------------------------------------------------

export interface SpellBody {
  class_key: string;
  name_en: string;
  level: number;
  entry_id?: string | null;
  prepared?: boolean;
  /** Власне закляття: його немає в книзі, текст дав гравець. */
  custom?: boolean;
  description?: string | null;
  /** Короткі дані власного закляття — вільним текстом (книжковим їх дає довідник). */
  school?: string | null;
  casting_time?: string | null;
  range?: string | null;
  duration?: string | null;
  components?: string | null;
  concentration?: boolean;
  ritual?: boolean;
}

/** Клас власного закляття, яке не належить жодному класу персонажа. */
export const OTHER_SPELL_CLASS = "other";

/** Що можна змінити у власному закляття (назву й клас теж). */
export type CustomSpellFields = Partial<Omit<SpellBody, "entry_id" | "prepared" | "custom">>;

export function updateCustomSpell(
  id: string,
  nameEn: string,
  classKey: string,
  fields: CustomSpellFields,
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/spells`, {
    method: "PATCH",
    body: JSON.stringify({ name_en: nameEn, class_key: classKey, fields, version }),
  });
}

// --- власні вміння ----------------------------------------------------------

// --- трекери кампанії ------------------------------------------------------

export function fetchTrackerPresets(): Promise<{ presets: TrackerPreset[]; kinds: TrackerKind[] }> {
  return getJson("/api/v1/characters/tracker-presets");
}

export function addTrackers(
  id: string,
  body: { preset: string } | { tracker: Partial<TrackerDefinition> },
  version: number,
): Promise<SheetMutation & { tracker_ids: string[] }> {
  return request(`/api/v1/characters/${id}/trackers`, {
    method: "POST",
    body: JSON.stringify({ ...body, version }),
  });
}

export function updateTracker(
  id: string,
  trackerId: string,
  change: { fields?: Partial<TrackerDefinition>; value?: number; delta?: number },
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/trackers/${encodeURIComponent(trackerId)}`, {
    method: "PATCH",
    body: JSON.stringify({ ...change, version }),
  });
}

export function removeTracker(id: string, trackerId: string, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/trackers/${encodeURIComponent(trackerId)}`, {
    method: "DELETE",
    body: JSON.stringify({ version }),
  });
}

export interface CustomFeatureBody {
  name: string;
  text: string;
  origin: string | null;
  level: number | null;
  uses: number | null;
  recharge: "short" | "long" | null;
}

export function addCustomFeature(id: string, feature: CustomFeatureBody, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/custom-features`, {
    method: "POST",
    body: JSON.stringify({ feature, version }),
  });
}

export function updateCustomFeature(
  id: string,
  featureId: string,
  fields: Partial<CustomFeatureBody>,
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/custom-features/${encodeURIComponent(featureId)}`, {
    method: "PATCH",
    body: JSON.stringify({ fields, version }),
  });
}

export function removeCustomFeature(id: string, featureId: string, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/custom-features/${encodeURIComponent(featureId)}`, {
    method: "DELETE",
    body: JSON.stringify({ version }),
  });
}

export function addCharacterSpell(id: string, spell: SpellBody, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/spells`, {
    method: "POST",
    body: JSON.stringify({ ...spell, version }),
  });
}

export function removeCharacterSpell(
  id: string,
  nameEn: string,
  classKey: string,
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/spells`, {
    method: "DELETE",
    body: JSON.stringify({ name_en: nameEn, class_key: classKey, version }),
  });
}

export function prepareCharacterSpells(
  id: string,
  classKey: string,
  spells: { name_en: string; level: number; entry_id?: string | null }[],
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/spells/prepare`, {
    method: "POST",
    body: JSON.stringify({ class_key: classKey, spells, version }),
  });
}

/** Експертиза: навички (або злодійські інструменти) з подвоєним бонусом. */
export function setCharacterExpertise(id: string, expertise: string[], version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/expertise`, {
    method: "POST",
    body: JSON.stringify({ expertise, version }),
  });
}

/** Вибір для ефекту з `choose` («+1 до Сили чи Спритності»); порожній список — забути. */
export function setCharacterEffectChoice(
  id: string,
  key: string,
  values: string[],
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/effect-choices`, {
    method: "POST",
    body: JSON.stringify({ key, values, version }),
  });
}

export function setCharacterClassChoice(
  id: string,
  group: string,
  values: string[],
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/class-choices`, {
    method: "POST",
    body: JSON.stringify({ group, values, version }),
  });
}

/** Групи виборів риси виду для візарда (навички Умілого, закляття Учня магії…). */
export function fetchWizardFeatChoices(body: {
  feat: string;
  species_key: string;
  subspecies_key: string | null;
  choices: Record<string, string[]>;
}): Promise<{ groups: ClassChoiceGroup[] }> {
  return request<{ groups: ClassChoiceGroup[] }>(`/api/v1/characters/wizard/feat-choices`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** Книга виду (VGM чи MPMM): від неї залежить кістка природної зброї. */
export function setCharacterSpeciesSource(id: string, source: string | null, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/species-source`, {
    method: "POST",
    body: JSON.stringify({ source, version }),
  });
}

/** Риса виду на 1 рівні (варіантна людина, власна лінія). */
export function setCharacterSpeciesFeat(
  id: string,
  featKey: string,
  featAbility: string | null,
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/species-feat`, {
    method: "POST",
    body: JSON.stringify({ feat_key: featKey, feat_ability: featAbility, version }),
  });
}

// --- інвентар -------------------------------------------------------------

export interface ItemBody {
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
  /** Зброя угоди (Pact of the Blade) — лише одна. */
  pact_weapon?: boolean;
  /** Зброя Хекс-воїна (Hex Warrior) — лише одна. */
  hex_weapon?: boolean;
  /** Зброя кенсея (Path of the Kensei) — кілька, ліміт за рівнем. */
  kensei_weapon?: boolean;
  /** Магічний бонус +1…+3: броня й щит — до КЗ, зброя — до атаки й урону. */
  magic_bonus?: number;
  /** Скільки зарядів витрачено (0 — повний). */
  charges_used?: number;
}

export function addCharacterItem(id: string, item: ItemBody, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/items`, {
    method: "POST",
    body: JSON.stringify({ item, version }),
  });
}

export function updateCharacterItem(
  id: string,
  index: number,
  fields: Partial<ItemBody>,
  version: number,
): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/items/${index}`, {
    method: "PATCH",
    body: JSON.stringify({ fields, version }),
  });
}

export function removeCharacterItem(id: string, index: number, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${id}/items/${index}`, {
    method: "DELETE",
    body: JSON.stringify({ version }),
  });
}

/** Рядок «Моїх персонажів»: шапка листа в мініатюрі й поточний стан. */
export type CharacterRosterEntry = {
  id: string;
  name: string;
  total_level: number;
  alignment?: string | null;
  species: { key: string; name_en: string; subspecies?: string | null } | null;
  background: { key: string; name_en: string; custom_name?: string } | null;
  classes: {
    key: string;
    name_en: string;
    level: number;
    subclass?: string | null;
    subclass_name?: string;
    subclass_name_uk?: string | null;
  }[];
  hit_points?: { maximum: number; current: number; temporary: number };
  armor_class?: number;
  portrait?: PortraitCard;
};

export function fetchCharacters(): Promise<{
  items: CharacterRosterEntry[];
  total: number;
  /** Скільки персонажів можна мати (межа сервера). */
  limit?: number;
  /** Незавершена чернетка гравця — продовжити з будь-якого пристрою. */
  draft_id?: string | null;
}> {
  return getJson("/api/v1/characters");
}

/** Видалити персонажа назавжди (і посилання «лише читати» на нього). */
export function deleteCharacter(id: string): Promise<{ deleted: string }> {
  return request<{ deleted: string }>(`/api/v1/characters/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// --- портрети --------------------------------------------------------------

/** Каталог портретів: `items` — [id, група, стать f|m|x, клас]; адреса = base + id + ".svg". */
export interface AvatarCatalog {
  version: string;
  base: string;
  groups: { key: string; label: string }[];
  classes: { key: string; label: string }[];
  items: [string, string, "f" | "m" | "x", string][];
  total: number;
}

export function fetchAvatarCatalog(): Promise<AvatarCatalog> {
  return getJson("/api/v1/avatars");
}

export function fetchRecommendedAvatars(query: {
  species?: string | null;
  classKey?: string | null;
  gender?: string | null;
}): Promise<{ group: string | null; items: PortraitCard[] }> {
  const params = new URLSearchParams();
  if (query.species) params.set("species", query.species);
  if (query.classKey) params.set("class", query.classKey);
  if (query.gender) params.set("gender", query.gender);
  const suffix = params.toString();
  return getJson(`/api/v1/avatars/recommended${suffix ? `?${suffix}` : ""}`);
}

// --- експорт --------------------------------------------------------------

export type ExportFormat = "pdf" | "markdown";

/** Адреса файлу листа. Це не fetch: браузер сам віддасть вкладення. */
export function exportUrl(id: string, format: ExportFormat): string {
  return `/api/v1/characters/${encodeURIComponent(id)}/export/${format}`;
}

export function fetchRenderers(): Promise<{ formats: ExportFormat[]; available: ExportFormat[] }> {
  return getJson("/api/v1/renderers");
}

// --- довідник (пошук предметів у кроці спорядження) ----------------------

export interface ItemSearchResult {
  id: string;
  name_en: string;
  name_uk?: string | null;
  source_id?: string;
  category?: string;
  data: Record<string, unknown>;
}

export function searchItems(query: string, limit = 8): Promise<{ items: ItemSearchResult[]; total: number }> {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  return getJson(`/api/v1/compendium/items?${params.toString()}`);
}

/** Скільки записів віддає довідник за один запит (стеля API). */
const CATALOG_PAGE = 200;

let catalog: Promise<ItemSearchResult[]> | null = null;

/** Весь каталог предметів одним махом.
 *
 * Фільтри в панелі (тип, джерело, магічність, пошук) мають спрацьовувати
 * одразу, без запиту на кожне натискання. Записів півтори тисячі, у
 * «короткому» вигляді це кількасот кілобайт — тож вантажимо один раз і
 * тримаємо в памʼяті до перезавантаження сторінки.
 */
export function fetchItemCatalog(): Promise<ItemSearchResult[]> {
  if (catalog) return catalog;
  catalog = (async () => {
    const all: ItemSearchResult[] = [];
    for (let offset = 0; ; offset += CATALOG_PAGE) {
      const page = await getJson<{
        items: ItemSearchResult[];
        total: number;
      }>(`/api/v1/compendium/items?limit=${CATALOG_PAGE}&offset=${offset}`);
      all.push(...page.items);
      if (!page.items.length || all.length >= page.total) break;
    }
    return all;
  })();
  return catalog;
}

/** Повний запис довідника: у «короткому» немає тексту книги. */
export interface CompendiumEntry {
  id: string;
  name_en: string;
  name_uk?: string | null;
  text_en?: string | null;
  text_uk?: string | null;
  data: Record<string, unknown>;
}

// --- головна: книги й зведення довідника ---------------------------------

export interface BookOverview {
  id: string;
  title: string;
  title_uk: string | null;
  group: "core" | "player" | "setting" | "adventure" | string;
  price: string | null;
  price_from: boolean;
  note: string | null;
  cover: string | null;
  url: string | null;
  counts: Record<string, number>;
}

export interface BooksOverview {
  checked: string | null;
  currency: string;
  totals: Record<string, number>;
  sources: number;
  books: BookOverview[];
  other_sources: number;
  other_entries: number;
}

export function fetchBooksOverview(): Promise<BooksOverview> {
  return getJson<BooksOverview>("/api/v1/compendium/books");
}

export function fetchEntry(entryId: string): Promise<CompendiumEntry> {
  return getJson<CompendiumEntry>(`/api/v1/compendium/entries/${entryId}`);
}

let bookTitles: Promise<Record<string, string>> | null = null;

/** Коди книг → назви («phb-2014» → «Player's Handbook (2014)»). */
export function fetchBookTitles(): Promise<Record<string, string>> {
  if (bookTitles) return bookTitles;
  bookTitles = (async () => {
    try {
      const payload = await getJson<{
        books: { source_id: string; title: string }[];
      }>("/api/v1/compendium/summary");
      const map: Record<string, string> = {};
      for (const book of payload.books ?? []) map[book.source_id] = book.title;
      return map;
    } catch {
      return {};
    }
  })();
  return bookTitles;
}

/** Переклади предметів (назви в бандлі, описи — окремим файлом). */
export interface ItemUkPayload {
  items: Record<string, { name?: string; text?: string }>;
}

let itemsUk: Promise<ItemUkPayload["items"]> | null = null;

export function fetchItemsUk(): Promise<ItemUkPayload["items"]> {
  if (itemsUk) return itemsUk;
  itemsUk = (async () => {
    try {
      const response = await fetch("/items-uk.json");
      if (!response.ok) return {};
      const payload = (await response.json()) as ItemUkPayload;
      return payload.items ?? {};
    } catch {
      return {};
    }
  })();
  return itemsUk;
}

// ---------------------------------------------------------------------------
// homebrew.voronin.app: бібліотека гравця для персонажа (docs/homebrew.md)
// ---------------------------------------------------------------------------

export interface HomebrewEntry {
  /** `hb:<id>@<n>` — запис і версія, копію якої візьме персонаж. */
  key: string;
  id: string;
  version: number;
  category: string;
  category_uk: string;
  name: string;
  text: string;
  /** Вміння «N разів до відпочинку» — стануть лічильниками на листі. */
  features: { name: string; level: number; uses: number; per: "short" | "long" }[];
  /** Цей запис (будь-якої версії) уже є в персонажа. */
  taken: boolean;
  /** Подяка за відкритий матеріал; у звичайного запису гравця — null. */
  credit: HomebrewCreditInfo | null;
}

export interface HomebrewLibrary {
  /** ok; off — homebrew на сайті не підключено; no_id — гравець не входив через id; unavailable — не відповідає. */
  status: "ok" | "off" | "no_id" | "unavailable";
  entries: HomebrewEntry[];
}

export function fetchHomebrew(id: string): Promise<HomebrewLibrary> {
  return request<HomebrewLibrary>(`/api/v1/characters/${encodeURIComponent(id)}/homebrew`);
}

export interface HomebrewUpdate {
  key: string;
  id: string;
  version: number;
  latest: number;
  name: string;
  /** Де копія: «уміння», «закляття», «предмет», «вид», «підклас», «риса». */
  where: string;
}

/** Копії homebrew, для яких у бібліотеці гравця є новіша версія (лише підказка). */
export function fetchHomebrewUpdates(id: string): Promise<{ status: string; updates: HomebrewUpdate[] }> {
  return request(`/api/v1/characters/${encodeURIComponent(id)}/homebrew/updates`);
}

export function addHomebrew(id: string, key: string, version: number): Promise<SheetMutation> {
  return request<SheetMutation>(`/api/v1/characters/${encodeURIComponent(id)}/homebrew`, {
    method: "POST",
    body: JSON.stringify({ key, version }),
  });
}
