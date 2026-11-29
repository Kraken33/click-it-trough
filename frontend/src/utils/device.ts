const IPHONE_MODEL_TAGS: Record<string, string> = {
  // iPhone 6s / SE (1st gen)
  'iphone8,1': 'IP6S',
  'iphone8,2': 'IP6SPLUS',
  'iphone8,4': 'IPSE',
  // iPhone 7
  'iphone9,1': 'IP7',
  'iphone9,2': 'IP7PLUS',
  'iphone9,3': 'IP7',
  'iphone9,4': 'IP7PLUS',
  // iPhone 8 / X
  'iphone10,1': 'IP8',
  'iphone10,2': 'IP8PLUS',
  'iphone10,3': 'IPX',
  'iphone10,4': 'IP8',
  'iphone10,5': 'IP8PLUS',
  'iphone10,6': 'IPX',
  // iPhone XS / XS Max / XR
  'iphone11,2': 'IPXS',
  'iphone11,4': 'IPXSMAX',
  'iphone11,6': 'IPXSMAX',
  'iphone11,8': 'IPXR',
  // iPhone 11 / SE (2nd gen)
  'iphone12,1': 'IP11',
  'iphone12,3': 'IP11PRO',
  'iphone12,5': 'IP11PROMAX',
  'iphone12,8': 'IPSE2',
  // iPhone 12
  'iphone13,1': 'IP12MINI',
  'iphone13,2': 'IP12',
  'iphone13,3': 'IP12PRO',
  'iphone13,4': 'IP12PROMAX',
  // iPhone 13 / SE (3rd gen) / 14
  'iphone14,2': 'IP13PRO',
  'iphone14,3': 'IP13PROMAX',
  'iphone14,4': 'IP13MINI',
  'iphone14,5': 'IP13',
  'iphone14,6': 'IPSE3',
  'iphone14,7': 'IP14',
  'iphone14,8': 'IP14PLUS',
  // iPhone 14 Pro / 15
  'iphone15,2': 'IP14PRO',
  'iphone15,3': 'IP14PROMAX',
  'iphone15,4': 'IP15',
  'iphone15,5': 'IP15PLUS',
  // iPhone 15 Pro
  'iphone16,1': 'IP15PRO',
  'iphone16,2': 'IP15PROMAX',
  // iPhone 16 family
  'iphone17,1': 'IP16PRO',
  'iphone17,2': 'IP16PROMAX',
  'iphone17,3': 'IP16',
  'iphone17,4': 'IP16PLUS',
  'iphone17,5': 'IP16E',
  // iPhone 17 family
  'iphone18,1': 'IP17PRO',
  'iphone18,2': 'IP17PROMAX',
  'iphone18,3': 'IP17',
  'iphone18,4': 'IPAIR',
};

/**
 * Converts an Apple hardware identifier (e.g. "iPhone17,3", "iPhone11,6")
 * or marketing name (e.g. "iPhone 16", "iPhone XS Max") into a compact
 * uppercase tag such as "IP16", "IP16E", or "IPXSMAX".
 */
export function getDeviceModelTag(model?: string | null): string {
  const raw = (model || '').trim();
  if (!raw) return '';

  const lower = raw.toLowerCase();
  if (lower === 'wi-fi' || lower === 'wifi' || lower === 'usb') {
    return '';
  }

  const mapped = IPHONE_MODEL_TAGS[lower];
  if (mapped) {
    return mapped;
  }

  // Already a compact tag like "IP16" or "IPXSMAX"
  if (/^ip[0-9a-z]+$/i.test(raw) && !lower.startsWith('iphone')) {
    return raw.toUpperCase();
  }

  // Marketing name like "iPhone XS Max", "iPhone 16", "iPhone SE (3rd generation)"
  if (lower.startsWith('iphone') && !lower.includes(',')) {
    const rest = raw.slice('iphone'.length).trim();
    if (!rest) return '';

    const seMatch = rest.match(/^se\s*\((\d)(?:st|nd|rd|th)\s+gen(?:eration)?\)$/i);
    if (seMatch) {
      return seMatch[1] === '1' ? 'IPSE' : `IPSE${seMatch[1]}`;
    }

    const compact = rest.replace(/[^a-z0-9]/gi, '').toUpperCase();
    return compact ? `IP${compact}` : '';
  }

  return raw;
}

/**
 * Formats a device name with its short model tag for plain-text contexts,
 * e.g. "Kirill's iPhone (IPXSMAX)".
 */
export function formatDeviceDisplayName(
  device?: { name?: string | null; model?: string | null } | null
): string {
  const name = (device?.name || '').trim() || 'iPhone';
  const tag = getDeviceModelTag(device?.model);
  if (!tag) return name;
  return `${name} (${tag})`;
}
