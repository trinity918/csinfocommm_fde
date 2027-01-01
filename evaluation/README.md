# Reproducing the model comparison

Run from the repository root after installing the Python requirements, configuring free-tier keys, and installing Tesseract with English and Hindi. On Windows with those language files inside WSL, set `$env:TESSERACT_CMD = "wsl.exe"` in PowerShell.

```sh
python data/generate.py
python -m evaluation.run --provider groq --split dev --output evaluation/local-dev.json
python -m evaluation.run --provider groq --split test --output evaluation/local-groq.json
python -m evaluation.run --provider gemini --split test --output evaluation/local-gemini.json
python -m evaluation.run --provider groq --model openai/gpt-oss-120b --split test --output evaluation/local-groq-large.json
```

These commands contact the named provider. Each invocation needs its own provider key. Supply `--model` to override the configured model. Change `--pause` to adjust the default 14-second delay between applicants. Use separate output names to preserve failed and repeated runs. Exit status 1 after a saved report means one or more cases failed to complete.

The runner uses the service parser and the policy 1.0 assessment. Both providers receive the same text task with caching and cross-provider fallback disabled. Local OCR reads the scanned slip. Image crops are excluded from this comparison. No manual corrections or verifications are applied. A successful run can therefore contain a correct Refer for the unverified scan.

## Reading the numbers

- The [case definitions](../data/README.md) explain the independently prepared [reference labels](truth.json). C01–C06 provide 93 development transactions. C07–C12 provide 87 test transactions. The test split contains three returned payments, three subscriptions, one refund and one bonus. A single mistake can change a rare class score substantially.
- **Decision accuracy** counts exact draft matches out of six applicants. **Field accuracy** counts matches across 36 expected values covering income, existing EMI, average balance, payment returns, proposed EMI and FOIR. A deliberately unknown value counts only when the system produces that field as unknown.
- **Net evidence accuracy** requires the selected line to match the parser’s net-pay source and the extracted amount to match the independent reference. There are 18 payslips per split. The layouts use a consistent gross, deductions, net ordering, so this metric alone cannot demonstrate robustness to reordered or unfamiliar slips.
- **Classification** compares each label in transaction order. Precision divides correct predictions by predictions of that class. Recall divides them by reference examples. Macro F1 averages the harmonic means across classes present in the reference. Undefined ratios are reported as zero. An uncertain label misses the reference class.
- **Failures** remain in the denominators. Check each case’s errors and issues alongside aggregate scores. A correct decision can mask a mistaken classification. Wrong rows use one-based positions across all monthly statements in chronological order.
- **Latency** measures successful inference separately from elapsed case time, which includes PDF reading, OCR and policy assessment. Neither includes the pause between cases. Token totals reflect usage returned on successful responses. The ₹0 estimate assumes the run stays within free quotas and excludes hosting and equipment. Remote model memory is unobservable from the client.

The test cases are separated by applicant. Both splits share document formats and several transaction descriptions. The counts describe this small synthetic corpus and cannot establish performance on production applications.

## Optional 1.5B CPU comparison

Install `llama-cpp-python==0.3.16` in a separate evaluation environment and download the Q4_K_M file from the [Qwen2.5-1.5B-Instruct model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF). Neither the binding nor the weights are needed to run CreditLens or its Docker image.

```sh
python -m evaluation.small --model /path/to/qwen2.5-1.5b-instruct-q4_k_m.gguf --output evaluation/local-qwen.json
```

The recorded comparison used five CPU threads in WSL and a 4,096-token context. The six serialized text payloads matched those sent to the cloud benchmarks. The local decoder had a 900-token output ceiling and used the same source-ID validation. Per-case token counts include rejected responses. Summary token counts and median latency describe completed cases, as in the cloud reports.
