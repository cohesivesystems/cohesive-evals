// JSON.parse can round a fractional token to an integer before schema validation.
// Count fractional places in the original token, allowing integral exponent forms.
export function parseBody(text: string): unknown {
  return JSON.parse(text, (key: string, value: unknown, context?: { source?: string }) => {
    if ((key !== "maxPerOrder" && key !== "quantity") || typeof value !== "number") return value;
    if (!Number.isInteger(value) || !context?.source) return null;
    const [decimal, exponent = "0"] = context.source.toLowerCase().split("e");
    const [whole, fraction = ""] = decimal.split(".");
    const digits = whole + fraction;
    const scale = fraction.length - Number(exponent);
    if (scale > 0 && /[1-9]/.test(digits.slice(-scale))) return null;
    return value;
  });
}
