/** Saves a Blob as a file download. The reports' CSV and PDF come from
 * authenticated endpoints, so they cannot be a plain <a href>: the app fetches
 * them with its token and hands the bytes to the browser here. */
export function downloadFile(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
