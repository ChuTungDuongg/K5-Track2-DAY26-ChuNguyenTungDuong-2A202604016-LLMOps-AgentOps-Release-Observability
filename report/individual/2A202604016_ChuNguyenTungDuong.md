# Báo cáo cá nhân Day26: LLMOps và AgentOps

## 1. Thông tin

| Nội dung | Giá trị |
|---|---|
| Họ tên | Chu Nguyễn Tùng Dương |
| MSSV | `2A202604016` |
| Email | Chưa cung cấp |
| Repository | [K5 Track 2 Day26](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability) |
| Dataset chính | `ds-952b0bb110`, gồm 20 ticket theo MSSV |
| Dataset peak dùng để eval | `ds-99d09d6db3`, gồm 20 ticket theo MSSV |
| Môi trường | Windows, Python `3.11.15`, Google ADK `2.16.1`, Langfuse SDK `4.18.0` |
| Ngày thực hành | 12/12/2026, giờ Việt Nam |

Bài thực hành mô phỏng quy trình phát hành cho trợ lý phân loại ticket vận hành của LogiX-VN. Bundle gom model, tham số, prompt và tool schema, sau đó đi qua đánh giá trước khi nhận nhãn `production`. MSSV chọn bộ ticket và lỗi hotfix cố định, nhờ đó kết quả của cùng một bundle có thể chạy lại để đối chiếu.

Trong bài thực hành này, em đánh giá baseline v1, xây dựng candidate v2 và kiểm tra quy trình chặn hotfix, phát hành ngoại lệ rồi rollback. Hai phần bonus khảo sát cách giữ nguyên bundle theo session và phát hiện thay đổi phân phối đầu vào.

## 2. CP1: Trace agent ADK

Chương trình `src/part1_adk_tracing.py` đã hoàn thành TODO 2 đến TODO 7. `GoogleADKInstrumentor` ghi span agent, LLM và tool, còn `hello_agent` đăng ký `say_hello` và nhận instruction yêu cầu gọi tool này trước khi trả lời. Lần chạy thành công bắt đầu lúc 15:39:52 và kết thúc lúc 15:41:58, có exit code 0 trong [log CP1](../../submission/evidence/cp1-run.log).

| Ví dụ | Trace id | Bằng chứng |
|---|---|---|
| Example 1 | `315e0fbf24ac0bcb03455e0ec96798ef` | [Trace tool](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/315e0fbf24ac0bcb03455e0ec96798ef), [ảnh cây span](../../submission/evidence/cp1-example1-tool.png) |
| Example 2 | `9e3e643c118e7c7c33090a4ede79176e` | [Trace có thuộc tính](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/9e3e643c118e7c7c33090a4ede79176e), [ảnh tags và metadata](../../submission/evidence/cp1-example2-tags.png) |
| Example 3 | `a34dbbf34eac498160257a633fa20cab` | [Trace pipeline](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/a34dbbf34eac498160257a633fa20cab), [ảnh hai agent](../../submission/evidence/cp1-example3-pipeline.png) |
| Example 4 | `d009a94eceb8fd223f6c5b46faa98b18` | [Trace có score](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/d009a94eceb8fd223f6c5b46faa98b18), [ảnh score](../../submission/evidence/cp1-example4-score.png) |

Example 1 có span `say_hello` với output lời chào. Example 2 mang tên `hello-agent-request`, hai tags `google-adk`, `cookbook` và metadata `example = named-trace`. Dữ liệu đối chiếu nằm trong [bản trích trace CP1](../../submission/evidence/cp1-traces.json).

