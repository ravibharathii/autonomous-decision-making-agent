import type { ModelList } from "@/lib/api";

export const models: ModelList = {
  models: [
    {
      model_id: "us.anthropic.claude-haiku-4-5-20251001-v1:0",
      label: "Claude Haiku 4.5",
      provider: "Anthropic",
      open_weights: false,
      default: true,
      input_per_million: 1.1,
      output_per_million: 5.5,
      estimated_plan_cost_usd: 0.0143
    },
    {
      model_id: "deepseek.v3.2",
      label: "DeepSeek v3.2",
      provider: "DeepSeek",
      open_weights: true,
      default: false,
      input_per_million: 0.62,
      output_per_million: 1.85,
      estimated_plan_cost_usd: 0.00681
    },
    {
      model_id: "moonshotai.kimi-k2.5",
      label: "Kimi K2.5",
      provider: "Moonshot AI",
      open_weights: true,
      default: false,
      input_per_million: null,
      output_per_million: null,
      estimated_plan_cost_usd: null
    }
  ],
  prices_as_of: "2026-11-22",
  runs_on: "bedrock"
};
