/* Logistics Operations System — CSP-safe Vanilla JS Loader (Zero external CDNs, Zero AI logic) */
(function () {
  "use strict";

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getCookie(name) {
    var prefix = name + "=";
    var parts = document.cookie ? document.cookie.split(";") : [];
    for (var i = 0; i < parts.length; i++) {
      var c = parts[i].trim();
      if (c.indexOf(prefix) === 0) return decodeURIComponent(c.slice(prefix.length));
    }
    return "";
  }

  function formatVnd(amount) {
    var n = Number(amount);
    if (isNaN(n)) return String(amount);
    return n.toLocaleString("vi-VN") + " đ";
  }

  function formatDateTime(iso) {
    if (!iso) return "—";
    try {
      var d = new Date(iso);
      if (isNaN(d.getTime())) return String(iso);
      return d.toLocaleString("vi-VN", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit"
      });
    } catch (_) {
      return String(iso);
    }
  }

  function badgeClass(status) {
    var s = String(status || "").toUpperCase();
    if (["COMPLETED", "PAID", "ACTIVE", "PUBLISHED", "APPROVED", "DELIVERED", "CLOSED"].indexOf(s) >= 0) {
      return "badge badge-green";
    }
    if (["NEW", "CONFIRMED", "ASSIGNED", "IN_PROGRESS", "IN_TRANSIT", "PICKED_UP", "IN_STORAGE", "HANDED_OVER"].indexOf(s) >= 0) {
      return "badge badge-blue";
    }
    if (["QUOTING", "RESERVED", "HELD", "PARTIALLY_PAID", "WAITING_RECEIPT", "PENDING", "DRAFT", "UNASSIGNED"].indexOf(s) >= 0) {
      return "badge badge-amber";
    }
    if (["CANCELLED", "LOCKED", "MAINTENANCE", "INACTIVE", "UNPAID", "REJECTED", "CLOSED_LOST", "OVERDUE"].indexOf(s) >= 0) {
      return "badge badge-red";
    }
    return "badge badge-neutral";
  }

  /* 1. Format KPI numeric values cleanly while preserving server-rendered raw text */
  document.querySelectorAll("[data-kpi-format]").forEach(function (el) {
    var raw = el.getAttribute("data-raw-value");
    var key = el.getAttribute("data-kpi-format") || "";
    if (raw === null) return;
    if (key.indexOf("_vnd") >= 0) {
      el.textContent = formatVnd(raw);
    } else {
      var n = Number(raw);
      if (!isNaN(n)) el.textContent = n.toLocaleString("vi-VN");
    }
  });

  /* 2. Auto-load any [hx-get] AI slots natively (no external HTMX CDN required) */
  function loadSlotElement(el, url) {
    el.innerHTML = '<p class="text-subtle">Đang nạp dữ liệu từ AI Gateway...</p>';
    fetch(url, { credentials: "same-origin" })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.text();
      })
      .then(function (htmlText) {
        if (!htmlText || !htmlText.trim()) {
          el.innerHTML = '<p class="text-subtle">Tính năng AI cho mục này đang tắt theo cờ hệ thống.</p>';
          return;
        }
        el.innerHTML = htmlText;
        bindAiActionButtons(el);
      })
      .catch(function () {
        el.innerHTML = '<div class="ai-unavailable">AI không khả dụng.</div>';
      });
  }

  function bindAiActionButtons(container) {
    container.querySelectorAll("button[data-ai-action]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var action = btn.getAttribute("data-ai-action");
        var card = btn.closest("[data-ai-run-id]");
        var runId = card ? card.getAttribute("data-ai-run-id") : "";
        var slot = card ? card.getAttribute("data-ai-slot") : "";
        var actionsBar = btn.parentElement;
        if (actionsBar) {
          actionsBar.innerHTML =
            '<span class="badge badge-ai">Đã ghi nhận lựa chọn: ' +
            escapeHtml(action) +
            (runId ? " (run: " + escapeHtml(runId.slice(0, 8)) + "...)" : "") +
            "</span>";
        }
        if (runId && slot) {
          var headers = { "Content-Type": "application/json" };
          var csrf = getCookie("los_csrf");
          if (csrf) headers["X-CSRF-Token"] = csrf;
          fetch("/ui/ai/feedback", {
            method: "POST",
            credentials: "same-origin",
            headers: headers,
            body: JSON.stringify({ ai_run_id: runId, slot: slot, action: action })
          }).catch(function () {});
        }
      });
    });
  }

  document.querySelectorAll("[hx-get]").forEach(function (el) {
    var url = el.getAttribute("hx-get");
    if (url) loadSlotElement(el, url);
  });

  /* 3. Copy-to-clipboard buttons (e.g. one-time lookup token) */
  document.querySelectorAll("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var targetId = btn.getAttribute("data-copy-target");
      var target = document.getElementById(targetId);
      if (!target) return;
      var val = target.textContent.trim();
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).then(function () {
          var prev = btn.textContent;
          btn.textContent = "Đã sao chép!";
          setTimeout(function () { btn.textContent = prev; }, 1800);
        });
      }
    });
  });

  /* 4. Login quick-fill buttons for UAT demo accounts */
  document.querySelectorAll("[data-demo-user]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var u = document.getElementById("username");
      var p = document.getElementById("password");
      if (u) u.value = btn.getAttribute("data-demo-user") || "";
      if (p) p.value = "UatPass@2026!";
      if (u) u.focus();
    });
  });

  /* 5. Internal Operations & AI Showcase Workspace */
  var workspace = document.getElementById("ops-workspace");
  if (!workspace) return;

  var aiEnabled = workspace.getAttribute("data-ai-enabled") === "true";
  var userRoles = (workspace.getAttribute("data-roles") || "").split(",").filter(Boolean);
  var loadedTabs = {};

  function hasRole(code) {
    return userRoles.indexOf(code) >= 0;
  }

  function activateTab(tabName) {
    workspace.querySelectorAll(".tab-btn").forEach(function (b) {
      b.classList.toggle("active", b.getAttribute("data-tab") === tabName);
    });
    workspace.querySelectorAll(".tab-panel").forEach(function (p) {
      p.classList.toggle("active", p.getAttribute("data-panel") === tabName);
    });
    if (!loadedTabs[tabName]) {
      loadedTabs[tabName] = true;
      loadTabData(tabName);
    }
  }

  workspace.querySelectorAll(".tab-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      activateTab(btn.getAttribute("data-tab"));
    });
  });

  function apiGet(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) {
      if (!r.ok) {
        return r.json().catch(function () { return {}; }).then(function (body) {
          throw new Error("HTTP " + r.status + (body.message ? " — " + body.message : ""));
        });
      }
      return r.json();
    });
  }

  function apiPostRaw(url, payload, extraHeaders) {
    var headers = Object.assign({ "Content-Type": "application/json" }, extraHeaders || {});
    var csrf = getCookie("los_csrf");
    if (csrf) headers["X-CSRF-Token"] = csrf;
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: headers,
      body: JSON.stringify(payload)
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) {
        return { status: r.status, ok: r.ok, body: body };
      });
    });
  }

  function showAiSlotInBox(boxId, slot, paramsObj) {
    var box = document.getElementById(boxId);
    if (!box) return;
    box.style.display = "block";
    var qs = new URLSearchParams(paramsObj || {}).toString();
    var url = "/ui/ai/slot/" + encodeURIComponent(slot) + (qs ? "?" + qs : "");
    loadSlotElement(box, url);
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function loadTabData(tabName) {
    if (tabName === "requests") loadRequestsTab();
    if (tabName === "orders") loadOrdersTab();
    if (tabName === "dispatch") loadDispatchTab();
    if (tabName === "warehouse") loadWarehouseTab();
  }

  /* --- Tab: Requests & Completeness (Sales / Manager) --- */
  var cachedRequests = [];

  function inspectRequestCompleteness(reqId) {
    var box = document.getElementById("requests-detail-box");
    if (!box) return;
    box.style.display = "block";
    box.innerHTML = '<p class="text-subtle">Đang kiểm tra tính đầy đủ (/api/v1/requests/' + escapeHtml(reqId) + '/completeness)...</p>';
    apiGet("/api/v1/requests/" + reqId + "/completeness")
      .then(function (comp) {
        var mf = comp.missing_fields || [];
        var ok = Boolean(comp.is_complete_for_quote);
        box.innerHTML =
          "<h4>Kiểm tra tính đầy đủ (D-17) — Hồ sơ REQ #" + escapeHtml(comp.request_id || reqId) + "</h4>" +
          "<p><strong>Trạng thái gửi báo giá:</strong> " +
          (ok ? '<span class="badge badge-green">ĐỦ ĐIỀU KIỆN GỬI BÁO GIÁ</span>' : '<span class="badge badge-red">CHẶN GỬI BÁO GIÁ (THIẾU THÔNG TIN)</span>') +
          "</p>" +
          (mf.length
            ? "<p><strong>" + mf.length + " trường bắt buộc còn thiếu:</strong> " + mf.map(function (f) { return "<code>" + escapeHtml(f) + "</code>"; }).join(", ") + "</p>"
            : "<p class='text-muted'>Hồ sơ đã có đầy đủ toàn bộ thông tin bắt buộc để lập và gửi báo giá.</p>");
        box.scrollIntoView({ behavior: "smooth", block: "nearest" });
      })
      .catch(function (e) {
        box.innerHTML = '<p class="alert alert-error">Không thể kiểm tra: ' + escapeHtml(e.message) + "</p>";
      });
  }

  function renderRequestsTable() {
    var tbody = document.getElementById("requests-tbody");
    if (!tbody) return;
    var q = ((document.getElementById("req-search-input") || {}).value || "").trim().toLowerCase();
    var mode = ((document.getElementById("req-filter-select") || {}).value || "ALL");

    var filtered = cachedRequests.filter(function (req) {
      var missing = req.current_missing_fields || req.intake_missing_fields || [];
      if (mode === "INCOMPLETE" && missing.length === 0) return false;
      if (mode !== "ALL" && mode !== "INCOMPLETE" && req.status !== mode) return false;
      if (q) {
        var hay = (String(req.code || "") + " " + String(req.initial_customer_name || "") + " " + String(req.service_type || "")).toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });

    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="6" class="text-subtle">Không có hồ sơ nào khớp bộ lọc.</td></tr>';
      return;
    }

    tbody.innerHTML = filtered.map(function (req) {
      var missing = req.current_missing_fields || req.intake_missing_fields || [];
      var missingHtml = missing.length
        ? '<span class="badge badge-amber">Thiếu ' + missing.length + " trường (D-17)</span>"
        : '<span class="badge badge-green">Đủ thông tin</span>';
      var aiBtn = aiEnabled
        ? ' <button type="button" class="btn btn-ai btn-sm" data-ai-req="' + req.id + '">✨ Trợ lý AI</button>'
        : "";
      return (
        "<tr>" +
        '<td class="mono"><strong>' + escapeHtml(req.code) + "</strong></td>" +
        "<td>" + escapeHtml(req.service_type) + "</td>" +
        "<td>" + escapeHtml(req.initial_customer_name || "—") + "<br><span class='text-subtle'>" + escapeHtml(req.initial_phone_normalized || "") + "</span></td>" +
        '<td><span class="' + badgeClass(req.status) + '">' + escapeHtml(req.status) + "</span></td>" +
        "<td>" + missingHtml + "</td>" +
        '<td><button type="button" class="btn btn-secondary btn-sm" data-check-req="' + req.id + '">Kiểm tra trường</button> <button type="button" class="btn btn-secondary btn-sm" data-tl-req="' + req.id + '">Lịch sử</button>' + aiBtn + "</td>" +
        "</tr>"
      );
    }).join("");

    tbody.querySelectorAll("[data-check-req]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        inspectRequestCompleteness(btn.getAttribute("data-check-req"));
      });
    });

    tbody.querySelectorAll("[data-tl-req]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = btn.getAttribute("data-tl-req");
        var box = document.getElementById("requests-detail-box");
        if (!box) return;
        box.style.display = "block";
        box.innerHTML = '<p class="text-subtle">Đang tải dòng thời gian hồ sơ...</p>';
        apiGet("/api/v1/requests/" + id + "/timeline")
          .then(function (tl) {
            var evs = tl.events || tl.items || [];
            box.innerHTML =
              "<h4>Lịch sử rà soát hồ sơ — " + escapeHtml(tl.request_code || ("REQ #" + id)) + "</h4>" +
              (evs.length
                ? "<ul class='list-clean'>" + evs.map(function (ev) {
                    return "<li><span><strong>" + escapeHtml(ev.action || ev.event_type || "EVENT") + "</strong>" +
                      (ev.summary || ev.reason ? " — " + escapeHtml(ev.summary || ev.reason) : "") +
                      "</span><span class='text-subtle mono'>" + escapeHtml(formatDateTime(ev.occurred_at || ev.created_at)) + "</span></li>";
                  }).join("") + "</ul>"
                : "<p class='text-subtle'>Chưa có sự kiện nào được ghi nhận.</p>");
            box.scrollIntoView({ behavior: "smooth", block: "nearest" });
          })
          .catch(function (e) {
            box.innerHTML = '<p class="alert alert-error">Không thể tải lịch sử: ' + escapeHtml(e.message) + "</p>";
          });
      });
    });

    tbody.querySelectorAll("[data-ai-req]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        showAiSlotInBox("requests-ai-box", "request.detail.assist", { entity_id: btn.getAttribute("data-ai-req") });
      });
    });
  }

  function loadRequestsTab() {
    var tbody = document.getElementById("requests-tbody");
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="6" class="text-subtle">Đang tải danh sách yêu cầu...</td></tr>';

    var searchEl = document.getElementById("req-search-input");
    var filterEl = document.getElementById("req-filter-select");
    var quickBtn = document.getElementById("btn-check-req1");
    if (searchEl && !searchEl.dataset.bound) {
      searchEl.dataset.bound = "1";
      searchEl.addEventListener("input", renderRequestsTable);
    }
    if (filterEl && !filterEl.dataset.bound) {
      filterEl.dataset.bound = "1";
      filterEl.addEventListener("change", renderRequestsTable);
    }
    if (quickBtn && !quickBtn.dataset.bound) {
      quickBtn.dataset.bound = "1";
      quickBtn.addEventListener("click", function () {
        inspectRequestCompleteness(1);
      });
    }

    apiGet("/api/v1/requests?page_size=50")
      .then(function (data) {
        cachedRequests = data.items || [];
        renderRequestsTable();
      })
      .catch(function (e) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-subtle">Không có quyền hoặc lỗi tải: ' + escapeHtml(e.message) + "</td></tr>";
      });
  }

  /* --- Tab: Orders & Finance --- */
  function loadOrdersTab() {
    var tbody = document.getElementById("orders-tbody");
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="7" class="text-subtle">Đang tải danh sách đơn hàng...</td></tr>';
    apiGet("/api/v1/orders?page_size=30")
      .then(function (data) {
        var items = data.items || [];
        if (!items.length) {
          tbody.innerHTML = '<tr><td colspan="7" class="text-subtle">Chưa có đơn hàng nào.</td></tr>';
          return;
        }
        tbody.innerHTML = items.map(function (ord) {
          var receivable = Number(ord.receivable != null ? ord.receivable : 0);
          var collected = Number(ord.collected_total != null ? ord.collected_total : 0);
          var outstanding = Number(ord.outstanding != null ? ord.outstanding : 0);
          var payStatus = ord.payment_status || "UNPAID";
          var pdfLink = ord.quote_id
            ? '<a class="btn btn-secondary btn-sm" href="/api/v1/quotes/' + ord.quote_id + '/pdf" target="_blank">PDF</a>'
            : "";
          var tlBtn = ' <button type="button" class="btn btn-secondary btn-sm" data-tl-ord="' + ord.id + '">Lịch sử</button>';
          var aiBtn = aiEnabled
            ? ' <button type="button" class="btn btn-ai btn-sm" data-ai-ord="' + ord.id + '">✨ AI</button>'
            : "";
          return (
            "<tr>" +
            '<td class="mono"><strong>' + escapeHtml(ord.code) + "</strong></td>" +
            "<td>" + escapeHtml(ord.service_type) + "</td>" +
            '<td><span class="' + badgeClass(ord.status) + '">' + escapeHtml(ord.status) + "</span></td>" +
            '<td class="text-right mono">' + escapeHtml(formatVnd(receivable)) + "</td>" +
            '<td class="text-right mono">' + escapeHtml(formatVnd(collected)) + "</td>" +
            '<td class="text-right mono"><strong>' + escapeHtml(formatVnd(outstanding)) + '</strong><br><span class="' + badgeClass(payStatus) + '">' + escapeHtml(payStatus) + "</span></td>" +
            "<td>" + pdfLink + tlBtn + aiBtn + "</td>" +
            "</tr>"
          );
        }).join("");

        tbody.querySelectorAll("[data-tl-ord]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            var id = btn.getAttribute("data-tl-ord");
            var box = document.getElementById("orders-detail-box");
            if (!box) return;
            box.style.display = "block";
            box.innerHTML = '<p class="text-subtle">Đang tải dòng thời gian đơn hàng...</p>';
            apiGet("/api/v1/orders/" + id + "/timeline")
              .then(function (tl) {
                var evs = tl.events || tl.items || [];
                box.innerHTML =
                  "<h4>Lịch sử rà soát đơn hàng — " + escapeHtml(tl.order_code || ("ORD #" + id)) + "</h4>" +
                  (evs.length
                    ? "<ul class='list-clean'>" + evs.map(function (ev) {
                        return "<li><span><strong>" + escapeHtml(ev.action || ev.event_type || "EVENT") + "</strong>" +
                          (ev.summary || ev.reason ? " — " + escapeHtml(ev.summary || ev.reason) : "") +
                          "</span><span class='text-subtle mono'>" + escapeHtml(formatDateTime(ev.occurred_at || ev.created_at)) + "</span></li>";
                      }).join("") + "</ul>"
                    : "<p class='text-subtle'>Chưa có sự kiện nào được ghi nhận.</p>");
                box.scrollIntoView({ behavior: "smooth", block: "nearest" });
              })
              .catch(function (e) {
                box.innerHTML = '<p class="alert alert-error">Không thể tải lịch sử: ' + escapeHtml(e.message) + "</p>";
              });
          });
        });

        tbody.querySelectorAll("[data-ai-ord]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            showAiSlotInBox("orders-ai-box", "order.detail.assistant", { entity_id: btn.getAttribute("data-ai-ord") });
          });
        });
      })
      .catch(function (e) {
        tbody.innerHTML = '<tr><td colspan="7" class="text-subtle">Không có quyền hoặc lỗi tải: ' + escapeHtml(e.message) + "</td></tr>";
      });

    var debtBtn = document.getElementById("btn-view-debt");
    if (debtBtn && !debtBtn.dataset.bound) {
      debtBtn.dataset.bound = "1";
      debtBtn.addEventListener("click", function () {
        var box = document.getElementById("orders-detail-box");
        if (!box) return;
        box.style.display = "block";
        box.innerHTML = '<p class="text-subtle">Đang tải danh sách công nợ (/api/v1/payments/debt)...</p>';
        apiGet("/api/v1/payments/debt")
          .then(function (data) {
            var rows = data.items || [];
            var totalOut = rows.reduce(function (acc, r) { return acc + Number(r.outstanding || 0); }, 0);
            box.innerHTML =
              "<h4>Bảng theo dõi Công nợ phải thu (" + rows.length + " đơn · Tổng còn nợ: " + escapeHtml(formatVnd(totalOut)) + ")</h4>" +
              '<div class="table-wrap"><table class="data-table"><thead><tr><th>Mã đơn</th><th>Trạng thái đơn</th><th>Hạn thanh toán</th><th class="text-right">Phải thu</th><th class="text-right">Còn nợ</th><th>Thanh toán</th></tr></thead><tbody>' +
              rows.map(function (r) {
                return (
                  "<tr>" +
                  '<td class="mono"><strong>' + escapeHtml(r.order_code) + "</strong></td>" +
                  '<td><span class="' + badgeClass(r.order_status) + '">' + escapeHtml(r.order_status) + "</span></td>" +
                  '<td class="mono">' + escapeHtml(r.due_date || "—") + (r.is_overdue ? ' <span class="badge badge-red">QUÁ HẠN</span>' : "") + "</td>" +
                  '<td class="text-right mono">' + escapeHtml(formatVnd(r.receivable)) + "</td>" +
                  '<td class="text-right mono"><strong>' + escapeHtml(formatVnd(r.outstanding)) + "</strong></td>" +
                  '<td><span class="' + badgeClass(r.payment_status) + '">' + escapeHtml(r.payment_status) + "</span></td>" +
                  "</tr>"
                );
              }).join("") +
              "</tbody></table></div>";
            box.scrollIntoView({ behavior: "smooth", block: "nearest" });
          })
          .catch(function (e) {
            box.innerHTML = '<p class="alert alert-error">Lỗi tải công nợ: ' + escapeHtml(e.message) + "</p>";
          });
      });
    }

    var overBtn = document.getElementById("btn-test-overcollect");
    if (overBtn && !overBtn.dataset.bound) {
      overBtn.dataset.bound = "1";
      overBtn.addEventListener("click", function () {
        var box = document.getElementById("orders-detail-box");
        if (!box) return;
        box.style.display = "block";
        box.innerHTML = '<p class="text-subtle">Đang gửi thử phiếu thu vượt 2.000.000 đ (> 1.800.000 đ) vào ORD-000003...</p>';
        apiPostRaw(
          "/api/v1/orders/3/payments",
          {
            amount: 2000000,
            payment_method: "CASH",
            occurred_at: new Date().toISOString(),
            note: "Demo kiem chung khoa chong thu vuot BR-14"
          },
          { "Idempotency-Key": "demo-overcollect-" + Date.now() }
        ).then(function (res) {
          if (!res.ok) {
            box.innerHTML =
              '<div class="alert alert-success"><strong>🛡️ Khóa chống thu vượt hoạt động chính xác (HTTP ' +
              escapeHtml(res.status) + ")!</strong><br>" +
              "Mã lỗi: <code>" + escapeHtml(res.body.code || "CONFLICT") + "</code> — " +
              escapeHtml(res.body.message || "PostgreSQL CHECK (collected_total <= receivable) đã chặn giao dịch vượt công nợ.") +
              "</div>";
          } else {
            box.innerHTML = '<div class="alert alert-info">Giao dịch đã được ghi nhận (HTTP ' + res.status + ").</div>";
          }
          box.scrollIntoView({ behavior: "smooth", block: "nearest" });
        });
      });
    }

    var riskBtn = document.getElementById("btn-run-payment-risk");
    if (riskBtn && !riskBtn.dataset.bound) {
      riskBtn.dataset.bound = "1";
      riskBtn.addEventListener("click", function () {
        showAiSlotInBox("orders-ai-box", "payments.list.risk", {});
      });
    }
  }

  /* --- Tab: Dispatch (Bookings, Fleet, Rentals, Trips) --- */
  function loadDispatchTab() {
    var bBody = document.getElementById("bookings-tbody");
    var vBody = document.getElementById("vehicles-tbody");
    var rBody = document.getElementById("rentals-tbody");
    var tBody = document.getElementById("trips-tbody");

    if (bBody) {
      apiGet("/api/v1/bookings?page_size=20")
        .then(function (data) {
          var items = data.items || [];
          bBody.innerHTML = items.length
            ? items.map(function (b) {
                var src = b.transport_trip_id ? "Vận tải (TRP #" + b.transport_trip_id + ")" : "Thuê xe (RNT #" + b.rental_record_id + ")";
                return (
                  "<tr>" +
                  "<td>" + escapeHtml(src) + "</td>" +
                  '<td class="mono">Xe #' + escapeHtml(b.vehicle_id) + (b.driver_id ? " · TX #" + escapeHtml(b.driver_id) : " · Tự lái") + "</td>" +
                  "<td>" + escapeHtml(formatDateTime(b.start_at)) + " → " + escapeHtml(formatDateTime(b.end_at)) + "</td>" +
                  '<td><span class="' + badgeClass(b.status) + '">' + escapeHtml(b.status) + "</span></td>" +
                  "</tr>"
                );
              }).join("")
            : '<tr><td colspan="4" class="text-subtle">Chưa có lịch điều phối.</td></tr>';
        })
        .catch(function (e) {
          bBody.innerHTML = '<tr><td colspan="4" class="text-subtle">Lỗi tải: ' + escapeHtml(e.message) + "</td></tr>";
        });
    }

    if (vBody) {
      apiGet("/api/v1/vehicles?page_size=20")
        .then(function (data) {
          var items = data.items || [];
          vBody.innerHTML = items.map(function (v) {
            return (
              "<tr>" +
              '<td class="mono"><strong>' + escapeHtml(v.plate_raw || v.plate_normalized) + "</strong></td>" +
              '<td class="text-right mono">' + escapeHtml(Number(v.capacity_kg || 0).toLocaleString("vi-VN")) + " kg</td>" +
              '<td><span class="' + badgeClass(v.status) + '">' + escapeHtml(v.status) + "</span></td>" +
              "</tr>"
            );
          }).join("");
        })
        .catch(function () {});
    }

    if (rBody) {
      apiGet("/api/v1/rentals?page_size=20")
        .then(function (data) {
          var items = data.items || [];
          rBody.innerHTML = items.length
            ? items.map(function (rnt) {
                var eligBtn = '<button type="button" class="btn btn-secondary btn-sm" data-elig-rnt="' + rnt.id + '" data-rnt-code="' + escapeHtml(rnt.code) + '">🔍 Xe đủ điều kiện</button>';
                var guardBtn = (rnt.status === "UNASSIGNED" && hasRole("DSP"))
                  ? ' <button type="button" class="btn btn-danger btn-sm" data-hold-maint="' + rnt.id + '" data-rnt-ver="' + rnt.version + '" data-rnt-code="' + escapeHtml(rnt.code) + '">🛡️ Thử giữ xe bảo trì</button>'
                  : "";
                return (
                  "<tr>" +
                  '<td class="mono"><strong>' + escapeHtml(rnt.code) + "</strong></td>" +
                  "<td>" + escapeHtml(formatDateTime(rnt.rental_start_at)) + " → " + escapeHtml(formatDateTime(rnt.rental_end_at)) + "</td>" +
                  '<td class="mono">' + escapeHtml(rnt.plate_raw || "Chưa gán xe") + "</td>" +
                  '<td><span class="' + badgeClass(rnt.status) + '">' + escapeHtml(rnt.status) + "</span></td>" +
                  "<td>" + eligBtn + guardBtn + "</td>" +
                  "</tr>"
                );
              }).join("")
            : '<tr><td colspan="5" class="text-subtle">Chưa có hợp đồng thuê xe.</td></tr>';

          rBody.querySelectorAll("[data-elig-rnt]").forEach(function (btn) {
            btn.addEventListener("click", function () {
              var id = btn.getAttribute("data-elig-rnt");
              var code = btn.getAttribute("data-rnt-code");
              var box = document.getElementById("dispatch-detail-box");
              if (!box) return;
              box.style.display = "block";
              box.innerHTML = '<p class="text-subtle">Đang lọc xe rảnh & đủ điều kiện cho ' + escapeHtml(code) + "...</p>";
              apiGet("/api/v1/rentals/" + id + "/eligible-vehicles")
                .then(function (vehs) {
                  box.innerHTML =
                    "<h4>Danh sách xe đủ điều kiện cho " + escapeHtml(code) + " (" + vehs.length + " xe ACTIVE & không trùng lịch)</h4>" +
                    "<p class='text-subtle'>Hệ thống đã tự động loại bỏ xe đang bảo trì (<code>51C-200.03 MAINTENANCE</code>), ngừng hoạt động (<code>51C-200.04 INACTIVE</code>) và các xe trùng lịch.</p>" +
                    "<ul class='list-clean'>" +
                    vehs.map(function (v) {
                      return "<li><strong class='mono'>" + escapeHtml(v.plate_raw) + "</strong> (" + escapeHtml(Number(v.capacity_kg || 0).toLocaleString("vi-VN")) + ' kg) <span class="badge badge-green">' + escapeHtml(v.status) + "</span></li>";
                    }).join("") +
                    "</ul>";
                  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
                })
                .catch(function (e) {
                  box.innerHTML = '<p class="alert alert-error">Lỗi lọc xe: ' + escapeHtml(e.message) + "</p>";
                });
            });
          });

          rBody.querySelectorAll("[data-hold-maint]").forEach(function (btn) {
            btn.addEventListener("click", function () {
              var id = btn.getAttribute("data-hold-maint");
              var ver = Number(btn.getAttribute("data-rnt-ver") || 1);
              var code = btn.getAttribute("data-rnt-code");
              var box = document.getElementById("dispatch-detail-box");
              if (!box) return;
              box.style.display = "block";
              box.innerHTML = '<p class="text-subtle">Đang thử gán xe bảo trì 51C-200.03 (id=5) vào ' + escapeHtml(code) + "...</p>";
              apiPostRaw(
                "/api/v1/rentals/" + id + "/hold",
                { vehicle_id: 5, version: ver },
                { "Idempotency-Key": "demo-hold-maint-" + Date.now() }
              ).then(function (res) {
                if (!res.ok) {
                  box.innerHTML =
                    '<div class="alert alert-success"><strong>🛡️ Khóa bảo vệ đội xe đã chặn thành công (HTTP ' +
                    escapeHtml(res.status) + ")!</strong><br>" +
                    "Mã lỗi: <code>" + escapeHtml(res.body.code || "REJECTED") + "</code> — " +
                    escapeHtml(res.body.message || "Không thể giữ xe đang bảo trì (MAINTENANCE).") +
                    "</div>";
                } else {
                  box.innerHTML = '<div class="alert alert-info">Đã giữ xe (HTTP ' + res.status + ").</div>";
                }
                box.scrollIntoView({ behavior: "smooth", block: "nearest" });
              });
            });
          });
        })
        .catch(function () {});
    }

    if (tBody) {
      apiGet("/api/v1/trips?page_size=20")
        .then(function (data) {
          var items = data.items || [];
          tBody.innerHTML = items.map(function (t) {
            var aiBtn = aiEnabled
              ? '<button type="button" class="btn btn-ai btn-sm" data-ai-trip="' + t.id + '">✨ Kiểm tra chứng từ & Sự cố</button>'
              : '<span class="text-subtle">Bật AI để phân tích</span>';
            return (
              "<tr>" +
              '<td class="mono"><strong>' + escapeHtml(t.code) + "</strong></td>" +
              "<td>" + escapeHtml(t.pickup_location || "—") + " → " + escapeHtml(t.delivery_location || "—") + "</td>" +
              '<td><span class="' + badgeClass(t.status) + '">' + escapeHtml(t.status) + "</span></td>" +
              "<td>" + aiBtn + "</td>" +
              "</tr>"
            );
          }).join("");

          tBody.querySelectorAll("[data-ai-trip]").forEach(function (btn) {
            btn.addEventListener("click", function () {
              showAiSlotInBox("dispatch-ai-box", "trip.detail.risk", { entity_id: btn.getAttribute("data-ai-trip") });
            });
          });
        })
        .catch(function () {});
    }
  }

  /* --- Tab: Warehouse Lots & Ledger Detail --- */
  function loadWarehouseTab() {
    var tbody = document.getElementById("lots-tbody");
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="5" class="text-subtle">Đang tải danh sách lô kho...</td></tr>';
    apiGet("/api/v1/lots?page_size=20")
      .then(function (data) {
        var items = data.items || [];
        tbody.innerHTML = items.length
          ? items.map(function (lot) {
              var totals = lot.unit_totals || [];
              var stockText = totals.length
                ? totals.map(function (u) { return escapeHtml(u.total_on_hand) + " " + escapeHtml(u.unit_name || u.unit_code || "ĐVT"); }).join(" · ")
                : '<span class="text-subtle">0 tồn</span>';
              var detailBtn = '<button type="button" class="btn btn-secondary btn-sm" data-lot-detail="' + lot.id + '">Chi tiết sổ cái</button>';
              var aiBtn = aiEnabled
                ? ' <button type="button" class="btn btn-ai btn-sm" data-ai-lot="' + lot.id + '">✨ Quét bất thường (PAD-04)</button>'
                : "";
              return (
                "<tr>" +
                '<td class="mono"><strong>' + escapeHtml(lot.code) + "</strong></td>" +
                '<td class="mono">ORD #' + escapeHtml(lot.order_id) + "</td>" +
                '<td><span class="' + badgeClass(lot.status) + '">' + escapeHtml(lot.status) + "</span></td>" +
                "<td><strong>" + stockText + "</strong></td>" +
                "<td>" + detailBtn + aiBtn + "</td>" +
                "</tr>"
              );
            }).join("")
          : '<tr><td colspan="5" class="text-subtle">Chưa có lô kho nào.</td></tr>';

        tbody.querySelectorAll("[data-lot-detail]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            var id = btn.getAttribute("data-lot-detail");
            var box = document.getElementById("warehouse-detail-box");
            if (!box) return;
            box.style.display = "block";
            box.innerHTML = '<p class="text-subtle">Đang tải chi tiết sổ cái lô kho...</p>';
            apiGet("/api/v1/lots/" + id)
              .then(function (lot) {
                var lines = lot.stock_lines || [];
                var docs = lot.documents || [];
                var adjs = lot.adjustment_requests || [];
                box.innerHTML =
                  "<h4>Chi tiết sổ cái bất biến — " + escapeHtml(lot.code) + ' <span class="' + badgeClass(lot.status) + '">' + escapeHtml(lot.status) + "</span></h4>" +
                  "<p class='text-subtle'>Phiếu nhập/xuất đã ghi sổ: <strong>" + docs.length + "</strong> · Phiếu điều chỉnh: <strong>" + adjs.length + "</strong> · Hành động hợp lệ: <code>" + escapeHtml((lot.allowed_actions || []).join(", ") || "NONE") + "</code></p>" +
                  '<div class="table-wrap"><table class="data-table"><thead><tr><th>Mã hàng</th><th>Tên hàng</th><th class="text-right">Dự kiến</th><th class="text-right">Tồn hiện tại (on_hand)</th></tr></thead><tbody>' +
                  lines.map(function (ln) {
                    return (
                      "<tr>" +
                      '<td class="mono"><strong>' + escapeHtml(ln.item_code || "—") + "</strong></td>" +
                      "<td>" + escapeHtml(ln.item_name || "—") + "</td>" +
                      '<td class="text-right mono">' + escapeHtml(ln.expected_qty || 0) + " " + escapeHtml(ln.unit_name || "") + "</td>" +
                      '<td class="text-right mono"><strong>' + escapeHtml(ln.on_hand) + " " + escapeHtml(ln.unit_name || "") + "</strong></td>" +
                      "</tr>"
                    );
                  }).join("") +
                  "</tbody></table></div>";
                box.scrollIntoView({ behavior: "smooth", block: "nearest" });
              })
              .catch(function (e) {
                box.innerHTML = '<p class="alert alert-error">Lỗi tải lô kho: ' + escapeHtml(e.message) + "</p>";
              });
          });
        });

        tbody.querySelectorAll("[data-ai-lot]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            showAiSlotInBox("warehouse-ai-box", "lot.detail.alerts", { entity_id: btn.getAttribute("data-ai-lot") });
          });
        });
      })
      .catch(function (e) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-subtle">Không có quyền hoặc lỗi tải: ' + escapeHtml(e.message) + "</td></tr>";
      });
  }

  /* --- Tab: AI Interactive Assistant (OKA-01 & MAA-01) --- */
  var aiAskForm = document.getElementById("ai-ask-form");
  if (aiAskForm) {
    aiAskForm.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var slotSel = document.getElementById("ai-ask-slot");
      var qInput = document.getElementById("ai-ask-question");
      var slot = slotSel ? slotSel.value : "dashboard.ask";
      var q = qInput ? qInput.value.trim() : "";
      if (!q) return;
      showAiSlotInBox("ai-ask-result", slot, { question: q });
    });

    workspace.querySelectorAll("[data-preset-q]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        var slotSel = document.getElementById("ai-ask-slot");
        var qInput = document.getElementById("ai-ask-question");
        var targetSlot = chip.getAttribute("data-preset-slot") || "dashboard.ask";
        var q = chip.getAttribute("data-preset-q") || "";
        if (slotSel) slotSel.value = targetSlot;
        if (qInput) qInput.value = q;
        showAiSlotInBox("ai-ask-result", targetSlot, { question: q });
      });
    });

    workspace.querySelectorAll("[data-demo-scenario]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        var sc = chip.getAttribute("data-demo-scenario") || "llm_status";
        var params = { scenario: sc };
        if (sc === "sri_intake") {
          var sampleEl = document.getElementById("ai-sri-sample");
          if (sampleEl && sampleEl.value.trim()) params.question = sampleEl.value.trim();
        }
        showAiSlotInBox("ai-ask-result", "demo.workbench", params);
      });
    });

    var sriCustomBtn = document.getElementById("btn-run-sri-custom");
    if (sriCustomBtn) {
      sriCustomBtn.addEventListener("click", function () {
        var sampleEl = document.getElementById("ai-sri-sample");
        var msg = sampleEl ? sampleEl.value.trim() : "";
        showAiSlotInBox("ai-ask-result", "demo.workbench", { scenario: "sri_intake", question: msg });
      });
    }
  }

  /* P3.3: Pending-action CONFIRMED / REJECTED handler (delegated, CSP-safe, CSRF-protected) */
  document.addEventListener("click", function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest("[data-pending-action-id][data-pending-decision]") : null;
    if (!btn) return;
    var actionId = btn.getAttribute("data-pending-action-id");
    var decision = btn.getAttribute("data-pending-decision");
    if (!actionId || !decision) return;
    btn.disabled = true;
    var csrf = "";
    var match = document.cookie.match(/(?:^|;\s*)los_csrf=([^;]+)/);
    if (match) csrf = decodeURIComponent(match[1]);
    fetch("/ui/ai/pending-actions/" + encodeURIComponent(actionId) + "/resolve", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrf
      },
      body: JSON.stringify({ decision: decision })
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
      .then(function (res) {
        var box = btn.closest("[data-pending-action-box]");
        if (box) {
          var statusEl = document.createElement("p");
          statusEl.className = "text-subtle";
          if (res.ok && res.data && res.data.status) {
            statusEl.textContent = "Trạng thái A1: " + res.data.status + (res.data.idempotent_replay ? " (replay)" : "");
          } else {
            statusEl.textContent = "Không thể xác nhận đề xuất A1.";
          }
          box.appendChild(statusEl);
        }
      })
      .catch(function () {
        btn.disabled = false;
      });
  });

  /* P4.4: WAA-06 Step-driven Investigation Agent UI (live streaming steps, Stop button, CSRF-protected) */
  (function initWaa06Panel() {
    var startBtn = document.getElementById("btn-waa06-start");
    var stopBtn = document.getElementById("btn-waa06-stop");
    var goalInput = document.getElementById("waa06-goal");
    var modeSel = document.getElementById("waa06-mode");
    var statusBar = document.getElementById("waa06-status-bar");
    var traceBox = document.getElementById("waa06-trace-box");
    var answerBox = document.getElementById("waa06-answer-box");
    if (!startBtn || !goalInput) return;

    var activeRunId = null;
    var cancelled = false;

    function getCsrf() {
      var m = document.cookie.match(/(?:^|;\s*)los_csrf=([^;]+)/);
      return m ? decodeURIComponent(m[1]) : "";
    }

    document.querySelectorAll("[data-waa06-preset]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        goalInput.value = chip.getAttribute("data-waa06-preset") || "";
      });
    });

    if (stopBtn) {
      stopBtn.addEventListener("click", function () {
        cancelled = true;
        if (activeRunId) {
          fetch("/ui/ai/agent/" + encodeURIComponent(activeRunId) + "/cancel", {
            method: "POST",
            headers: { "X-CSRF-Token": getCsrf() }
          }).catch(function () {});
        }
      });
    }

    startBtn.addEventListener("click", function () {
      var goal = goalInput.value.trim();
      if (goal.length < 3) return;
      var mode = modeSel ? modeSel.value : "auto";
      cancelled = false;
      activeRunId = null;
      startBtn.disabled = true;
      if (stopBtn) stopBtn.style.display = "inline-block";
      if (statusBar) {
        statusBar.style.display = "block";
        statusBar.textContent = "Đang khởi tạo phiên điều tra WAA-06...";
      }
      if (traceBox) traceBox.innerHTML = "";
      if (answerBox) {
        answerBox.style.display = "none";
        answerBox.textContent = "";
      }
      var t0 = Date.now();

      fetch("/ui/ai/agent/start", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": getCsrf() },
        body: JSON.stringify({ goal: goal, planner_mode: mode })
      })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
        .then(function (res) {
          if (!res.ok || !res.data || !res.data.run_id) {
            throw new Error((res.data && (res.data.message || res.data.reason)) || "WAA-06 không khả dụng (kiểm tra cờ ai.waa-06.enabled).");
          }
          activeRunId = res.data.run_id;
          if (res.data.status === "COMPLETED") {
            if (answerBox) {
              answerBox.style.display = "block";
              answerBox.textContent = res.data.final_answer || "";
            }
            if (statusBar) statusBar.textContent = "Hoàn tất (" + (res.data.outcome || "done") + ").";
            return null;
          }

          var stepNo = 1;
          var maxSteps = res.data.max_steps || 8;
          function nextStep() {
            if (cancelled || stepNo > maxSteps + 2) {
              if (statusBar) statusBar.textContent = "Đã dừng theo yêu cầu người dùng.";
              return Promise.resolve();
            }
            var elapsed = ((Date.now() - t0) / 1000).toFixed(1);
            if (statusBar) {
              statusBar.textContent = "Planner: " + (res.data.planner_label || mode) + " · Đang chạy bước " + stepNo + "/" + maxSteps + " (" + elapsed + "s)...";
            }
            return fetch("/ui/ai/agent/" + encodeURIComponent(activeRunId) + "/advance", {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-CSRF-Token": getCsrf() },
              body: JSON.stringify({ expected_step_no: stepNo })
            })
              .then(function (r2) { return r2.json().then(function (d2) { return { ok: r2.ok, data: d2 }; }); })
              .then(function (stepRes) {
                if (!stepRes.ok || !stepRes.data) {
                  throw new Error("Lỗi khi chạy bước " + stepNo);
                }
                var d = stepRes.data;
                if (traceBox && d.trace_html) traceBox.innerHTML = d.trace_html;
                var sec = ((Date.now() - t0) / 1000).toFixed(1);
                if (statusBar) {
                  statusBar.textContent = "Planner: " + (d.planner_label || d.planner) + " · Bước: " + d.step_count + "/" + d.max_steps + " · Trạng thái: " + (d.outcome || d.status) + " · " + sec + "s";
                }
                if (d.status === "COMPLETED" || d.status === "CANCELLED" || d.status === "FAILED") {
                  if (answerBox && d.final_answer) {
                    answerBox.style.display = "block";
                    answerBox.textContent = d.final_answer;
                  }
                  return;
                }
                stepNo += 1;
                return nextStep();
              });
          }
          return nextStep();
        })
        .catch(function (err) {
          if (statusBar) statusBar.textContent = "Lỗi: " + (err && err.message ? err.message : "Không thể chạy WAA-06.");
        })
        .finally(function () {
          startBtn.disabled = false;
          if (stopBtn) stopBtn.style.display = "none";
        });
    });
  })();

  /* Auto-select first available tab */
  var firstTab = workspace.querySelector(".tab-btn");
  if (firstTab) {
    activateTab(firstTab.getAttribute("data-tab"));
  }
})();
