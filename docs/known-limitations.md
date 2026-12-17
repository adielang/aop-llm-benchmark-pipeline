# Known limitations

- **Manual input.** A manual trigger emits a fixed test payload. Production integration is pending. Validation rejects records without `is_test: true`. This flag alone cannot establish where the data came from.
- **One record per execution.** Payload restoration and verification reference the first item. Passing a batch could associate later rows with the wrong record.
- **Non-atomic duplicate detection.** Two executions can both observe a missing ID before either appends. Concurrent execution has not been tested. Run sequentially in the sandbox.
- **No explicit API retry or recovery.** A failed read-back can leave an appended row in place. A later duplicate check can skip it without verification. Inspect the row before retrying.
- **Missing-record behavior.** The assertion checks for a missing row, but the negative test is pending. The imported workflow still needs to demonstrate that an empty lookup reaches the assertion.
- **Runtime coverage.** The imported template passed four checks in one local environment. The operator restored the baseline payload, but persistence after restoration remains unverified. See the [test report and proposed v0.2.0 backlog](test-report.md).
