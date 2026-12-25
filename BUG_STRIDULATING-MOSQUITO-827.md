# 🟢 `[BUG-STRIDULATING-MOSQUITO-827]` CI Gate timeout on PR #861: SHUB evaluates 14 LLM batches on auto-generated carrier_board_routing.py and splits rule catalogs

- **UUID**: `c37f1a5b-beaf-4355-bae6-108d53e719ec`
- **ID**: `BUG-STRIDULATING-MOSQUITO-827`
- **Status**: `CLOSED`
- **Severity**: `HIGH`
- **Category**: `INFRASTRUCTURE`
- **Component**: `provider/code_review/bot_reviewer.py`
- **Resolved**: `2026-12-25 04:04:17 UTC`
- **Accepted**: `2026-12-25 04:04:43 UTC`

#### Description

GitHub Actions CI Gate Validation on PR #861 (run 48694032775 / job 149676453931) exceeded the 60-minute job timeout during SHUB offline compliance diff review: (1) auto-generated 5,500-line projects/carrier_board/carrier_board_routing.py (emitted from pcb_routing.py.j2) lacked an ignore-file pragma / generated-header auto-skip, producing 7 chunks x 2 rule batches = 14 slow CPU LLM calls (~65 min); (2) prose .md/.txt files with 'pcb' in their path (supplier_pcb_review_deck.md) and non-HTML .txt.j2/.md.j2 summary templates routed 17-18 code rules instead of privacy/template rules; (3) MAX_RULES_CHARS_PER_BATCH=22000 split 15-18 rule catalogs (~27-30k chars, ~6.8k tokens within 16k ctx) into 2 batches per chunk, doubling LLM calls and evicting the Llama KV-cache prefix.

#### Attached Commits

- `7f70f769bda8`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:88ea303b --> Run SHUB diff review on auto-generated carrier_board_routing.py and verify 0 LLM calls are made | `PYTHONPATH=.:tools python tools/bot_review.py --revision HEAD --file projects/carrier_board/carrier_board_routing.py`
- [ ] <!-- task:bad778e9 --> Verify byte-identical bot_reviewer.py synchronization between hardware and firmware | `diff -u provider/code_review/bot_reviewer.py ../firmware/tools/dashboard/provider/code_review/bot_reviewer.py`

#### Resolution Notes

Auto-suppressed machine-generated files containing '@generated' or 'Generated automatically via' headers (plus ignore-file pragma in pcb_routing.py.j2), scoped .md/.txt prose files to AGENTS.PERSONAL_PRIVACY and .txt.j2/.md.j2 summary templates to privacy + Jinja2 rules, and increased MAX_RULES_CHARS_PER_BATCH to 32000 & MAX_HUNK_ADDED_LINES_PER_CHUNK to 160 across hardware and firmware, cutting PR #861 SHUB CI batches from 32 to 8 KV-cached calls.
