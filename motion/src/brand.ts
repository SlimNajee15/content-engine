// Default brand tokens for the shared motion pieces (kit/, signature/). Neutral on purpose:
// near-black, white, one bold accent. Per-video brands come from brands/<slug>/brand.json via the plan,
// so most people never edit this file. Key names are kept for compatibility with the kit.
export const brand = {
  black: "#000000",
  white: "#FFFFFF",
  olive: "#2F6FA8",      // the accent
  cream: "#F2F4F6",      // light text / light background
  charcoal: "#12161C",   // dark background
  deepOlive: "#23537E",  // deeper accent (rules, lines)
  paper: "#FAFBFB",
  warmGray: "#707378",
  divider: "#CACCCF",
  font: "'Montserrat', 'Segoe UI', Arial, sans-serif",
};

export const VERTICAL = { width: 1080, height: 1920, fps: 30 };
