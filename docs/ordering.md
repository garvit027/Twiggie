# Personal orders, speech and sharing

## Try it locally

Run the [normal setup](../README.md#run-locally), including `alembic upgrade head`. Use fictional account and delivery details. The following commands in chat work without any provider key.

| Message | Result |
| --- | --- |
| “What should I eat now?” | Ideas from kitchens open at the current Indian local time, using saved and conversational limits. |
| “Bhai kuch spicy veg chahiye 300 ke andar.” | Spicy vegetarian options with a whole-rupee ceiling of ₹299. |
| “Peanuts bilkul nahi hone chahiye.” | Tightens the current conversation to exclude peanuts. |
| “Pehla wala add kar do.” | Requests the first shown option. |
| “Isko do kar do.” | Sets the referenced item to two units if safe and within budget. |
| “Thoda kam spicy option dikhao.” | Looks for mild options, spice levels 1–2. The existing cart stays unchanged. |
| “Preview dikhao.” | Requests a fresh review of the current cart. |
| “Order my usual.” | Builds the most frequent exact personal basket and requests review. Requires an empty cart. |
| “Find something similar to my last order.” | Different dishes in the last delivered meal’s cuisine, prioritizing the same restaurant and similar unit prices. |
| “Recommend something I haven't tried.” | Omits previously delivered dish IDs and matching names across portion variants and restaurants. |

Start with a personal simulated order to see history-based behavior. Wait until the server records delivery. The **Orders** page now offers a summary and shortcuts based on this history. A single delivery supplies one possible repeat. A tie between baskets prompts a question. Without deliveries, Genie explains what is missing for usual or similar requests. All eligible dishes are untried for a new account.

### Memory, language and time

`GET /api/me/preferences` reads the authenticated account's personal orders whose latest event is delivered. Shared receipts are excluded to keep other people's choices out of personal history. The response contains `delivered_orders`, `favourite_dishes`, `preferred_cuisines`, `frequent_restaurants`, `typical_total_paise`, `orders_last_30_days` and `usual_hours_ist`. No summary is stored. Frequency counts orders placed during the rolling 30-day window that have since been delivered. Each receipt contributes one vote per dish ID, restaurant and cuisine. Top lists show up to three values. Typical spend uses the lower median of actual receipt totals, or null with no history. Budget authorization comes from current constraints. Usual hours are the most frequent local placement hours, from 0 to 23.

The kitchen clock uses Asia/Kolkata. The simulation ranks breakfast from 05:00, lunch from 11:00, evening snacks from 16:00, dinner from 19:00 and late-night food from 23:00. The supplied catalogue has no meal-period tags. Name hints rank suitable dishes, then cuisine and restaurant frequency break ties. Only structured catalogue attributes inform safety checks. The explicit modes `now`, `similar`, `untried` and repeat requests require both the supplied open flag and a known open interval. Opening is inclusive and closing exclusive, including overnight intervals. Ordinary menu browsing, “Show dishes” and the standard commerce contract retain the supplied open flag. The welcome screen refreshes time-based picks every minute.

Hinglish supports bounded Roman Hindi and English phrases. Replies are in English. “Ke andar” and “se kam” use a strict ceiling, “tak” is inclusive. Moongphali, anda and doodh map to peanut, egg and dairy. Unsupported restrictions require clarification. Only the original message can authorize checkout. “Haan”, “theek hai” or “haan, confirm kar do?” cannot approve. Use the explicit review button or the exact [approval phrases](genie.md#approval-and-recovery), including the separate step above ₹2,000.

### Voice

Press the microphone to start and allow access if prompted. Press stop or wait for recognition to finish. Review and edit the draft, then press **Send**. Recognition events never send messages. The speaker button opts into reading completed new replies while the workspace is visible. Muting, switching chats, hiding the page or leaving the workspace stops playback. Voice uses the [browser Web Speech API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API/Using_the_Web_Speech_API) with `en-IN`. Available voices, accent coverage, remote audio processing and permissions depend on the browser. Use loopback or HTTPS and keep typing available. Browser automation uses controlled speech implementations, so it does not measure live speech accuracy.

## Live orders

The simulator advances existing placed orders through accepted, preparing, out for delivery and delivered. Only placed orders can be cancelled. Delivered and cancelled are terminal. Each step waits at least `SIMULATOR_STEP_SECONDS` seconds, default 30. Set it to 0 to pause progression and restart the API. The API must be running for progression. After a restart it resumes from stored events. This accelerated simulation is separate from the displayed preparation and travel ETA.

Connect to `GET /api/orders/events` via [EventSource](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events) with the same-origin session cookie or a streaming HTTP client with bearer authentication. Keep tokens out of URLs. Disable reverse proxy buffering. Refresh `GET /api/orders` on connection, recovery and changes. Treat that snapshot as authoritative.

| Event | Handling |
| --- | --- |
| `tracking_ready` | A decimal string `cursor` and SSE ID establish the current position. Fresh connections start at the owner's latest event. |
| `order_status` | The payload contains `event_id` as a string, `order_id`, `status` and ISO `created_at`. Skip IDs already processed. |
| `session_expired` | Close the stream and sign in again. |

`Last-Event-ID` takes precedence over optional `?after=`. Only events with a greater ID from the authenticated account replay. `?after=0` reads its whole event history. The web app reconciles with the order snapshot and updates the receipt, the live strip in Genie and in-app notifications. Refreshing restores the tracked order using the optional transcript `order_id`. No status update creates a chat turn or authorizes another action.

## Group orders

1. Sign in and choose **Group orders** in the sidebar or mobile menu. Start with one restaurant.
2. Choose **Create invite** and copy the link privately. Use a separate browser profile for each test guest. Local loopback links work on the same computer. Each link can be used once, expires in 15 minutes and replaces the previous unused link. Guests sign in and explicitly join. Anyone holding a valid link and a compatible city profile can claim it.
3. Each diner chooses their own items. Members see shared items and totals under guest numbers. The app keeps emails, addresses and other members’ profiles private. Guests' individual limits cover their portions. The host's limits cover the entire basket. The group view refreshes every four seconds.
4. **Review group order** requires an empty host cart and freezes the group. Review the exact totals and confirm through Genie. To make changes, decline checkout and choose **Manage group** then **Resume editing**. This invalidates outstanding previews. Only the host can submit approval. High-value rules still apply.
5. The host receives the simulated order at their saved address and owns its private receipt, tracking and cancellation rights. Completed groups leave the active list. No payments are collected.

All paths below require authentication and are relative to `/api/groups` unless shown in full. Send `X-Twiggy: web` for cookie-authenticated mutations. Empty action bodies can be `{}`.

| Method and path | Contract |
| --- | --- |
| `GET /api/groups`, `GET /{id}` | List accessible active groups or view one. Lines have a public owner label and the caller-relative flag `mine`. |
| `POST /api/groups` | Create a group with `restaurant_id`. |
| `POST /{id}/invite` | Host obtains `token` and `expires_at`. The browser uses a URL fragment for the link. The database retains a digest only. |
| `POST /join` | Redeem the one-use `token` in a JSON body. |
| `PUT /{id}/items` | Set the caller’s absolute quantity for `dish_id`. Zero removes that caller’s line. The combined dish limit is 99. |
| `POST /{id}/stage`, `POST /{id}/release` | Host freezes the basket for standard checkout or returns it to editing. |
| `POST /{id}/leave`, `POST /{id}/close` | Guests leave an editable group with their items removed. The host can close the group. Both return 204. |

The API does not accept another participant's identity as authority. A guest changing their dietary profile can invalidate a staged order. Return to editing and resolve the conflict before another review. Avoid sharing invite URLs, screenshots of unused links, browser traces or credentials.
