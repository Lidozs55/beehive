# 世界观修订后的叙事核对清单

基线 4994235。正典和设定先行，以下大纲及试炼正文尚未改写。位置按基线行号标注。后续整理时保留原场次和人物选择。

| 文件（相对 bible） | 位置 | 复核内容 |
|---|---|---|
| outlines/master.md | 27、39–44、69、89、91 | 首勤周仅为日期。删固定相位和两窗冷却。 |
| outlines/vol1/ch031-100-beats.md | 523、525 | 保留卡费影响，移除强制单排。 |
| outlines/vol1/outline.md | 60 | 缺席期间没有代答。 |
| trials/vol1/T14_salt_rime_council.md | 4、31–33、45 | W17 由行政缺席和跨周样本核对。私人暗号不能证明替身存在。 |
| outlines/vol2/outline.md | 6、8、33、39–40、48、54、75、80、121 | 付费提前合窗，按实际结算重排。其余单排是个人选择。 |
| trials/vol2/T07_starwild_archipelago.md | 8、60 | 无强制冷却。 |
| trials/vol2/T09_old_redemption_street.md | 3、8 | 用卡不依赖前两次单排。 |
| trials/vol2/T10_crimson_bay.md | 3 | 保留单排。 |
| trials/vol2/T13_silent_production_line.md | 3、11 | 两张三人卡各自重置。 |
| outlines/vol3/outline.md | 87 | 热羽流按约 1.893 GW，耗能仍为 1.84 GW。 |

## 引擎使用边界

事件回放按 card_teams 记录结算，未列入卡的同场人不重置。历史事件跨度混有休整，不能据其结束章推断实际完成周。新排程可调用 tools.engine.schedule.settle，每张卡单独调用，传入已通过锁单审核的名单、实际起止周及随机源。单人调用代表自然任务。Phase 2 首次用 last=None，跨阶段时清空上一阶段的类型。每次出勤前按实际恢复情况更新 ready，下一窗口超过服役期限时不得继续常规排班。排程器不处理卡费、医学判定或自动补造历史任务。
