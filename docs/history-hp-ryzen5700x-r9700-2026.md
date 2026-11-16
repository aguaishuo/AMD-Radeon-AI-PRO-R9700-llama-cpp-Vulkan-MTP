# 历史参考：原HP Ryzen 7 5700X＋R9700 最早与2026年基准（非当前X99）

本文只作历史索引。以下数据采集于R9700迁到X99之前的HP主机；**不能当作当前X99或HP现有NVIDIA 2070的实测**。旧HP当时为Ryzen 7 5700X、32 GB DDR4、R9700 32 GB；具体内核、模型、测量口径以各原文日期为准。

- **2026年7月最早基准**：仓库早期 `llama.cpp` Vulkan、build 9870数据，见[历史README中Qwen3.6-27B条目](../README.md)及后续35B条目；不同模型、短提示与服务器timings，不可直接和2026-11的SSE长文表混算。
- **2026-09-18 Vulkan复测**：[旧HP当日结果](../README.md)，build 10820，服务器侧timings。
- **2026-10-03／04 长上下文及DFlash2对照**：[旧HP长上下文记录](long-context-scaling.md)、[DFlash2草稿宽度记录](dflash2-vs-mtp-draft-width.md)；保持原日期、失败和边界。
- **2026-10-13 native 27B 8K–128K精确输入**：[正式报告](native-depth-scaling-20261013.md)、[原始逐条数据](../results/2026-10-13-native-depth-scaling.json)；这是本次2026-11-16 27B与Flash复测复用的合成长文配方。
- **2026-11-05 迁至X99首次复测**：[历史迁移对照](x99-27b-retest-20261105.md)。当时X99为4×32GB DDR3-1866，此后内存发生更换，不能将当次结果直接当成当前硬件。

现行对照见[2026-11-16 X99新内存与旧HP 27B比较](x99-vs-hp-27b-flash-context-20261116.md)。旧仓库根目录docker-compose是历史模板，不应直接作为现行线上部署。
