import { CONTENT } from "../data/content";

export const SITE_NAME = CONTENT.site.name;
export const SITE_TAGLINE = CONTENT.site.taglineLines.join(" ");
export const SEO_TITLE = CONTENT.seo.title;
export const SEO_DESCRIPTION = CONTENT.seo.description;
export const OG_IMAGE_ALT = CONTENT.seo.ogImageAlt;

export const REPO_URL =
  "https://github.com/DavidKoleczek/audio-production-smart-tool";
export const DOCS_URL = `${REPO_URL}/blob/main/docs/01-index.md`;
export const RELEASES_URL = `${REPO_URL}/releases/latest`;
export const AMPLIFIER_SMART_TOOLS_URL =
  "https://microsoft.github.io/amplifier-smart-tools/";

export const INSTALL_PROMPT = `${CONTENT.hero.install.agentPrefix} ${REPO_URL} ${CONTENT.hero.install.agentSuffix}`;

export function withBase(path: string): string {
  const base = import.meta.env.BASE_URL.endsWith("/")
    ? import.meta.env.BASE_URL
    : `${import.meta.env.BASE_URL}/`;
  const clean = path.replace(/^\/+/, "");
  return `${base}${clean}`;
}

export function absoluteUrl(path: string, site: URL | undefined): string {
  const origin = site ?? new URL("https://davidkoleczek.github.io");
  return new URL(withBase(path), origin).toString();
}
