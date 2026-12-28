export function parseAmount(text: string): number {
  const cleaned = text.replace(/[^0-9.,-]/g, "").replace(/,(?=\d{3})/g, "");
  const value = Number(cleaned);
  if (cleaned === "" || Number.isNaN(value)) throw new Error(`Not an amount: ${text}`);
  return value;
}
