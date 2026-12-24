// Which theme the popup shows: the user's saved choice, else the computer's own setting.
export function themeFor(saved, systemIsDark) {
  if (saved === "dark" || saved === "light") return saved;
  return systemIsDark ? "dark" : "light";
}
