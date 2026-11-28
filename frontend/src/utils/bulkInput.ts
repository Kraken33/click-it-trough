export function parseBulkInput(input: string, isKeyword: boolean = false): string[] {
  if (!input || !input.trim()) return [];
  const raw = input.trim();
  let items: string[] = [];

  if (raw.includes('#')) {
    items = raw
      .split(/[\s,;\n]+/)
      .map((s) => s.replace(/^#+/, '').trim())
      .filter((s) => s.length > 0);
    if (items.length === 1 && items[0].includes('#')) {
      items = raw
        .split('#')
        .map((s) => s.trim())
        .filter((s) => s.length > 0);
    }
  } else if (/[,;\n]/.test(raw)) {
    items = raw
      .split(/[,;\n]+/)
      .map((s) => s.trim())
      .filter((s) => s.length > 0);
  } else {
    items = [raw];
  }

  const cleaned: string[] = [];
  const seen = new Set<string>();
  for (const item of items) {
    const val = isKeyword ? item.toLowerCase().trim() : item.trim();
    const key = val.toLowerCase();
    if (val && !seen.has(key)) {
      seen.add(key);
      cleaned.push(val);
    }
  }
  return cleaned;
}
