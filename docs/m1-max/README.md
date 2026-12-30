# Apple M1 Max 64GB / Qwen4 本地推理专区

建立于 2026-12-30。仅记录该设备与它自己的真机表现；不拿 M5/M3 或 R9700 的成绩推算 M1 Max。

## 基线

| 时间 | 设备 | 模型 / 后端 | 场景 | 速度 | 证据 |
|---|---|---|---|---:|---|
| 2026-12-21 | M1 Max 64GB | Qwen4-35B-A3B 4bit + DFlash2 / oMLX 0.8.6（历史登记） | 短请求热机中位 | 122.52 tok/s | 既有记录；原始日志、实际量化文件、token 口径待补，不当作本轮统一测试 |
| 2026-12-30 | 同设备 | Qwen4 4bit + DFlash2 / oMLX 0.8.6 | 中文长文，热机 3 次 | 52.42 tok/s | [原始记录](../../results/m1-max/2026-12-30-qwen4.json) |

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

## 2026-12-30 本机复测

同一合成订单图，单并发，温度 0，关闭思考，输出上限 1024。预热首次返回 READY 用时 15.26 秒，未计入下列中位数。九次请求均收到 stop 和 token 计数。

| 用例 | 首字（秒） | 总耗时（秒） | 客户端解码（tok/s） | 结果 |
|---|---:|---:|---:|---|
| 厨房规划说明 | 0.654 | 18.170 | 52.42 | 输出 794、918、939 tokens |
| 订单图严格 JSON | 3.234 | 4.162 | — | 每次 76 tokens，三次均 7/7 |
| 读图并解释 | 2.883 | 17.079 | 53.82 | 三次中两次完整读对，第二次误称图中没有数据 |

解码速度按输出 token 数除以首字后的耗时计算。短于 256 tokens 的样本不汇总解码速度。读图长回答中保留了错误样本。三个中位数各自计算。短请求历史记录缺少同口径原始数据，无法据此判断性能变化。

### 环境核验

- 接口沿用 Qwen3.6-35B-A3B-UD-MLX-4bit 别名。服务日志确认实际加载 Qwen4-35B-A3B-4bit，七个分片的下载元数据记录相同 revision。DFlash2 草稿运行时量化为 4 bit，已挂载，自适应推测可临时暂停。原生 MTP 和 TurboQuant KV 配置关闭。
- 总窗 143360，PLE 使用 SSD。加载时日志报告模型实际占用 20.26 GB，准入上限 22.60 GB。系统交换空间已用从预热前 1938 MiB 增至抽样最高 6783 MiB，包含其他进程。未连续采集内存峰值。未在同一权重下关闭 DFlash2 做对照。
- [最初的连接状态](../../results/2026-12-30-qwen4-status.json)保留供追溯。[X99 进度](../x99-qwen4-q4-20261230.md)单独记录。

### 长上下文检索

[复测脚本](../../scripts/bench-qwen4-recall.py) · [原始结果](../../results/m1-max/2026-12-30-recall.json)

每档一次，独立随机填充，在开头、中间、结尾各插入一个校验码。按服务 usage 记录实际输入，要求原序返回三个校验码，严格匹配。输出上限 64 tokens。此项只检验三处信息检索，不能推断长文推理、持续吞吐或并发能力。

| 档位 | 实际输入 tokens | 首字（秒） | 总耗时（秒） | 三处检索 |
|---|---:|---:|---:|---|
| 8K | 8,207 | 15.505 | 15.835 | 全部正确 |
| 32K | 32,764 | 67.004 | 67.356 | 全部正确 |
| 64K | 65,538 | 118.851 | 119.223 | 全部正确 |
| 120K | 122,886 | 254.884 | 255.477 | 全部正确 |

64K 出现短暂内存软阈值告警。120K 预填期间多次出现内存预算告警，系统交换空间已用抽样达到 8816 MiB，保持 oMLX 现有保护机制。各档均复用已加载的模型。
