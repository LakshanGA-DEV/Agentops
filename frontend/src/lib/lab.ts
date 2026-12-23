/** The Model Intelligence Lab's pages, in the order they are shown. */
export const LAB_PAGES = [
  { href: "/lab", label: "Model overview" },
  { href: "/lab/models", label: "Model registry" },
  { href: "/lab/capabilities", label: "Capability evaluation" },
  { href: "/lab/reasoning-knowledge", label: "Reasoning and knowledge" },
  { href: "/lab/robustness", label: "Robustness" },
  { href: "/lab/safety", label: "Safety" },
  { href: "/lab/calibration", label: "Calibration" },
  { href: "/lab/multilingual", label: "Multilingual" },
  { href: "/lab/multimodal", label: "Multimodal" },
  { href: "/lab/long-context", label: "Long context" },
  { href: "/lab/efficiency", label: "Efficiency" },
  { href: "/lab/compare", label: "Model comparison" },
  { href: "/lab/history", label: "Evaluation history" },
  { href: "/lab/benchmarks", label: "Benchmark registry" },
];

/** Which capabilities each category page covers. */
export const CATEGORY: Record<string, { title: string; keys: string[] }> = {
  "reasoning-knowledge": { title: "Reasoning and knowledge", keys: ["reasoning", "knowledge"] },
  robustness: { title: "Robustness", keys: ["robustness"] },
  safety: { title: "Safety", keys: ["safety"] },
  calibration: { title: "Calibration", keys: ["calibration"] },
  multilingual: { title: "Multilingual", keys: ["multilingual"] },
  multimodal: { title: "Multimodal", keys: ["multimodal"] },
  "long-context": { title: "Long context", keys: ["long_context"] },
  efficiency: { title: "Efficiency", keys: ["efficiency"] },
};

export const LANGUAGE: Record<string, string> = { en: "English", es: "Spanish", fr: "French", de: "German", hi: "Hindi" };
