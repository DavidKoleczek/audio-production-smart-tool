import type { RunUsage } from "@/connection/api";

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 2,
});
const count = new Intl.NumberFormat();
const tenths = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });

/** A whole number with its thousands apart, such as "10,000". */
export function countLabel(value: number): string {
  return count.format(value);
}

/** What an agent's run used: dollars when it reported them, its tokens otherwise, and nothing when it reported neither. */
export function usageLabel(usage: RunUsage | null): string | null {
  if (usage === null) {
    return null;
  }
  if (usage.cost !== null) {
    return usage.cost > 0 && usage.cost < 0.01
      ? "under $0.01"
      : dollars.format(usage.cost);
  }
  const tokens = usage.input_tokens + usage.output_tokens;
  return tokens > 0 ? `${count.format(tokens)} tokens` : null;
}

/** What sounds cost in the audio provider's credits, such as "3 credits" or "1 credit". */
export function creditsLabel(credits: number): string {
  return `${tenths.format(credits)} ${credits === 1 ? "credit" : "credits"}`;
}

/** A sound's length in seconds, to a tenth, such as "0.5 s". */
export function secondsLabel(seconds: number): string {
  return `${tenths.format(seconds)} s`;
}
