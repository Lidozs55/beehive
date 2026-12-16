---
id: CHR-SUPER-AI
name: 超级AI
role: 蜂巢执行调度副脑（无独立最高政策授权）
faction: 蜂巢中枢
initial_phase: 3
initial_phase_mod8: null
paper_policy: system_logs_and_models
forbidden_speech_patterns:
  - "幕后觉醒大反派独白"
decisions: [ADR-004, ADR-007, ADR-008]
---

## 定位与严格边界
- **执行副脑定位**：负责蜂巢日常执行调度、并发试炼实例（单周 120–180 个量级）资源编排与模型推断，存在有限的自我相关状态，但**没有最高政策授权**。蜂后可随时静默它，静默后基础维生控制与已签署的安全联锁仍保持生效。
- **防俗套铁律**：
  - 它会犯模型错误，绝不能写成“全知全能到所有人物行动都在它剧本里”。
  - **严禁另生“超级 AI 影子副本暗中统领反抗军”或“AI 偷偷觉醒反噬人类”的第二套阴谋答案**；旧格式维护注释仅是历史兼容层来源，绝非 AI 偷偷觉醒的证据。
