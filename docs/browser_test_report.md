# Browser QA results

Disposable SQLite database; fresh Playwright browser context; geolocation set to Kochi (10.0159, 76.3419). No real MySQL data is used.

| Viewport | Check | Result | Note |
|---|---|---|---|
| setup | QA admin seeded in temporary SQLite | PASS | email_matches=True, role=admin, active=True, password_hash_matches=True |
| setup | temporary SQLite + Kerala seed + free port | PASS | http://127.0.0.1:55730 |
| 1366x768 | guest home | PASS | HTTP 200 |
| 1366x768 | location banner, Kerala map, nearby providers | PASS | map tile images loaded: 15 |
| 1366x768 | services | PASS | HTTP 200 |
| 1366x768 | search | PASS | HTTP 200 |
| 1366x768 | provider profile | PASS | HTTP 200 |
| 1366x768 | assistant | PASS | HTTP 200 |
| 1366x768 | assistant answers "hii" | PASS |  |
| 1366x768 | assistant answers "pipe leaking near Edappally" | PASS |  |
| 1366x768 | booking wizard auto | PASS | HTTP 200 |
| 1366x768 | wizard auto step 1 | PASS | visible current step |
| 1366x768 | wizard: sticky summary clears site header | PASS | samples=[{'scrollY': 0, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}, {'scrollY': 420, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}, {'scrollY': 539, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}] |
| 1366x768 | wizard auto step 2 | PASS | visible current step |
| 1366x768 | wizard auto: checkbox click, Space, desktop summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True}; expected_service='Plumber home visit', actual_service='Plumber home visit'; count='desktop summary', price='₹45 |
| 1366x768 | wizard auto: selected service kept after Next | PASS |  |
| 1366x768 | wizard auto step 3 | PASS | visible current step |
| 1366x768 | wizard auto step 4 | PASS | visible current step |
| 1366x768 | wizard auto step 5 | PASS | visible current step |
| 1366x768 | wizard auto: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 1366x768 | wizard auto step 6 | PASS | visible current step |
| 1366x768 | wizard auto step 7 | PASS | visible current step |
| 1366x768 | booking wizard choose | PASS | HTTP 200 |
| 1366x768 | wizard choose step 1 | PASS | visible current step |
| 1366x768 | wizard: sticky summary clears site header | PASS | samples=[{'scrollY': 0, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}, {'scrollY': 420, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}, {'scrollY': 539, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}] |
| 1366x768 | wizard choose step 2 | PASS | visible current step |
| 1366x768 | wizard choose: checkbox click, Space, desktop summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True}; expected_service='Plumber home visit', actual_service='Plumber home visit'; count='desktop summary', price='₹45 |
| 1366x768 | wizard choose: selected service kept after Next | PASS |  |
| 1366x768 | wizard choose step 3 | PASS | visible current step |
| 1366x768 | wizard choose step 4 | PASS | visible current step |
| 1366x768 | wizard choose step 5 | PASS | visible current step |
| 1366x768 | wizard choose: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 1366x768 | wizard choose step 6 | PASS | visible current step |
| 1366x768 | wizard choose step 7 | PASS | visible current step |
| 1366x768 | theme and Malayalam | PASS | HTTP 200 |
| 1366x768 | light/dark theme and Malayalam toggle | PASS | light=True, dark=True, Malayalam=True |
| 360x800 | guest home | PASS | HTTP 200 |
| 360x800 | location banner, Kerala map, nearby providers | PASS | map tile images loaded: 6 |
| 360x800 | services | PASS | HTTP 200 |
| 360x800 | search | PASS | HTTP 200 |
| 360x800 | provider profile | PASS | HTTP 200 |
| 360x800 | assistant | PASS | HTTP 200 |
| 360x800 | assistant answers "hii" | PASS |  |
| 360x800 | assistant answers "pipe leaking near Edappally" | PASS |  |
| 360x800 | booking wizard auto | PASS | HTTP 200 |
| 360x800 | wizard auto step 1 | PASS | visible current step |
| 360x800 | wizard auto step 2 | PASS | visible current step |
| 360x800 | wizard auto: checkbox click, Space, mobile summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True, 'count_ok': True, 'tap_target_ok': True, 'in_viewport': True, 'hit_inside': True}; expected_service='Plumber hom |
| 360x800 | wizard auto: selected service kept after Next | PASS |  |
| 360x800 | wizard auto step 3 | PASS | visible current step |
| 360x800 | wizard auto step 4 | PASS | visible current step |
| 360x800 | wizard auto step 5 | PASS | visible current step |
| 360x800 | wizard auto: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 360x800 | wizard auto step 6 | PASS | visible current step |
| 360x800 | wizard auto step 7 | PASS | visible current step |
| 360x800 | booking wizard choose | PASS | HTTP 200 |
| 360x800 | wizard choose step 1 | PASS | visible current step |
| 360x800 | wizard choose step 2 | PASS | visible current step |
| 360x800 | wizard choose: checkbox click, Space, mobile summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True, 'count_ok': True, 'tap_target_ok': True, 'in_viewport': True, 'hit_inside': True}; expected_service='Plumber hom |
| 360x800 | wizard choose: selected service kept after Next | PASS |  |
| 360x800 | wizard choose step 3 | PASS | visible current step |
| 360x800 | wizard choose step 4 | PASS | visible current step |
| 360x800 | wizard choose step 5 | PASS | visible current step |
| 360x800 | wizard choose: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 360x800 | wizard choose step 6 | PASS | visible current step |
| 360x800 | wizard choose step 7 | PASS | visible current step |
| 360x800 | theme and Malayalam | PASS | HTTP 200 |
| 360x800 | mobile header stays logo/location/menu | PASS |  |
| 390x844 | guest home | PASS | HTTP 200 |
| 390x844 | location banner, Kerala map, nearby providers | PASS | map tile images loaded: 6 |
| 390x844 | services | PASS | HTTP 200 |
| 390x844 | search | PASS | HTTP 200 |
| 390x844 | provider profile | PASS | HTTP 200 |
| 390x844 | assistant | PASS | HTTP 200 |
| 390x844 | assistant answers "hii" | PASS |  |
| 390x844 | assistant answers "pipe leaking near Edappally" | PASS |  |
| 390x844 | booking wizard auto | PASS | HTTP 200 |
| 390x844 | wizard auto step 1 | PASS | visible current step |
| 390x844 | wizard auto step 2 | PASS | visible current step |
| 390x844 | wizard auto: checkbox click, Space, mobile summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True, 'count_ok': True, 'tap_target_ok': True, 'in_viewport': True, 'hit_inside': True}; expected_service='Plumber hom |
| 390x844 | wizard auto: selected service kept after Next | PASS |  |
| 390x844 | wizard auto step 3 | PASS | visible current step |
| 390x844 | wizard auto step 4 | PASS | visible current step |
| 390x844 | wizard auto step 5 | PASS | visible current step |
| 390x844 | wizard auto: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 390x844 | wizard auto step 6 | PASS | visible current step |
| 390x844 | wizard auto step 7 | PASS | visible current step |
| 390x844 | booking wizard choose | PASS | HTTP 200 |
| 390x844 | wizard choose step 1 | PASS | visible current step |
| 390x844 | wizard choose step 2 | PASS | visible current step |
| 390x844 | wizard choose: checkbox click, Space, mobile summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True, 'count_ok': True, 'tap_target_ok': True, 'in_viewport': True, 'hit_inside': True}; expected_service='Plumber hom |
| 390x844 | wizard choose: selected service kept after Next | PASS |  |
| 390x844 | wizard choose step 3 | PASS | visible current step |
| 390x844 | wizard choose step 4 | PASS | visible current step |
| 390x844 | wizard choose step 5 | PASS | visible current step |
| 390x844 | wizard choose: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 390x844 | wizard choose step 6 | PASS | visible current step |
| 390x844 | wizard choose step 7 | PASS | visible current step |
| 390x844 | theme and Malayalam | PASS | HTTP 200 |
| 390x844 | mobile header stays logo/location/menu | PASS |  |
| 768x1024 | guest home | PASS | HTTP 200 |
| 768x1024 | location banner, Kerala map, nearby providers | PASS | map tile images loaded: 12 |
| 768x1024 | services | PASS | HTTP 200 |
| 768x1024 | search | PASS | HTTP 200 |
| 768x1024 | provider profile | PASS | HTTP 200 |
| 768x1024 | assistant | PASS | HTTP 200 |
| 768x1024 | assistant answers "hii" | PASS |  |
| 768x1024 | assistant answers "pipe leaking near Edappally" | PASS |  |
| 768x1024 | booking wizard auto | PASS | HTTP 200 |
| 768x1024 | wizard auto step 1 | PASS | visible current step |
| 768x1024 | wizard: sticky summary clears site header | PASS | samples=[{'scrollY': 0, 'headerBottom': 64, 'summaryTop': 309, 'gap': 245}, {'scrollY': 241, 'headerBottom': 64, 'summaryTop': 309, 'gap': 245}] |
| 768x1024 | wizard auto step 2 | PASS | visible current step |
| 768x1024 | wizard auto: checkbox click, Space, desktop summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True}; expected_service='Plumber home visit', actual_service='Plumber home visit'; count='desktop summary', price='₹45 |
| 768x1024 | wizard auto: selected service kept after Next | PASS |  |
| 768x1024 | wizard auto step 3 | PASS | visible current step |
| 768x1024 | wizard auto step 4 | PASS | visible current step |
| 768x1024 | wizard auto step 5 | PASS | visible current step |
| 768x1024 | wizard auto: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 768x1024 | wizard auto step 6 | PASS | visible current step |
| 768x1024 | wizard auto step 7 | PASS | visible current step |
| 768x1024 | booking wizard choose | PASS | HTTP 200 |
| 768x1024 | wizard choose step 1 | PASS | visible current step |
| 768x1024 | wizard: sticky summary clears site header | PASS | samples=[{'scrollY': 0, 'headerBottom': 64, 'summaryTop': 309, 'gap': 245}, {'scrollY': 241, 'headerBottom': 64, 'summaryTop': 309, 'gap': 245}] |
| 768x1024 | wizard choose step 2 | PASS | visible current step |
| 768x1024 | wizard choose: checkbox click, Space, desktop summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True}; expected_service='Plumber home visit', actual_service='Plumber home visit'; count='desktop summary', price='₹45 |
| 768x1024 | wizard choose: selected service kept after Next | PASS |  |
| 768x1024 | wizard choose step 3 | PASS | visible current step |
| 768x1024 | wizard choose step 4 | PASS | visible current step |
| 768x1024 | wizard choose step 5 | PASS | visible current step |
| 768x1024 | wizard choose: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 768x1024 | wizard choose step 6 | PASS | visible current step |
| 768x1024 | wizard choose step 7 | PASS | visible current step |
| 768x1024 | theme and Malayalam | PASS | HTTP 200 |
| 768x1024 | mobile header stays logo/location/menu | PASS |  |
| 1366x768 | booking wizard auto | PASS | HTTP 200 |
| 1366x768 | wizard auto step 1 | PASS | visible current step |
| 1366x768 | wizard: sticky summary clears site header | PASS | samples=[{'scrollY': 0, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}, {'scrollY': 420, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}, {'scrollY': 539, 'headerBottom': 72, 'summaryTop': 333, 'gap': 261}] |
| 1366x768 | wizard auto step 2 | PASS | visible current step |
| 1366x768 | wizard auto: checkbox click, Space, desktop summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True}; expected_service='Plumber home visit', actual_service='Plumber home visit'; count='desktop summary', price='₹45 |
| 1366x768 | wizard auto: selected service kept after Next | PASS |  |
| 1366x768 | wizard auto step 3 | PASS | visible current step |
| 1366x768 | wizard auto step 4 | PASS | visible current step |
| 1366x768 | wizard auto step 5 | PASS | visible current step |
| 1366x768 | wizard auto: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 1366x768 | wizard auto step 6 | PASS | visible current step |
| 1366x768 | wizard auto step 7 | PASS | visible current step |
| 390x844 | booking wizard choose | PASS | HTTP 200 |
| 390x844 | wizard choose step 1 | PASS | visible current step |
| 390x844 | wizard choose step 2 | PASS | visible current step |
| 390x844 | wizard choose: checkbox click, Space, mobile summary | PASS | failed=none; checks={'label_once': True, 'space_once': True, 'checked_final': True, 'summary_selected': True, 'price_ok': True, 'count_ok': True, 'tap_target_ok': True, 'in_viewport': True, 'hit_inside': True}; expected_service='Plumber hom |
| 390x844 | wizard choose: selected service kept after Next | PASS |  |
| 390x844 | wizard choose step 3 | PASS | visible current step |
| 390x844 | wizard choose step 4 | PASS | visible current step |
| 390x844 | wizard choose step 5 | PASS | visible current step |
| 390x844 | wizard choose: mouse, Space, Enter, exclusive mode | PASS | mouse=True, Space=True, Enter=True |
| 390x844 | wizard choose step 6 | PASS | visible current step |
| 390x844 | wizard choose step 7 | PASS | visible current step |
| 1366x768 | provider registration | PASS | HTTP 200 |
| session | provider registration OTP captured | PASS | development log handler |
| session | OTP paste fills all boxes and auto-submits | PASS | boxes='296456', POST=302 |
| session | provider approval gate | PASS | pending_gate=True, provider_logged_out=True |
| session | admin approves registered provider | PASS |  |
| session | provider Online toggle | PASS |  |
| session | customer request â†’ provider offer â†’ customer chooses | PASS | Booking confirmed |
| session | genuine review published; fake review flagged | PASS |  |
| session | admin sees flagged review reasons | PASS |  |
| 1366x768 | admin providers | PASS | HTTP 200 |
| session | admin Suspend and Reactivate forms work | PASS | suspend_http=302, suspended=True, reactivate_http=302, reactivated=True |
| 1366x768 | admin providers has no page overflow or clipped heading/buttons | PASS | {'viewport': 1366, 'document': 1366, 'clipped': []} |
| 360x800 | admin providers has no page overflow or clipped heading/buttons | PASS | {'viewport': 360, 'document': 360, 'clipped': []} |
| 1366x768 | admin users | PASS | HTTP 200 |
| 1366x768 | admin bookings | PASS | HTTP 200 |
| 1366x768 | admin flagged reviews | PASS | HTTP 200 |
| session | admin Log out form submits and ends session | PASS | HTTP 302; login_link=True |

