// Turns raw file paths (generated/foo.html, public/bar.html, ...) mentioned
// in assistant messages into clickable links to the actual served file.

const FILE_PATH_RE = /`?((?:generated|public|src)[\\/][^`\s]+\.(?:html|png|jpe?g|webp))`?/gi;
const IMAGE_FILE_RE = /\.(?:png|jpe?g|webp)$/i;

export function publicPathHref(path) {
  const normalized = path.replace(/\\/g, "/").replace(/^manos-app\//, "");
  if (normalized.startsWith("public/")) {
    return `/${normalized.slice("public/".length)}`;
  }
  if (normalized.startsWith("generated/")) {
    return `/${normalized}`;
  }
  return `/${normalized}`;
}

export { FILE_PATH_RE };

export function isImagePath(path) {
  return IMAGE_FILE_RE.test(path || "");
}

export function formatMessageTime(timestamp) {
  return new Intl.DateTimeFormat("id-ID", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(new Date(timestamp));
}
