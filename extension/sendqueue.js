// Decides what audio goes to the helper next. Finals (finished sentences) always win over previews,
// and a preview is thrown away once its sentence has been finalised.
export class SendQueue {
  constructor(maxFinals = 2) {
    this.maxFinals = maxFinals; // if the helper falls behind, drop the oldest audio instead of showing stale subtitles
    this.items = [];
    this.finalizedId = -1;
  }

  addPartial(id, pcm) {
    if (id <= this.finalizedId) return;
    this.items = this.items.filter((i) => i.kind !== "partial"); // only the newest preview waits
    this.items.push({ kind: "partial", id, pcm });
  }

  addFinal(id, pcm) {
    this.finalizedId = Math.max(this.finalizedId, id);
    this.items = this.items.filter((i) => i.kind === "final");
    this.items.push({ kind: "final", id, pcm });
    while (this.items.length > this.maxFinals) this.items.shift();
  }

  next() {
    const i = this.items.findIndex((x) => x.kind === "final");
    return this.items.splice(i === -1 ? 0 : i, 1)[0] ?? null;
  }

  isStale(item) {
    return item.kind === "partial" && item.id <= this.finalizedId;
  }

  clear() {
    this.items = [];
  }
}

// Address for one request to the helper. Only finished sentences are ever saved as samples.
export function buildUrl(base, { lang, ctx, kind, save }) {
  const extra = kind === "partial" ? "&partial=1" : save ? "&save=1" : "";
  return `${base}?lang=${encodeURIComponent(lang)}&ctx=${encodeURIComponent(ctx)}${extra}`;
}
