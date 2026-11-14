# WhatsApp Cloud API — App Review demos

Integrate into the existing POS Communications module (`/pos/backend/communications`). Official Meta Cloud API only — no WhatsApp Web automation.

## Security

Put credentials in **server env only** (local `.env` or Vercel project settings). Never commit tokens.

```
WHATSAPP_ACCESS_TOKEN=
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_BUSINESS_ACCOUNT_ID=
WHATSAPP_APP_ID=
WHATSAPP_APP_SECRET=
WHATSAPP_WEBHOOK_VERIFY_TOKEN=
WHATSAPP_CONFIG_ID=
WHATSAPP_API_VERSION=v21.0
```

If a token was pasted into chat, **revoke it in Meta and create a new one**.

## DEMO A — `whatsapp_business_messaging`

1. Sign in to POS as manager/admin.
2. Open **Communications → App Review demo**.
3. Enter an authorized test recipient.
4. Select an **APPROVED** template (sync from Meta first if needed).
5. Fill body parameters → **Send WhatsApp Message**.
6. Backend calls `POST /{PHONE_NUMBER_ID}/messages` and shows the real Graph response + `wa_message_id`.
7. Confirm the WhatsApp arrives on the phone.

## DEMO B — `whatsapp_business_management`

1. Open **Communications → Templates**.
2. **Sync from Meta** to list current templates and real approval statuses.
3. Use **Create template** → **Submit to Meta** (`POST /{WABA_ID}/message_templates`).
4. Status stays PENDING / REJECTED / APPROVED as Meta returns — the POS does not fake approval.

## Webhooks

Callback: `https://<your-host>/api/webhooks/whatsapp`

Suggested subscribed fields: `messages`, `message_template_status_update`, `account_update`, `history`, `smb_app_state_sync`, `smb_message_echoes`.

## Coexistence (after Tech Provider)

Settings → **Connect Existing WhatsApp Business Account** uses Embedded Signup with `featureType: "whatsapp_business_app_onboarding"`. Requires `WHATSAPP_APP_ID` + `WHATSAPP_CONFIG_ID`. Do not claim Coexistence works until a live number is tested.
