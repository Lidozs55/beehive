# 正文章节目录（Stage 4 写作闭环）

本目录存放正文章节草稿与定稿（命名规范：`ch_0001.md`、`ch_0002.md` ...）。
每章头部必须包含标准 YAML Frontmatter，供 `beehive query context-pack --ch <N>`、`beehive lint chapters/ --strict-ids` 与 `beehive audit-sync` 自动校验实体、伏笔与人物状态同步。

## 标准 Frontmatter 字段

```yaml
---
chapter: 1
title: "十八岁生辰与异常夜色"
volume: 1
week: W0
realm: sim  # sim | real
pov: CHR-LU-CHEN
location: LOC-SIM-TAIHU
characters_present: [CHR-LU-CHEN]
foreshadowing_touched: [F-LAB0-1]
items_used: []
summary: "陆沉十八岁生辰夜在太湖城察觉异常接入提示，触发首次蜂巢入门召唤。"
cliffhanger: "视界边缘浮现倒计时，永暮雾宅邀请函弹出。"
status: template # template | draft | revised | final
---
```

## 日更起稿与校验流

- 生成下一章骨架：`beehive chapter new --ch <N> [--pov CHR-LU-CHEN]`
- 获取防剧透写作简报（含上章末 400 字尾段、场景硬约束、角色状态与伏笔雷达）：`beehive query context-pack --ch <N> --pov CHR-LU-CHEN`
- 完稿校验：`beehive lint chapters/ --strict-ids && beehive audit-sync`
- 里程碑复核：每推进 15–20 章正文，集中跑一次 `beehive query foreshadow --at-ch <N>` 与 `audit-sync`，确保正文伏笔埋设/回收与宏观台账同步。
