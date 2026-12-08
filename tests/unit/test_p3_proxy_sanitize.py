"""P3 Phase 1 proxy sanitization tests for Agent Execution Trace HTML."""

from app.modules.ai_proxy.service import sanitize_ai_fragment


def test_p3_nh3_sanitizer_preserves_trace_table_and_pending_buttons_strips_scripts() -> None:
    raw = (
        '<div class="ai-trace-panel"><table class="ai-trace-table">'
        '<tbody><tr><td colspan="5"><span class="trace-chip trace-deny">tool_role_denied</span></td></tr></tbody>'
        "</table>"
        '<div class="ai-pending-box" data-pending-action-box="pa-1">'
        '<button type="button" data-pending-action-id="pa-1" data-pending-decision="CONFIRMED" onclick="evil()">Confirm</button>'
        "</div><script>alert(1)</script></div>"
    )
    cleaned = sanitize_ai_fragment(raw)
    assert "tool_role_denied" in cleaned
    assert 'data-pending-action-id="pa-1"' in cleaned
    assert 'data-pending-decision="CONFIRMED"' in cleaned
    assert "<script>" not in cleaned
    assert "onclick" not in cleaned
