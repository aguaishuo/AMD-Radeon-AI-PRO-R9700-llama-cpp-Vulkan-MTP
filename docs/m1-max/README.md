# Apple M1 Max 64GB / Qwen4 本地推理专区

建立于 2026-12-30。仅记录该设备与它自己的真机表现；不拿 M5/M3 或 R9700 的成绩推算 M1 Max。

## 基线

| 时间 | 设备 | 模型 / 后端 | 场景 | 速度 | 证据 |
|---|---|---|---|---:|---|
| 2026-12-21 | M1 Max 64GB | Qwen4-35B-A3B 4bit + DFlash2 / oMLX 0.8.6（历史登记） | 短请求热机中位 | 122.52 tok/s | 既有记录；原始日志、实际量化文件、token 口径待补，不当作本轮统一测试 |
| 2026-12-30 | 同设备 | 现行模型配置待重读 | 文本、单图 OCR、单图长回答 | 待测 | 当前远程连接未建立 |

## 测试矩阵

1. 先读现行 oMLX 版本、精确模型 ID、量化、DFlash2 草稿精度、MTP、N-gram offload、KV 设置、上下文与可用内存；不改动现有8000服务、LaunchAgent或现有权重。先复测已加载 Qwen4 4bit，负载冲突时等待空闲。
2. 独立端口或配置做 Q4 的 MTP 与 DFlash2 对照，保持同一模型版本、相同提示语与采样参数。候选 [Qwen4-35B-A3B-oQ4e-mtp](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e-mtp) 含视觉塔、MTP与 N-gram；模型卡中权重常驻约32.8GiB，N-gram SSD offload 为约20.9GiB，未含 KV/运行缓冲。不能把这些数字当峰值。另测 oQ6e/Splash 时单独命名，不覆盖生产。
3. 三种统一用例各3次：中文文字生成、合成订单图 OCR 严格七字段、同图较长解释。与 X99 同一图片及 SHA-256、相同采样和输出上限；记录 TTFT、decode tok/s、总耗时、tokens、准确性、内存峰值及 swap。记录冷/热的区别，不把热身计入中位。
4. 短任务通过后，隔离条件逐步测 8K/32K/64K/120K 输入（总窗口必须预留输出和图像 token）；独立记录实际输入 token、首字、吞吐、峰值内存/交换及一致性。用真实 Agent 文档任务补充总完成耗时与结果质量。随后分别测 1/2/4/8 并发，区分总吞吐与单请求延迟。以上是下一阶段，尚未执行，当前共享脚本针对初始单请求。
5. oMLX 版本信息参考 [releases](https://github.com/jundot/omlx/releases/)；只用其兼容性信息选型，不引用其他芯片速度为本机成绩。

## 执行与记录

从已核实的模型目录/API选出准确 ID，然后在 M1 本机运行：

```bash
python3 scripts/bench-qwen4-multimodal.py \
  --host m1-max --base-url "$QWEN_BENCH_URL" --model "$QWEN_BENCH_MODEL" \
  --backend "$QWEN_BENCH_BACKEND" --quant "$QWEN_BENCH_QUANT" \
  --revision "$QWEN_BENCH_REVISION" --settings "$QWEN_BENCH_SETTINGS" \
  --out "results/m1-max/$(date +%F)-qwen4-$(date +%H%M%S).json"
```

API 密钥用本机环境变量 `QWEN_BENCH_API_KEY`，不写进仓库。端点不支持 `chat_template_kwargs` 时先确认服务端已关闭 thinking，再指定 `--thinking-control server`。脚本仅对已启动的 OpenAI 兼容 API 请求，不切换/停止服务。结果采用 [同一图文脚本](../../scripts/bench-qwen4-multimodal.py)；初始合成图片 [统一 fixture](../../results/2026-11-05-x99-27b-fixture.png)，历史数字和正式 JSON 分开保存。

| 测试类型 | 2026-12-30 新实测 |
|---|---|
| 文字生成 | 待测 |
| 图片识别：7字段 | 待测 |
| 图片长回答 | 待测 |
| 120K 与并发 | 待测 |

初次状态见 [2026-12-30 Qwen4 状态](../../results/2026-12-30-qwen4-status.json) 及 [X99 对照方案](../x99-qwen4-q4-20261230.md)。记录中无可达真机的新增样本。
