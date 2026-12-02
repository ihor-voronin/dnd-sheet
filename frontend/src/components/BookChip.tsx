/**
 * Чип «з якої це книги» на кожному елементі (рішення власника 2026-12-02): вид, підраса, передісторія,
 * підклас, риса, опційне вміння, закляття, предмет. Книги dnd — коротка назва за `source_id` або першим
 * сегментом id (`xgte/spell/…` → «Ксанатар»); homebrew — коротка назва книги з подяки (`chip`,
 * `document_short`), власний запис гравця — «homebrew». Той самий підпис бачить MCP (`book`).
 */
import { sourceLabel } from "../labels";

export interface BookSource {
  source_id?: string | null;
  entry_id?: string | null;
  id?: string | null;
  homebrew?: unknown;
  homebrew_credit?: { chip?: string | null; document_short?: string | null; document_title?: string | null } | null;
}

/** Книга запису довідника за його id: `tcoe/feat/fey-touched` → `tcoe`; homebrew і власне — null. */
export function bookOfId(id: string | null | undefined): string | null {
  if (!id || !id.includes("/") || id.startsWith("homebrew/") || id.startsWith("hb:")) return null;
  return id.split("/", 1)[0];
}

/** Підпис чипа; `marked` — поруч уже стоїть позначка «homebrew», тож власний запис чипа не потребує. */
export function bookLabel(item: BookSource, marked = false): string {
  if (item.homebrew) {
    const credit = item.homebrew_credit;
    const short = credit?.chip || credit?.document_short || credit?.document_title;
    return short || (marked ? "" : "homebrew");
  }
  const code = item.source_id && item.source_id !== "custom" && item.source_id !== "homebrew" ? item.source_id : null;
  const source = code ?? bookOfId(item.entry_id) ?? bookOfId(item.id);
  return source ? sourceLabel(source) : "";
}

export function BookChip({ item, marked = false }: { item: BookSource; marked?: boolean }) {
  const label = bookLabel(item, marked);
  if (!label) return null;
  return (
    <span className="book-chip" title={`Книга: ${label}`}>
      {label}
    </span>
  );
}