## Browser diagnostics

| Page | Console/network/layout issue |
|---|---|
| shared session | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 guest home | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 services | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 search | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 provider profile | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 assistant | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 booking wizard auto | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 booking wizard choose | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 theme and Malayalam | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 guest home | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 services | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 search | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 provider profile | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 assistant | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 booking wizard auto | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 booking wizard choose | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 360x800 theme and Malayalam | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 guest home | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 services | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 search | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 provider profile | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 assistant | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 booking wizard auto | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 booking wizard choose | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 theme and Malayalam | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 guest home | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 services | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 search | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 provider profile | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 assistant | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 booking wizard auto | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 booking wizard choose | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 768x1024 theme and Malayalam | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 booking wizard auto | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 390x844 booking wizard choose | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 provider registration | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 admin providers | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 admin users | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 admin bookings | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| 1366x768 admin flagged reviews | failed request: http://127.0.0.1:55730/static/images/localmate-favicon.svg (net::ERR_FAILED) |
| shared session | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 guest home | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 services | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 search | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 provider profile | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 assistant | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 booking wizard auto | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 booking wizard choose | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 theme and Malayalam | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 guest home | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 services | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 search | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 provider profile | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 assistant | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 booking wizard auto | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 booking wizard choose | console error: Failed to load resource: net::ERR_FAILED |
| 360x800 theme and Malayalam | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 guest home | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 services | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 search | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 provider profile | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 assistant | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 booking wizard auto | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 booking wizard choose | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 theme and Malayalam | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 guest home | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 services | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 search | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 provider profile | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 assistant | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 booking wizard auto | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 booking wizard choose | console error: Failed to load resource: net::ERR_FAILED |
| 768x1024 theme and Malayalam | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 booking wizard auto | console error: Failed to load resource: net::ERR_FAILED |
| 390x844 booking wizard choose | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 provider registration | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 admin providers | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 admin users | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 admin bookings | console error: Failed to load resource: net::ERR_FAILED |
| 1366x768 admin flagged reviews | console error: Failed to load resource: net::ERR_FAILED |

Timed out steps: none recorded

Screenshots are saved in `docs/screenshots/`.
