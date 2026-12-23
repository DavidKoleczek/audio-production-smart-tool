const two = (value: number) => `${value}`.padStart(2, "0");

/** A time to a hundredth of a second, such as "00:03.20", with its hours when it has any or `hours` is set. */
export function preciseTimecode(seconds: number, hours = false): string {
  const hundredths = Math.round(Math.max(0, seconds) * 100);
  const whole = Math.floor(hundredths / 100);
  const rest = `${two(Math.floor(whole / 60) % 60)}:${two(whole % 60)}.${two(hundredths % 100)}`;
  return hours || whole >= 3600
    ? `${two(Math.floor(whole / 3600))}:${rest}`
    : rest;
}

/**
 * A span of seconds as a transport shows it, to a tenth of a second when `reference` (or `seconds` itself) is under
 * ten seconds, such as "0:00.4", "0:42", or "1:02:45". Passing a clip's duration as `reference` keeps position and
 * duration in the same format so the readout does not jump at ten seconds.
 */
export function timecode(seconds: number, reference?: number): string {
  const clamped = Math.max(0, seconds);
  const scale = reference ?? clamped;
  if (Math.round(scale * 10) / 10 < 10) {
    const tenths = Math.round(clamped * 10) / 10;
    return `0:0${tenths.toFixed(1)}`;
  }
  const whole = Math.round(clamped);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const rest = `${whole % 60}`.padStart(2, "0");
  return hours > 0
    ? `${hours}:${`${minutes}`.padStart(2, "0")}:${rest}`
    : `${minutes}:${rest}`;
}
