// App settings kept on this device.
const KEY = 'fr-settings';
const DEFAULTS = {
  name: '',
  apiKey: '',
  model: 'claude-sonnet-5-5',
  tenant: 'organizations',
  clientId: '',
  siteUrl: '',
  library: 'Documents',
  root: 'Field Review',
  saveFolder: '',
};
export function getSettings() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch { return { ...DEFAULTS }; }
}
export function setSettings(patch) {
  const s = { ...getSettings(), ...patch };
  localStorage.setItem(KEY, JSON.stringify(s));
  return s;
}
export const spConfigured = (s = getSettings()) => !!(s.clientId && s.siteUrl);
