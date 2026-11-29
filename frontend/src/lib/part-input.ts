export interface PartRow {
  code: string;
  material: string;
  length_mm: string;
  quantity: string;
}

const MAX_PART_ROWS = 2_000;
const MAX_QUANTITY = 1_000_000_000_000;
const MAX_LENGTH_MM = 1_000_000;
const exceedsCodeLimit = (text: string) => text.length > 64 && [...text].length > 64;
// Three digits after a separator may be thousands grouping in either locale.
const WHOLE_QUANTITY = /^\+?\d+(?:\.0{1,2})?$/;
const LENGTH_IN_HUNDREDTHS = /^\+?(?:\d+(?:\.\d{0,2}0*)?|\.\d{1,2}0*)$/;

export const decimalInput = (value: string) => value.trim().replace(",", ".");

export function parseQuantity(value: string): number | undefined {
  const normalized = decimalInput(value);
  const quantity = Number(normalized);
  return WHOLE_QUANTITY.test(normalized) && quantity <= MAX_QUANTITY ? quantity : undefined;
}

const messages = {
  shape: ["Expected code, length, quantity and optional material.", "Kod, uzunluk, adet ve isteğe bağlı malzeme bekleniyor."],
  code: ["Enter a part code of 1–64 characters.", "1–64 karakterlik parça kodu girin."],
  material: ["Enter a material code of up to 64 characters.", "En fazla 64 karakterlik malzeme kodu girin."],
  length: ["Length must be positive, at most 1,000,000 mm, in increments of 0.01 mm.", "Uzunluk pozitif, en fazla 1.000.000 mm ve 0,01 mm hassasiyetinde olmalıdır."],
  quantity: ["Enter a whole quantity between 0 and 1,000,000,000,000 without digit grouping.", "0 ile 1.000.000.000.000 arasında, binlik ayırıcı kullanmadan tam sayı girin."],
  duplicate: ["This code already has a different length or material.", "Bu kod için daha önce farklı bir uzunluk veya malzeme girildi."],
  count: ["Enter 1–2,000 part rows.", "1–2.000 parça satırı girin."],
} as const;

type IssueCode = keyof typeof messages;
interface PartIssue {
  line?: number;
  code: IssueCode;
}

type PartValidation = { rows: PartRow[]; issues: PartIssue[] };

export function partIssueText(issue: PartIssue, lang: "en" | "tr"): string {
  const text = messages[issue.code][lang === "tr" ? 1 : 0];
  if (issue.line === undefined) return text;
  return lang === "tr" ? `Satır ${issue.line} · ${text}` : `Row ${issue.line} · ${text}`;
}

function validateLocatedParts(entries: { row: PartRow; line: number }[]): PartValidation {
  if (entries.length < 1 || entries.length > MAX_PART_ROWS) {
    return { rows: [], issues: [{ code: "count" }] };
  }
  const issues: PartIssue[] = [];
  const dimensions = new Map<string, { length: number; material: string }>();
  for (const { row, line } of entries) {
    const length = Number(row.length_mm);
    if (!row.code.trim() || exceedsCodeLimit(row.code)) issues.push({ line, code: "code" });
    const material = row.material || "DEFAULT";
    if (exceedsCodeLimit(material)) issues.push({ line, code: "material" });
    if (!LENGTH_IN_HUNDREDTHS.test(row.length_mm) ||
        length <= 0 || length > MAX_LENGTH_MM) {
      issues.push({ line, code: "length" });
    }
    if (parseQuantity(row.quantity) === undefined) {
      issues.push({ line, code: "quantity" });
    }
    const previous = dimensions.get(row.code);
    if (previous && (previous.length !== length || previous.material !== material)) {
      issues.push({ line, code: "duplicate" });
    } else {
      dimensions.set(row.code, { length, material });
    }
  }
  return { rows: issues.length ? [] : entries.map(({ row }) => row), issues };
}

export function validateParts(rows: PartRow[]): PartValidation {
  return validateLocatedParts(rows.map((row, index) => ({
    row: { ...row, length_mm: decimalInput(row.length_mm), quantity: decimalInput(row.quantity) },
    line: index + 1,
  })));
}

export function parsePastedParts(text: string): PartValidation {
  const entries: { row: PartRow; line: number }[] = [];
  const issues: PartIssue[] = [];
  let count = 0;
  for (const [index, value] of text.split(/\r?\n/).entries()) {
    if (!value.trim()) continue;
    if (index === 0 && /^code,length_mm,quantity(,material)?$/i.test(value.trim())) continue;
    const line = index + 1;
    count++;
    if (count > MAX_PART_ROWS) return { rows: [], issues: [{ code: "count" }] };
    const separator = value.includes("\t") ? "\t" : value.includes(";") ? ";" : value.includes("  ") ? / {2,}/ : ",";
    const fields = value.split(separator).map((field) => field.trim());
    const [code, length, quantity, material] = fields;
    if (fields.length > 4 || code === undefined || length === undefined || quantity === undefined ||
        (separator === "," && value.includes('"'))) {
      issues.push({ line, code: "shape" });
      continue;
    }
    entries.push({
      row: { code, length_mm: decimalInput(length), quantity: decimalInput(quantity), material: material || "DEFAULT" },
      line,
    });
  }
  const valid = validateLocatedParts(entries);
  if (!issues.length) return valid;
  if (entries.length) issues.push(...valid.issues);
  issues.sort((a, b) => (a.line ?? 0) - (b.line ?? 0));
  return { rows: [], issues };
}
