export const APP_RELEASE = process.env.NEXT_PUBLIC_APP_RELEASE ?? "development";

export function releaseMatches(apiRelease: string | null | undefined): boolean {
  return !apiRelease || apiRelease === APP_RELEASE;
}
