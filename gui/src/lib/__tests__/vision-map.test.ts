import { describe, expect, it } from "vitest";
import { modelSupportsVision } from "../vision-map";

describe("modelSupportsVision 精确型号与快照边界", () => {
  it("拦截官方确认的纯文本型号", () => {
    expect(modelSupportsVision("dashscope", "qwen3.7-max")).toBe(false);
    expect(modelSupportsVision("dashscope", "qwen3.8-2.4t-a95b")).toBe(false);
    expect(modelSupportsVision("openai", "gpt-4-0613")).toBe(false);
  });

  it("qwen3.7-max 各快照独立判断，不把后期视觉快照归一为早期纯文本", () => {
    expect(modelSupportsVision("dashscope", "qwen3.7-max-2026-05-20")).toBe(false);
    expect(modelSupportsVision("dashscope", "qwen3.7-max-2026-06-08")).toBe(true);
    expect(modelSupportsVision("dashscope", "qwen3.7-max-2026-12-01")).toBe(true);
  });

  it("能力不变的型号仍可按日期快照归一", () => {
    expect(modelSupportsVision("openai", "gpt-4o-2024-11-20")).toBe(true);
  });
});
