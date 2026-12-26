/**
 * Shannon entropy in bits per byte, rounded to two decimals.
 *
 * Written on its own, to check the sensor. It must never copy, import or call the
 * sensor's code.
 */
export function shannonEntropy(data: Uint8Array): number {
  if (data.length === 0) return 0;

  const counts = new Array<number>(256).fill(0);
  for (const byte of data) counts[byte] += 1;

  // H = log2(N) - (n1*log2(n1) + n2*log2(n2) + ...) / N
  let sum = 0;
  for (const count of counts) {
    if (count > 0) sum += count * Math.log2(count);
  }
  const bits = Math.log2(data.length) - sum / data.length;
  return Number(Math.max(0, bits).toFixed(2));
}
