# 单元测试与自检结果

- 运行时间：2026-12-31 19:57:56
- 命令：`cd D:/f1/Analysis/DSF && python -B -m unittest discover -s Tests -v`
- 结果：**16 tests, OK**，耗时 1.092 s

## 用例清单

| 结果 | 用例 | 测试类 |
| --- | --- | --- |
| PASS | `test_complete_required` | `test_analysis.DiscoveryAndAggregationTests.test_complete_required` |
| PASS | `test_group_aggregation_mean_std` | `test_analysis.DiscoveryAndAggregationTests.test_group_aggregation_mean_std` |
| PASS | `test_self_contained_manifest_plus_complete` | `test_analysis.DiscoveryAndAggregationTests.test_self_contained_manifest_plus_complete` |
| PASS | `test_constant_10ms_is_100fps` | `test_analysis.FrameMetricsTests.test_constant_10ms_is_100fps` |
| PASS | `test_constant_20ms_is_50fps` | `test_analysis.FrameMetricsTests.test_constant_20ms_is_50fps` |
| PASS | `test_empty_file` | `test_analysis.FrameMetricsTests.test_empty_file` |
| PASS | `test_invalid_values_filtered` | `test_analysis.FrameMetricsTests.test_invalid_values_filtered` |
| PASS | `test_long_frames_series` | `test_analysis.FrameMetricsTests.test_long_frames_series` |
| PASS | `test_missing_field` | `test_analysis.FrameMetricsTests.test_missing_field` |
| PASS | `test_unit_declared_in_manifest` | `test_analysis.FrameMetricsTests.test_unit_declared_in_manifest` |
| PASS | `test_unit_inferred_flagged` | `test_analysis.FrameMetricsTests.test_unit_inferred_flagged` |
| PASS | `test_unit_microseconds_conversion` | `test_analysis.FrameMetricsTests.test_unit_microseconds_conversion` |
| PASS | `test_unit_seconds_conversion` | `test_analysis.FrameMetricsTests.test_unit_seconds_conversion` |
| PASS | `test_validation_empty` | `test_analysis.ValidationTests.test_validation_empty` |
| PASS | `test_validation_flags_verifiable_anomalies` | `test_analysis.ValidationTests.test_validation_flags_verifiable_anomalies` |
| PASS | `test_weather_variants_and_paired_resolutions_not_flagged` | `test_analysis.ValidationTests.test_weather_variants_and_paired_resolutions_not_flagged` |

## 覆盖场景

- 恒定 10ms 帧时间 → 100 FPS；恒定 20ms → 50 FPS
- 带长帧序列（98×10ms + 50ms + 100ms）：平均 FPS、1% Low/0.1% Low、P95/P99、样本标准差
- 秒 / 微秒 / manifest 声明单位换算；无单位列的量级推断并记 `unit_inferred`
- 空文件、缺少帧时间字段、非法数值（负数/0/NaN/文本/inf）过滤计数
- 仅 COMPLETE + Manifest 依据的目录进入正式统计；缺 COMPLETE 的目录被排除
- 批式目录（run_summary.json + run_meta.json + COMPLETE）与自包含目录两种布局
- 分组重复统计（3 轮 10/11/12ms 的均值、样本标准差、CV、N）
- 校验器：重复帧序列、未完成目录、frame_generation 声明等可验证异常
- 回归：同条件不同天气不算重复记录；双引擎同测两档分辨率不算分辨率不一致
- 空结果集：所有检查为 NO_DATA，不崩溃、不产生伪数据

> 夹具全部位于 `Tests/Fixtures/`，模拟数据由测试/夹具生成，不进入 `Results/` 正式统计。原始日志：`Results/_test_output.txt`。