Example 2 dùng `run_async()` để vòng lặp thực thi agent tiếp tục trong ngữ cảnh OpenTelemetry đang hoạt động. Các thuộc tính từ `propagate_attributes(...)` vì thế đi cùng các span của lời gọi. Trong trace Example 2, cả span `call_llm` và `say_hello` đều có tên trace, tags và metadata yêu cầu. Đường gọi đồng bộ `run()` sử dụng worker thread nên ngữ cảnh ở bên ngoài có thể không truyền sang luồng thực thi, như [hướng dẫn tích hợp ADK của Langfuse](https://langfuse.com/integrations/frameworks/google-adk) giải thích.

Ở Example 3, `researcher` ghi hai ý về Langfuse vào `research_notes`, sau đó `writer` đọc `{research_notes}` từ session state. Output của `writer` tóm tắt đúng nội dung về quan sát hệ thống, quản lý prompt, đánh giá và tích hợp framework mà `researcher` đã nêu. Hai generation tương ứng có tổng 326 và 767 token, gồm cả token suy luận, cho tổng 1.093 token trong pipeline.

Example 4 tạo trace id trước khi chạy agent rồi gắn score vào đúng id đó. Bản ghi có `name = user-feedback`, `value = 1`, `dataType = NUMERIC` và comment `The answer was helpful.`. Link trace cần quyền truy cập project Langfuse, còn các ảnh trong hồ sơ là bằng chứng xem độc lập với quyền đăng nhập.

## 3. CP2: Release unit và baseline

Hàm `compute_digest` chỉ băm các trường `model`, `params`, `prompt` và `tools` có mặt trong bundle. Chuỗi JSON chuẩn hóa thứ tự key cả ở các cấp lồng bên trong, sau đó lấy 16 ký tự hex đầu của SHA256 và thêm tiền tố `sha256:`. Các trường mô tả như `name`, `description` và `commit_message` không thay đổi hành vi nên không tham gia digest.

Registry đã đăng ký v1, gắn nhãn `production` và mirror sang Langfuse Prompt Management. [Report baseline](../../submission/reports/eval-v1-baseline.json) có `run_id` là `eval-main-974e4c1d`, model `logix-mini`, digest `sha256:417e8368e80dc27a` và version label `v1-417e8368`. Cả 20 ticket đã được chấm, `traced` bằng `true` và từng item có trace id.

| Metric baseline | Giá trị |
|---|---|
| `score` | 65% |
| `category_acc` | 85% |
| `priority_acc` | 60% |
| `escalate_acc` | 50% |
| `json_valid_rate` | 95% |
| `tool_error_rate` | 0% |
| `judge_coverage` | 100% |
| `p95_latency_ms` | 1.062,4 ms |
| `cost_per_item_usd` | 0,000064 USD |

Trường `escalate` có độ chính xác thấp nhất, ở mức 50%. Hai ticket sau cho thấy cả lỗi chuyển cấp thừa và bỏ sót chuyển cấp.

| Ticket | Nhãn đúng và output v1 | Trace và ảnh |
|---|---|---|
| `T006` | Ticket chậm hoàn tiền có `priority = P2`, `escalate = false`, nhưng v1 trả `escalate = true` | `f6703b53948efaa45cb63c7bf205c35f`, [trace](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/f6703b53948efaa45cb63c7bf205c35f), [ảnh](../../submission/evidence/cp2-v1-T006.png) |
| `T012` | Ticket hàng hỏng có lời đe dọa phản ánh lên báo chí, gold là `P1` và `true`, nhưng v1 trả `P3` và `false` | `69ce7e606732cd850979bcfd4b97a66d`, [trace](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/69ce7e606732cd850979bcfd4b97a66d), [ảnh](../../submission/evidence/cp2-v1-T012.png) |

[Ảnh lọc version v1](../../submission/evidence/cp2-v1-version-filter.png) chỉ chọn `v1-417e8368`, còn [ảnh metadata v1](../../submission/evidence/cp2-v1-version-metadata.png) nối trace với đúng bundle. Danh sách lọc bao gồm các lần chạy lặp của v1, nên số dòng trên giao diện không phải số ticket độc lập của cohort. Version là bất biến vì digest đã ghi trong registry phải tiếp tục khớp với file cấu hình, còn nhãn `production` có thể chuyển sang version khác.

Thử nghiệm sửa v1 sau đăng ký tạo digest `sha256:f749318531a3be89`, khác digest gốc `sha256:417e8368e80dc27a`. CLI dừng với exit code 1 trước khi eval, như [log kiểm tra bất biến](../../submission/evidence/cp2-immutability.log) ghi nhận. File v1 đã được hoàn tác, và kiểm tra cuối xác nhận các file cố định vẫn khớp nội dung gốc. Thay đổi hành vi tiếp theo sử dụng bundle mới.

## 4. CP3: Eval gate

Gate kiểm tra bằng chứng của cả baseline và candidate trước khi tính chất lượng. Mỗi bên phải có đủ metric, ít nhất 15 mẫu và judge coverage tối thiểu 90%. P95 latency và cost của baseline phải lớn hơn 0 để các tỉ lệ so sánh có nghĩa.

Nếu thiếu bằng chứng, gate trả `INCONCLUSIVE` và nêu rõ lý do. Nếu bằng chứng đầy đủ, gate tính đủ năm check gồm JSON hợp lệ, lỗi tool, mức giảm score, latency ratio và cost ratio. Có check không đạt thì quyết định là `FAIL`, còn `PASS` yêu cầu cả năm check đạt. Việc bằng ngưỡng được tính là đạt.

```powershell
.\.venv\Scripts\python.exe src/run.py gate --baseline submission/reports/eval-v1-baseline.json --candidate submission/reports/eval-v1-short.json --out submission/reports/gate-short.json
.\.venv\Scripts\python.exe src/run.py gate --baseline submission/reports/eval-v1-baseline.json --candidate submission/reports/eval-v1-temp.json --out submission/reports/gate-temp.json
```

| Phép thử | Kết quả và căn cứ |
|---|---|
| Giới hạn 10 ticket | [Gate short](../../submission/reports/gate-short.json) trả `INCONCLUSIVE`, exit code 2 vì `candidate: n=10 < min_samples=15.` |
| Temperature `1.0` trong `scratch/v1-temp.yaml` | [Report temperature](../../submission/reports/eval-v1-temp.json) có score 53,3333%, so với baseline 65% |
| Gate temperature | [Gate temp](../../submission/reports/gate-temp.json) trả `FAIL`, exit code 1 vì `score_drop = 0.11666700000000008` lớn hơn `0.02` |
| Bốn check còn lại của temperature | JSON 95%, tool error 0%, latency ratio 1 và cost ratio 1 đều đạt |

Hai log [gate short](../../submission/evidence/cp3-short-gate.log) và [gate temperature](../../submission/evidence/cp3-temp-gate.log) lưu kết quả thực thi. Mỗi lần eval có tên output riêng nên report thiếu mẫu không ghi đè baseline đầy đủ.

`INCONCLUSIVE` chưa cho phép kết luận về chất lượng, trong khi `FAIL` thể hiện bằng chứng đã đủ nhưng candidate không đạt policy. Cả hai quyết định đều giữ nguyên production nếu không có override hợp lệ. Check `score_drop` so với baseline giúp phát hiện mức giảm khoảng 11,6667 điểm phần trăm trong phép thử temperature, dù JSON và chi phí vẫn đạt ngưỡng.

## 5. CP4: Candidate và phát hành

Bundle v2 giữ nguyên model `logix-mini`, temperature `0.2`, `max_tokens = 256` và tool schema `order_id`. Thay đổi pinned nằm ở prompt, trong đó bổ sung tiêu chí `P1`, `P2`, `P3`, quy tắc chuyển cấp theo bằng chứng khẩn cấp và ví dụ JSON. Prompt cũng nêu không tự tăng ưu tiên chỉ vì nhãn VIP. Thay đổi này nhắm vào hai trường yếu của baseline là `priority` và `escalate`.

Digest v2 là `sha256:81e51410a523faf0`. Bảng sau dùng hai report của cùng lần release `rel-39bbd26549`, gồm [baseline](../../submission/reports/rel-39bbd26549-baseline.json) và [candidate](../../submission/reports/rel-39bbd26549-candidate.json).

| Metric | v1 | v2 |
|---|---|---|
| `score` | 65% | 88,3333% |
| `category_acc` | 85% | 90% |
| `priority_acc` | 60% | 90% |
| `escalate_acc` | 50% | 85% |
| `json_valid_rate` | 95% | 95% |
| `tool_error_rate` | 0% | 0% |
| `p95_latency_ms` | 1.062,4 ms | 1.130,4 ms |
| `cost_per_item_usd` | 0,000064 USD | 0,000090 USD |

Score tăng khoảng 23,3333 điểm phần trăm, trong đó priority tăng 30 điểm và escalate tăng 35 điểm. Đổi lại, p95 latency tăng 68 ms, tương đương khoảng 6,4006%, còn cost mỗi item tăng 0,000026 USD, tương đương 40,625%. [Gate promote](../../submission/reports/rel-39bbd26549-gate.json) ghi latency ratio `1.0640060240963856` nhỏ hơn `1.3` và cost ratio `1.4062500000000002` nhỏ hơn `2.0`, nên cả hai đánh đổi nằm trong policy.

| Release | Quyết định, hành động và trạng thái |
|---|---|
| `rel-b5c51aadac`, lúc 15:44:35 | `INCONCLUSIVE`, `paused`, production giữ v1 |
| `rel-39bbd26549`, lúc 15:44:44 | `PASS`, `promoted`, production chuyển v2 |

Lần đầu sử dụng `--judge-timeout 0.3`, khiến cả baseline và candidate chỉ có 14 trên 20 ticket được chấm, đạt coverage 70%. [Gate paused](../../submission/reports/rel-b5c51aadac-gate.json) dừng do cả hai coverage thấp hơn 90%, dù score candidate trên phần đã chấm là 92,8571%. Đây là lý do thiếu bằng chứng không được quy thành PASS.

Lần sau chấm đủ 20 ticket và đạt cả năm check, sau đó ghi audit `promoted`. Các log [paused](../../submission/evidence/cp4-paused.log), [promoted](../../submission/evidence/cp4-promoted.log) và [registry](../../release/registry.json) giữ liên kết giữa quyết định, report và version.

Trên cùng ticket `T006`, v1 trả `escalate = true`, còn [v2](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/013f33350485a2e25519b84d89fbf719) trả `false`, khớp gold. Trace v2 có id `013f33350485a2e25519b84d89fbf719`, đối chiếu với v1 `f6703b53948efaa45cb63c7bf205c35f` và hai ảnh [v1](../../submission/evidence/cp2-v1-T006.png), [v2](../../submission/evidence/cp4-v2-T006.png). V2 vẫn chưa xử lý đúng escalate của `T012`, nên mức cải thiện chưa đồng nghĩa với việc loại bỏ hết lỗi.

Lệnh `ci --candidate release/bundles/v2.yaml` đã PASS cục bộ trong [log CI v2](../../submission/evidence/cp4-ci-v2.log). Em kiểm tra thêm candidate qua [PR #1](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability/pull/1). [Lượt Actions đầu tiên](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability/actions/runs/48955832623) tại commit `0b29f548` có 61 test pass và gate PASS khi so v1 với v2, theo [log GitHub Actions](../../submission/evidence/cp4-github-actions-v1-v2.log).

Sau khi bổ sung hồ sơ phát hành, [lượt Actions tiếp theo](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability/actions/runs/48955979732) cũng xanh. Lượt này dùng registry đã chuyển production sang v2 nên so v2 với chính v2. Vì vậy, bằng chứng về mức cải thiện 65% lên 88,3333% lấy từ lượt đầu, còn lượt sau xác nhận trạng thái ổn định của bộ hồ sơ. PR #1 đã được merge vào `main` tại commit `838d2f89`.

## 6. CP5: Báo cáo sự cố hotfix

### 6.1. Timeline và thay đổi gây lỗi

`make-fault` sinh `release/bundles/v3-hotfix.yaml` từ production v2 theo MSSV. Digest hotfix là `sha256:7498379bc2ee9dbf`, được đăng ký thành v3. [Diff](../../submission/evidence/cp5-diff.log) xác nhận chỉ trường pinned `tools` thay đổi, cụ thể tên tham số `order_id` chuyển thành `orderId` trong schema của `lookup_order`.

| Thời điểm Việt Nam | Sự kiện | Bằng chứng |
|---|---|---|
| 15:45:13 | Tạo hotfix | [Log make fault](../../submission/evidence/cp5-make-fault.log) |
| 15:45:15 | CI cục bộ trả `FAIL`, exit code 1 | [Log CI hotfix](../../submission/evidence/cp5-ci-hotfix.log) |
| 15:45:22 | `blocked`, production giữ v2 | `rel-211542992f` |
| 15:46:04 | `override-promoted`, production chuyển v3 | `rel-2b5392a69b` |
| 15:46:05 | Eval production sau override | `eval-main-68aa6b07` |
| 15:46:13 | `rolled-back`, production trở về v2 | `rel-1bf9fd6293` |

Các mốc hành động phát hành lấy từ [audit của kịch bản CP5](../../submission/evidence/cp5-audit-log.jsonl) và đã đổi UTC sang giờ Việt Nam. Đây là bản sao nguyên byte của audit do CLI sinh sau rollback. Mốc bắt đầu lệnh eval và make fault lấy từ log thực thi, nên không được dùng thay cho timestamp của audit.

### 6.2. Nguyên nhân và tác động

Backend mock yêu cầu tham số `order_id`, vì vậy schema camelCase của hotfix làm các lần gọi `lookup_order` trả lỗi thiếu tham số. Bộ 20 ticket có 10 ticket cần tra cứu và cả 10 lần đều lỗi. `tool_error_rate` là 100% trên mẫu số 10 lần tra cứu, không phải 50% trên toàn bộ 20 ticket.

| Metric của release bị chặn | v2 baseline | Hotfix |
|---|---|---|
| `score` | 88,3333% | 83,3333% |
| `priority_acc` | 90% | 75% |
| `json_valid_rate` | 95% | 95% |
| `tool_error_rate` | 0% | 100% |
| `p95_latency_ms` | 1.130,4 ms | 2.150,4 ms |
| `cost_per_item_usd` | 0,000090 USD | 0,000090 USD |

[Gate bị chặn](../../submission/reports/rel-211542992f-gate.json) có ba check không đạt. Tool error 100% vượt ngưỡng 5%, score giảm 5 điểm phần trăm vượt ngưỡng 2 điểm, còn latency ratio `1.9023354564755839` vượt `1.3`. JSON hợp lệ và cost ratio vẫn đạt. Report [baseline](../../submission/reports/rel-211542992f-baseline.json) cùng [candidate](../../submission/reports/rel-211542992f-candidate.json) cho phép đối chiếu từng ticket của chính release này.

| Ticket candidate bị chặn | Biểu hiện lỗi | Trace và ảnh |
|---|---|---|
| `T002` | Có lỗi tool, priority chuyển thành `P3` trong khi gold là `P2`, latency 2.095,6 ms | `8556c9d56f942299776370568fbca9d2`, [trace](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/8556c9d56f942299776370568fbca9d2), [ảnh](../../submission/evidence/cp5-hotfix-T002.png) |
| `T025` | Có lỗi tool, priority chuyển thành `P1` trong khi gold là `P2`, latency 2.080 ms | `3ebb0437c09b8b65c82fd0ea1c20b840`, [trace](https://cloud.langfuse.com/project/cmxk5jbfy003kad0m3ce59n35/traces/3ebb0437c09b8b65c82fd0ea1c20b840), [ảnh](../../submission/evidence/cp5-hotfix-T025.png) |

Hai trace mang version label candidate `cand-7498379b`, nối lỗi tool với đúng digest hotfix. Thay đổi schema gây lỗi tra cứu, làm sai priority ở một số ticket và tăng thời gian mô phỏng do đường xử lý lỗi. Sau override, [eval production](../../submission/reports/eval-hotfix-production.json) tái hiện score 83,3333%, tool error 100% và p95 2.150,4 ms với version label `v3-7498379b`.

Nếu policy chỉ giữ hai ngưỡng tuyệt đối hiện có, hotfix này vẫn bị bắt vì tool error 100% vượt 5%, dù JSON hợp lệ đạt đúng 95%. Hai check tương đối bổ sung bằng chứng score và latency đã suy giảm so với v2. Kết luận này áp dụng cho lỗi schema của MSSV `2A202604016`, không suy rộng cho mọi loại hotfix.

### 6.3. Override, rollback và phòng ngừa

Lần override dùng tên `emergency-promotion-v1`, ticket `INC-D26-016` và reason nguyên gốc `Dien tap hotfix khan cap theo kich ban CP5, chap nhan rui ro tam thoi va chuan bi rollback`. Gate vẫn giữ quyết định `FAIL`, còn audit ghi hành động `override-promoted`, nên hồ sơ không làm mất dấu cảnh báo khi dời production sang v3.

```powershell
.\.venv\Scripts\python.exe src/run.py rollback --to-version 2 --reason 'Khoi phuc schema order_id sau khi hotfix gay loi lookup_order va regression' --ticket INC-D26-016
.\.venv\Scripts\python.exe src/run.py status
```

[Log rollback](../../submission/evidence/cp5-rollback.log) đo tổng thời gian lệnh là 2,156 giây, gồm xử lý CLI và giao tiếp dịch vụ đi kèm. Rollback chỉ dời nhãn về version 2 cùng digest đã có trong registry, nên không cần build hoặc deploy lại. [Status cuối](../../submission/evidence/cp5-final-status.log) xác nhận production v2 và đủ năm hành động `paused`, `promoted`, `blocked`, `override-promoted`, `rolled-back`. [Kiểm tra nhãn trên Langfuse](../../submission/evidence/prompt-label-verification.json) cũng xác nhận prompt `logix-ops-triage` mang nhãn `production` ở version 2, có digest `sha256:81e51410a523faf0` khớp registry cục bộ.

Để phòng lỗi tương tự, bước review schema cần kiểm tra tên tham số với hợp đồng backend, đồng thời eval phải có ticket thực sự gọi tool. Override nên yêu cầu người chịu trách nhiệm, reason, ticket và kế hoạch theo dõi rồi rollback. Các cảnh báo về tool error và p95 cần duy trì sau phát hành vì override đã chấp nhận một candidate không đạt gate.

Em đưa hotfix vào [PR #2](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability/pull/2) để kiểm tra khả năng chặn phát hành. [Lượt GitHub Actions của hotfix](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability/actions/runs/48956001490) có 61 test pass, nhưng bước eval gate kết thúc với exit code 1 vì ba check tool error, score drop và p95 latency không đạt. [Log CI hotfix](../../submission/evidence/cp5-github-actions-hotfix.log) khớp với kết quả cục bộ.

PR #2 giữ trạng thái draft và không merge vì CI đỏ là kết quả mong đợi của phép thử bản lỗi. Bundle hotfix cùng registry, audit đầy đủ của CP5 được giữ trên nhánh `lab/day26-hotfix`, gồm [bundle gốc tại commit `9f07d52e`](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability/blob/9f07d52ed96bf926007231c98ae54849d64c3168/release/bundles/v3-hotfix.yaml) và [bản sao registry sau rollback](../../submission/evidence/cp5-registry.json). Bộ hồ sơ phát hành trên `main` giữ production v2, còn nhánh hotfix dùng để chạy lại toàn bộ kịch bản sự cố.

## 7. Bonus

### 7.1. B1: Canary giữ nguyên bundle theo session

`StickyRouter.assign` gán cohort một lần rồi lưu trong `assignments`. Các lượt tiếp theo trả lại cohort cũ, kể cả khi tỉ lệ thay đổi hoặc đã abort. Hash ổn định theo `session_id` vẫn chưa đủ nếu mỗi lượt áp lại ngưỡng canary, vì bucket 20 thuộc stable ở tỉ lệ 5% nhưng thuộc canary khi ngưỡng tăng lên 25%.

`abort` đánh dấu dừng rollout, đưa tỉ lệ về 0 và trả danh sách session canary đã sắp xếp để drain. Session đang mở giữ nguyên cohort, còn session mới đi stable. `end_session` giải phóng assignment khi ticket đóng.

Bốn test trong `tests/test_my_canary.py` kiểm tra tăng tỉ lệ 5% lên 25% rồi 50%, giảm tỉ lệ, abort cùng drain và gán lại sau khi đóng session. Phép thử tăng tỉ lệ sẽ fail nếu router bốc thăm lại ở mỗi lượt. Hai file test bonus có tổng 15 trường hợp đạt, gồm 4 canary và 11 drift sau khi mở rộng tham số.

### 7.2. B2: Drift đầu vào

Hàm `psi` dùng hợp category của hai phân phối và thay giá trị 0 hoặc category thiếu bằng epsilon. Tổng các hạng `(a - e) * ln(a / e)` được tính bằng `math.fsum`, còn epsilon không hữu hạn hoặc không dương bị từ chối. Test kiểm tra hai phân phối giống nhau có PSI bằng 0, phép dịch có kết quả giải tích và trường hợp xuất hiện hoặc mất category vẫn hữu hạn.

[Lệnh drift](../../submission/evidence/bonus-drift.log) so bộ main 20 ticket của MSSV với toàn bộ 40 ticket peak, cho PSI làm tròn là 0,5623 và mức `drift`.

| Category | Main theo MSSV | Toàn bộ peak |
|---|---|---|
| `giao_tre` | 30% | 57,5% |
| `hang_hong` | 20% | 5% |
| `sai_dia_chi` | 20% | 17,5% |
| `hoan_tien` | 25% | 10% |
| `khac` | 5% | 10% |

Phép eval peak sử dụng 20 ticket được chọn theo MSSV từ pool peak 40 ticket. [Report peak](../../submission/reports/eval-v2-peak.json) vẫn dùng digest v2 `sha256:81e51410a523faf0`, nhưng score còn 81,6667%, category đạt 85%, priority và escalate cùng đạt 80%. JSON hợp lệ giảm từ 95% trên main xuống 90% trên peak, p95 tăng từ 1.130,4 lên 1.148,8 ms, còn cost giữ 0,000090 USD mỗi item.

Các metric thay đổi dù bundle không đổi vì đầu vào khác về thành phần và độ khó. Theo quy ước của lab, PSI dưới 0,1 là ổn định, từ 0,1 đến 0,2 cần theo dõi và trên 0,2 là drift. Khi vận hành, nên kết hợp PSI với số mẫu, ít nhất hai cửa sổ liên tiếp và metric chất lượng theo category. Cỡ mẫu 20 của lab chưa đủ để hiệu chuẩn một ngưỡng cảnh báo production.

## 8. Khó khăn và cách xử lý

Lần CP1 đầu tiên chạy từ 15:38:11 đến 15:38:42 gặp lỗi quota Gemini `429` và thoát với mã 1. [Log quota đã che key](../../submission/evidence/cp1-attempt1-quota.log) cùng [metadata lần đầu](../../submission/evidence/cp1-attempt1-meta.json) được giữ lại. Lần sau dùng launcher giãn các lời gọi model 17 giây, giữ nguyên logic bài CP1 và chạy thành công. Giãn yêu cầu xử lý giới hạn tần suất trong lần thực hành này, nhưng không tạo bảo đảm vượt qua mọi giới hạn quota. [Tài liệu rate limits của Gemini](https://aistudio.google.com/docs/rate-limits) mô tả các hạn mức theo project.

Trong bước kiểm tra kết nối, API đọc trace cũ của Langfuse trả `410`. Việc xác nhận dữ liệu chuyển sang Observations API v2 và Scores API v3 theo [hướng dẫn chuyển đổi API](https://langfuse.com/faq/all/deprecated-api-migration). [Bản xác nhận bảy trace đại diện](../../submission/evidence/lab-trace-verification.json) đối chiếu version, output và lỗi tool giữa backend với report. Các ảnh giao diện bổ sung bằng chứng trực quan cho việc dữ liệu đã tới Langfuse.

[Kết quả pytest cuối](../../submission/evidence/final-tests.log) ghi 61 test đạt trong 0,45 giây. [Kiểm tra khả năng tái lập](../../submission/evidence/reproducibility-check.log) trên bộ hồ sơ đầy đủ của nhánh `lab/day26-hotfix` chạy 145 kiểm tra và không có lỗi, đối chiếu 20 JSON gồm 14 report eval cùng 6 report gate. Tổng 270 lượt đánh giá ticket trong các report khớp khi chạy lại, đây là số lượt lặp qua các report chứ không phải 270 ticket độc lập.

Kiểm tra cũng xác nhận 17 file cố định khớp bản gốc, registry cùng audit có lineage đúng và production cuối trỏ v2. Quét các file văn bản của hồ sơ không tìm thấy giá trị Google API key hoặc Langfuse secret key thật. File `.env` không thuộc hồ sơ Git.

### Hạn chế và hướng phát triển

CP2 đến CP5 sử dụng mock LLM deterministic, nên cost và latency ở các bảng là số mô phỏng, không phải hóa đơn Gemini hoặc phép đo phục vụ model thật. Mỗi cohort eval chỉ có 20 ticket, vì vậy một lỗi làm thay đổi độ chính xác của một field tới 5 điểm phần trăm. Kết quả chưa mô tả độ ổn định dưới tải hoặc trên dữ liệu vận hành thực tế.

Test ẩn của coach chưa có để chạy. Kết quả đánh giá trên bộ dữ liệu giả lập cần được kiểm chứng thêm với dữ liệu vận hành, nhiều lần chạy model thật và tải đồng thời trước khi áp dụng cho hệ thống production.

## 9. Tự đánh giá

| Tiêu chí | Điểm tối đa | Điểm tạm tính | Căn cứ |
|---|---|---|---|
| C1 | 10 | 10 | Bốn trace, tool, tags, pipeline và score đã có ảnh |
| C2 | 15 | 15 | Digest, baseline, bất biến và hai trace lỗi được đối chiếu |
| C3 | 25 | 25 | Hai phép thử gate cùng các test trường hợp biên đạt |
| C4 | 20 | 20 | V2 PASS, audit đủ, PR #1 và GitHub Actions xanh |
| C5 | 20 | 20 | Có lỗi schema, ba check FAIL, PR #2 đỏ, override và rollback |
| C6 | 10 | 6 | Báo cáo, trace và commit theo checkpoint đã có, chưa xác nhận nộp LMS |
| Tổng chính | 100 | 96 | Tạm tính theo bằng chứng trước khi coach chấm |
| B1 | 5 | 5 | Router sticky cùng test phát hiện gán lại mỗi lượt |
| B2 | 5 | 5 | PSI, report peak và phân tích drift |

Em tự đánh giá tạm thời 96 điểm chính và 10 điểm bonus theo bằng chứng hiện có. Điểm thực tế phụ thuộc kết quả test ẩn và việc coach đối chiếu hồ sơ nộp bài. Hai lượt CI xanh và đỏ được dẫn bằng URL cùng log gốc để phân biệt kiểm tra candidate đạt yêu cầu với kiểm tra hotfix cố ý gây lỗi.

Kết quả thực hành cho thấy một bundle có digest giúp nối cấu hình với report và trace, còn gate cần kiểm tra bằng chứng trước khi so chất lượng. V2 cải thiện score từ 65% lên 88,3333% trong giới hạn cost và latency của policy. Hotfix schema tạo ba tín hiệu lỗi độc lập, nhưng override vẫn có thể đưa bản lỗi lên production, vì vậy audit và khả năng rollback là phần cần duy trì cùng với gate. Trạng thái cuối là production v2, digest `sha256:81e51410a523faf0`.

## 10. Tài liệu tham khảo

| Nguồn | Phạm vi sử dụng |
|---|---|
| [Repository Day26](https://github.com/ChuTungDuongg/K5-Track2-DAY26-ChuNguyenTungDuong-2A202604016-LLMOps-AgentOps-Release-Observability) | `README.md`, `CHECKPOINTS.md`, `RULES.md`, `RUBRIC.md`, `SUBMISSION.md`, docstring và test công khai |
| [Google ADK](https://adk.dev/) | Agent, tool, workflow và session state |
| [Gemini rate limits](https://aistudio.google.com/docs/rate-limits) | Phân tích lỗi quota và giãn lời gọi |
| [Langfuse tracing](https://langfuse.com/docs/observability/get-started) | Thu trace và cấu hình SDK |
| [Langfuse API migration](https://langfuse.com/faq/all/deprecated-api-migration) | Xác nhận trace và score bằng API hiện hành |
| Report, registry, audit và log trong hồ sơ này | Toàn bộ số liệu, thời gian và trace id của lần thực hành |

Công cụ hỗ trợ: Codex hỗ trợ cài đặt, kiểm thử, phân tích kết quả và biên tập báo cáo. Skill `humanizer-viet-academic` hỗ trợ rà soát diễn đạt tiếng Việt và giữ nguyên số liệu kỹ thuật.
