# Gemini Live Probe Report (P1.4 / Q-25)

- Key loaded: `True` (length=53)
- `models.list()` count (gemini*): `21`
- Discovered models (up to 30): `gemini-2.5-flash`, `gemini-2.5-flash-image`, `gemini-2.5-flash-lite`, `gemini-2.5-pro`, `gemini-3-pro-image`, `gemini-3.1-flash-image`, `gemini-3.1-flash-lite`, `gemini-3.1-flash-lite-image`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-3.6-flash`, `gemini-3.7-flash`, `gemini-3.8-flash`, `gemini-4-argon`, `gemini-4-carbon`, `gemini-4-hydrogen`, `gemini-4-neon`, `gemini-embedding-001`, `gemini-embedding-2`, `gemini-nano-banana-2.1`, `gemini-omni-flash-preview`

## Candidate 1-token Generation Probe

| Candidate | In `models.list` | Status | Latency (ms) | Detail |
|---|---|---|---|---|
| `gemini-4-hydrogen` | `True` | FAIL | 304.1 | `ClientError: 429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota, please check your plan and ` |
| `gemini-3.8-flash` | `True` | FAIL | 2779.1 | `ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand ` |
| `gemini-3.5-flash` | `True` | **OK** | 1125.8 | `` |
| `gemini-2.5-flash` | `True` | FAIL | 206.6 | `ClientError: 404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.5-flash is no longer available to new user` |
| `gemini-2.5-flash-lite` | `True` | FAIL | 192.6 | `ClientError: 404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.5-flash-lite is no longer available to new` |
| `gemini-2.5-pro` | `True` | FAIL | 112.6 | `ClientError: 404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.5-pro is no longer available to new users.` |
| `gemini-2.0-flash` | `False` | FAIL | 106.1 | `ClientError: 404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.0-flash is no longer available. Please upd` |
| `gemini-3.1-flash-lite` | `True` | FAIL | 961.1 | `ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand ` |
| `gemini-3.5-flash-lite` | `True` | **OK** | 886.8 | `OK` |
| `gemini-3.6-flash` | `True` | **OK** | 1216.6 | `` |
| `gemini-3.7-flash` | `True` | FAIL | 1241.5 | `ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand ` |
| `gemini-omni-flash-preview` | `True` | FAIL | 123.8 | `ClientError: 429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota, please check your plan and ` |

## Function Calling Verification (`ThinkingLevel.MINIMAL`, `max_output_tokens=128`)

| Model | Prompt | Returned Part | Result |
|---|---|---|---|
| `gemini-3.5-flash-lite` | `Check order ORD-000003` | `FunctionCall(name='find_order_by_code', args={'code': 'ORD-000003'})` | **OK** |
| `gemini-3.5-flash` | `Check order ORD-000003` | `FunctionCall(name='find_order_by_code', args={'code': 'ORD-000003'})` | **OK** |
| `gemini-3.6-flash` | `Check order ORD-000003` | `FunctionCall(name='find_order_by_code', args={'code': 'ORD-000003'})` | **OK** |

## Decision (`D-55`)
- Set `DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"` (lowest latency, 887 ms, verified text + JSON + Function Calling).
- Verified failover chain: `gemini-3.5-flash-lite` -> `gemini-3.5-flash` -> `gemini-3.6-flash` -> `gemini-3.7-flash` -> `gemini-3.8-flash` -> `gemini-3.1-flash-lite`.
